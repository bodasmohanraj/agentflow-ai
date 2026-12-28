"""Server-configured OpenAI-compatible providers with bounded, audited fallback.

No provider keys, URLs, raw responses, or prompt bodies are returned via metadata.
Provider names are selected by the operator, never by API clients.
"""
from dataclasses import dataclass, field, replace
from ipaddress import ip_address
import json
import logging
from math import isfinite
from time import perf_counter
from typing import Any
from urllib.parse import urlsplit

import httpx

from backend.app.core.config import settings

logger = logging.getLogger(__name__)


class LLMProviderError(Exception):
    """A safe, classified provider failure."""
    def __init__(self, message: str, *, code: str = "provider_error", retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.retryable = retryable


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    base_url: str = field(repr=False)
    api_key: str = field(repr=False)
    model: str
    temperature: float
    max_tokens: int
    timeout: float
    local: bool
    input_rate: float | None = None
    output_rate: float | None = None

    @property
    def endpoint(self) -> str:
        suffix = "/chat/completions" if self.base_url.endswith("/v1") else "/v1/chat/completions"
        return self.base_url + suffix

    def public(self) -> dict[str, Any]:
        return {"provider": self.name, "model": self.model, "local": self.local,
                "pricing_configured": self.name == "ollama" or (
                    self.input_rate is not None and self.output_rate is not None),
                "max_output_tokens": self.max_tokens}


def is_loopback(host: str | None) -> bool:
    if host == "localhost":
        return True
    try:
        return ip_address(host or "").is_loopback
    except ValueError:
        return False


def provider_config(name: str) -> ProviderConfig:
    if name == "freellmapi":
        url, key, model = settings.FREELLMAPI_BASE_URL, settings.FREELLMAPI_API_KEY, settings.FREELLMAPI_MODEL
        temperature, max_tokens = settings.FREELLMAPI_TEMPERATURE, settings.FREELLMAPI_MAX_TOKENS
        rates = settings.FREELLMAPI_INPUT_USD_PER_MILLION, settings.FREELLMAPI_OUTPUT_USD_PER_MILLION
    elif name == "ollama":
        url, key, model = settings.OLLAMA_BASE_URL, "", settings.OLLAMA_MODEL
        temperature, max_tokens = settings.LLM_TEMPERATURE, settings.LLM_MAX_OUTPUT_TOKENS
        rates = 0.0, 0.0
    elif name == "groq":
        url, key, model = "https://api.groq.com/openai/v1", settings.GROQ_API_KEY, settings.GROQ_MODEL
        temperature, max_tokens = settings.LLM_TEMPERATURE, settings.LLM_MAX_OUTPUT_TOKENS
        rates = settings.GROQ_INPUT_USD_PER_MILLION, settings.GROQ_OUTPUT_USD_PER_MILLION
    elif name == "openai_compatible":
        url, key, model = settings.LLM_BASE_URL, settings.LLM_API_KEY, settings.LLM_MODEL
        temperature, max_tokens = settings.LLM_TEMPERATURE, settings.LLM_MAX_OUTPUT_TOKENS
        rates = settings.LLM_INPUT_USD_PER_MILLION, settings.LLM_OUTPUT_USD_PER_MILLION
    else:
        raise LLMProviderError("Unknown configured provider", code="configuration")

    url, key, model = url.strip().rstrip("/"), key.strip(), model.strip()
    try:
        parsed = urlsplit(url)
        local = is_loopback(parsed.hostname)
        # Force validation of malformed ports and reject URL-embedded secrets.
        _ = parsed.port
        if (not parsed.hostname or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment
                or (parsed.scheme != "https" and not (parsed.scheme == "http" and local))
                or (name == "ollama" and not local)):
            raise ValueError("Invalid URL")
    except ValueError as exc:
        raise LLMProviderError(f"{name} endpoint is not configured safely", code="configuration") from exc
    if (not model or len(model) > 256 or any(c.isspace() for c in model)
            or (key and key in model)
            or (name == "ollama" and (model.lower().endswith("-cloud") or model.lower().endswith(":cloud")))
            or (name in ("freellmapi", "groq") and not key)
            or (not local and not key)):
        raise LLMProviderError(f"{name} model or credentials are missing", code="configuration")
    return ProviderConfig(name, url, key, model, temperature, max_tokens,
                          settings.LLM_TIMEOUT_SECONDS, local, *rates)


def writing_config(config: ProviderConfig) -> ProviderConfig:
    if config.name != "ollama" or not settings.OLLAMA_WRITING_MODEL.strip():
        return config
    model = settings.OLLAMA_WRITING_MODEL.strip()
    if (len(model) > 256 or any(c.isspace() for c in model)
            or model.lower().endswith(("-cloud", ":cloud"))):
        raise LLMProviderError("Invalid local writing model", code="configuration")
    return replace(config, model=model)


def configured_chain() -> list[ProviderConfig]:
    names = [settings.LLM_PROVIDER]
    if settings.LLM_FALLBACK_PROVIDER != "none":
        if settings.LLM_FALLBACK_PROVIDER == names[0]:
            raise LLMProviderError("Fallback must differ from the primary provider", code="configuration")
        names.append(settings.LLM_FALLBACK_PROVIDER)
    chain = [provider_config(name) for name in names]
    for config in chain:
        writing_config(config)
    return chain


def workflow_provider_status() -> dict[str, Any]:
    if settings.WORKFLOW_AI_MODE == "mock":
        return {"mode": "mock"}
    try:
        chain = configured_chain()
    except LLMProviderError as exc:
        return {"mode": "live", "configured": False, "message": str(exc)}
    return {"mode": "live", "configured": True, "primary": chain[0].public(),
            "fallback": chain[1].public() if len(chain) > 1 else None,
            "writing_model": writing_config(chain[0]).model,
            "max_revisions": settings.WORKFLOW_MAX_REVISIONS,
            "connection_verified": False, "external_data_transfer": any(not item.local for item in chain)}


def token_count(value: Any) -> int | None:
    return value if type(value) is int and 0 <= value <= 100_000_000 else None


def usage_values(result: dict[str, Any]) -> tuple[int | None, int | None, int | None]:
    usage = result.get("usage")
    if not isinstance(usage, dict):
        return None, None, None
    inputs = token_count(usage.get("prompt_tokens"))
    outputs = token_count(usage.get("completion_tokens"))
    total = token_count(usage.get("total_tokens"))
    if total is None and inputs is not None and outputs is not None:
        total = inputs + outputs
    if total is not None and inputs is not None and outputs is not None and total != inputs + outputs:
        # Do not price ambiguous splits (e.g. provider-specific accounting).
        return total, None, None
    return total, inputs, outputs


def estimate_cost(config: ProviderConfig, inputs: int | None, outputs: int | None,
                  response_model: str) -> float | None:
    # Local Ollama has no provider API fee; hardware/electricity are not estimated.
    if config.name == "ollama":
        return 0.0
    # Rates are operator supplied for the exact configured model. Auto-routing or
    # provider-reported model aliases can change pricing, so do not guess.
    if (inputs is None or outputs is None or response_model != config.model
            or config.input_rate is None or config.output_rate is None):
        return None
    cost = (inputs * config.input_rate + outputs * config.output_rate) / 1_000_000
    return cost if isfinite(cost) else None


class LLMProvider:
    """Per-workflow OpenAI-compatible provider router.

    Fallback is opt-in, used only after an explicit transient rejection or a
    connection failure, and sticks for subsequent stages. No retries after a
    read timeout, bad credentials, invalid JSON or truncated generation.
    """
    def __init__(self, chain: list[ProviderConfig] | None = None):
        self.chain = chain if chain is not None else configured_chain()
        self.active = 0
        self.attempts: list[dict[str, Any]] = []
        self.stage = "unspecified"

    @property
    def model(self) -> str:
        return self.chain[self.active].model

    def get_model(self) -> str:
        return self.model

    @property
    def reported_token_usage(self) -> int | None:
        values = [attempt["token_usage"] for attempt in self.attempts]
        return sum(values) if values and all(value is not None for value in values) else None

    @property
    def estimated_cost(self) -> float | None:
        values = [attempt["estimated_cost_usd"] for attempt in self.attempts]
        return round(sum(values), 10) if values and all(value is not None for value in values) else None

    def metadata(self) -> dict[str, Any]:
        return {
            "primary_provider": self.chain[0].name,
            "fallback_provider": self.chain[1].name if len(self.chain) > 1 else None,
            "fallback_used": self.active != 0,
            "attempts": [dict(attempt) for attempt in self.attempts],
            "known_reported_tokens": sum(attempt["token_usage"] or 0 for attempt in self.attempts),
            "total_tokens": self.reported_token_usage,
            "estimated_cost_usd": self.estimated_cost,
            "currency": "USD",
        }

    def chat_completion(self, messages: list[dict[str, Any]], **kwargs) -> dict[str, Any]:
        # Requests have bounded prompts and output. The only fallback is already
        # configured by the server operator; request payloads cannot select it.
        if len(json.dumps(messages, ensure_ascii=False)) > settings.LLM_MAX_CONTEXT_CHARS:
            raise LLMProviderError("Workflow context exceeds the configured limit", code="context_too_large")
        while True:
            config = self.chain[self.active]
            if self.stage.startswith("write_"):
                config = writing_config(config)
            try:
                return self._request(config, messages, **kwargs)
            except LLMProviderError as exc:
                if not exc.retryable or self.active + 1 >= len(self.chain):
                    raise
                self.active += 1
                logger.warning("Configured provider fallback activated (%s)", exc.code)

    def _request(self, config: ProviderConfig, messages: list[dict[str, Any]], **kwargs) -> dict[str, Any]:
        started = perf_counter()
        attempt = {"stage": self.stage, "provider": config.name, "model": config.model,
                   "status": "failed", "error_code": None, "token_usage": None,
                   "input_tokens": None, "output_tokens": None, "estimated_cost_usd": None,
                   "duration_ms": None}
        self.attempts.append(attempt)
        headers = {"Content-Type": "application/json"}
        if config.api_key:
            headers["Authorization"] = f"Bearer {config.api_key}"
        payload = {
            "model": config.model, "messages": messages,
            "temperature": config.temperature,
            "stream": False,
        }
        token_field = (
            "max_completion_tokens" if config.name == "groq"
            else settings.LLM_COMPAT_TOKEN_FIELD if config.name == "openai_compatible"
            else "max_tokens"
        )
        payload[token_field] = min(config.max_tokens, kwargs.get("max_tokens", config.max_tokens))
        if kwargs.get("json_mode") and config.name == "ollama":
            payload["response_format"] = {"type": "json_object"}
        # Never retry a read timeout (the remote provider may have processed it).
        try:
            with httpx.Client(timeout=httpx.Timeout(config.timeout, connect=min(10, config.timeout)),
                              follow_redirects=False, trust_env=False) as client:
                with client.stream("POST", config.endpoint, headers=headers, json=payload) as response:
                    if not response.is_success:
                        code = {401: "authentication", 403: "permission", 429: "rate_limited",
                                404: "model_or_endpoint", 503: "unavailable"}.get(response.status_code, "http_error")
                        raise LLMProviderError("AI provider rejected the request", code=code,
                                               retryable=response.status_code in (429, 503))
                    # Bound decoded bytes before materializing the whole response.
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        if len(body) + len(chunk) > 2_000_000:
                            raise LLMProviderError("AI provider response is too large", code="invalid_response")
                        if perf_counter() - started > config.timeout:
                            raise LLMProviderError("AI provider timed out", code="timeout")
                        body.extend(chunk)
            result = json.loads(body)
            if not isinstance(result, dict):
                raise LLMProviderError("AI provider response is invalid", code="invalid_response")
            total, inputs, outputs = usage_values(result)
            model = result.get("model")
            if (not isinstance(model, str) or not model or len(model) > 256
                    or (config.api_key and config.api_key in model)):
                # Never assume configured model pricing when a remote model ID
                # is absent; the configured model remains on the attempt label.
                model = None
            attempt.update(token_usage=total, input_tokens=inputs, output_tokens=outputs,
                           estimated_cost_usd=estimate_cost(config, inputs, outputs, model or ""))
            if model is not None:
                attempt["model"] = model
            choices = result.get("choices")
            choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
            message = choice.get("message")
            content = message.get("content") if isinstance(message, dict) else None
            if choice.get("finish_reason") in ("length", "content_filter", "tool_calls"):
                raise LLMProviderError("AI response was incomplete", code="incomplete_response")
            if not isinstance(content, str) or not content.strip() or len(content) > 100_000:
                raise LLMProviderError("AI provider response is invalid", code="invalid_response")
            attempt["status"] = "completed"
            return {"content": content, "model": model or config.model, "provider": config.name,
                    "token_usage": total, "success": True}
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            attempt["error_code"] = "connection_failed"
            raise LLMProviderError("Could not connect to AI provider", code="connection_failed", retryable=True) from exc
        except httpx.TimeoutException as exc:
            attempt["error_code"] = "timeout"
            raise LLMProviderError("AI provider timed out", code="timeout") from exc
        except LLMProviderError as exc:
            attempt["error_code"] = exc.code
            raise
        except (httpx.HTTPError, ValueError, TypeError, RecursionError) as exc:
            attempt["error_code"] = "invalid_response"
            raise LLMProviderError("AI provider returned an unusable response", code="invalid_response") from exc
        finally:
            attempt["duration_ms"] = round((perf_counter() - started) * 1000, 2)

    def generate_strategy(self, client_info: dict[str, Any], strategy_type: str = "marketing") -> dict[str, Any]:
        """Compatibility helper; workflow stages use validated JSON instead."""
        response = self.chat_completion([{"role": "system", "content": "Draft a marketing strategy using the supplied business context. Label assumptions."},
                                         {"role": "user", "content": json.dumps({"client": client_info, "type": strategy_type})}])
        return {"content": response["content"], "model": response["model"],
                "token_usage": response["token_usage"], "_ai_generated": True}


class FreeLLMAPIProvider(LLMProvider):
    """Compatibility class for existing FreeLLMAPI integrations."""
    def __init__(self):
        super().__init__([provider_config("freellmapi")])
