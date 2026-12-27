"""Exercise real routing and structured agent code, with isolated fake HTTP providers."""
import json

import httpx
import pytest

from backend.app.agents.llm_provider import LLMProvider, LLMProviderError, configured_chain, provider_config
from backend.app.agents.workflow import SupervisorAgent
from backend.app.api.agency import _live_workflow_lock
from backend.app.core.config import settings
from backend.app.models.models import AgentExecutionLog
from test_phase1 import API, add_client, get, headers, new_account, run


OUTPUTS = [
    {"industry_trends": ["Unverified hypothesis: local demand"],
     "competitor_analysis": "No competitors supplied", "target_audience_summary": "Local customers"},
    {"positioning": "Neighborhood bakery", "recommended_channels": ["Instagram"],
     "monthly_plan": "Share weekly stories", "goals": "Build awareness"},
    {"instagram_post": "Meet your neighborhood bakery", "linkedin_post": ("Our local story brings neighbors together. " * 15).strip(),
     "blog_article": ("Visit the bakery with your neighbors this weekend. " * 22).strip(), "brand_voice_used": "Friendly"},
    {"grammar_check": "No material issue", "brand_consistency": "Friendly",
     "fact_check": "No unsupported material claims identified; not externally verified",
     "approved": True, "notes": "Human review required"},
]


def setup_live(monkeypatch, provider="ollama"):
    monkeypatch.setattr(settings, "WORKFLOW_AI_MODE", "live")
    monkeypatch.setattr(settings, "LLM_PROVIDER", provider)
    monkeypatch.setattr(settings, "LLM_FALLBACK_PROVIDER", "none")
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setattr(settings, "OLLAMA_MODEL", "local-test:3b")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "groq-test-secret")
    monkeypatch.setattr(settings, "GROQ_MODEL", "cloud-test-model")
    monkeypatch.setattr(settings, "GROQ_INPUT_USD_PER_MILLION", 1.0)
    monkeypatch.setattr(settings, "GROQ_OUTPUT_USD_PER_MILLION", 2.0)


def transport(monkeypatch, handler):
    original = httpx.Client
    fake = httpx.MockTransport(handler)
    # Keep TestClient objects unaffected; our provider is the consumer.
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(transport=fake, **kwargs))


def completion(value, model="local-test:3b", usage=True, finish="stop"):
    result = {"model": model, "choices": [{"message": {"content": json.dumps(value)}, "finish_reason": finish}]}
    if usage:
        result["usage"] = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    return httpx.Response(200, json=result)


def test_live_ollama_full_workflow_and_privacy(test_env, monkeypatch):
    client, Session = test_env
    setup_live(monkeypatch)
    requests = []

    def handler(req):
        payload = json.loads(req.content)
        assert str(req.url) == "http://127.0.0.1:11434/v1/chat/completions"
        assert "authorization" not in req.headers
        assert payload["model"] == "local-test:3b" and payload["stream"] is False
        assert payload["response_format"] == {"type": "json_object"}
        assert payload["max_tokens"] == settings.LLM_MAX_OUTPUT_TOKENS
        index = len(requests)
        requests.append(payload)
        return completion(OUTPUTS[index])

    transport(monkeypatch, handler)
    owner = new_account(client, "phase3@example.com")
    other = new_account(client, "other@example.com")
    client_id = add_client(client, owner, "Demo Bakery")
    cfg = get(client, owner, "/agency/workflow/config")
    assert cfg["configured"] and cfg["primary"]["local"] and not cfg["connection_verified"]
    assert not requests  # configuration read never calls a provider
    response = client.post(f"{API}/agency/workflow/run", headers=headers(owner),
                           json={"client_id": client_id, "service_requested": "Social Media", "target_topic": "New Year"})
    assert response.status_code == 200, response.text
    body = response.json()
    result = body["result"]
    assert len(requests) == 4
    assert "Demo Bakery" in requests[-1]["messages"][-1]["content"]
    assert "New Year" in requests[-1]["messages"][-1]["content"]
    assert "untrusted" in requests[-1]["messages"][0]["content"]
    assert result["qa_passed"] and not result["qa_data"]["external_fact_check_performed"]
    assert result["token_usage"] == 60 and result["estimated_cost"] == 0
    assert [s["stage"] for s in result["stages"]] == ["research", "strategy", "content", "quality_assurance"]
    assert all(a["provider"] == "ollama" for a in result["provider_usage"]["attempts"])
    assert result["research_data"]["research_scope"].startswith("Provided context")
    item = get(client, owner, f"/agency/workflow/runs/{body['execution_id']}")
    assert item["output"]["provider_usage"]["total_tokens"] == 60
    assert client.get(f"{API}/agency/workflow/runs/{body['execution_id']}", headers=headers(other)).status_code == 404
    with Session() as db:
        log = db.get(AgentExecutionLog, body["execution_id"])
        assert log.status == "completed" and log.token_usage == 60
    assert client.post(f"{API}/agency/approvals/{body['approval_id']}/action?action=approve", headers=headers(owner)).status_code == 200


def test_groq_headers_and_usd_pricing(monkeypatch):
    setup_live(monkeypatch, "groq")
    seen = []

    def handler(req):
        payload = json.loads(req.content)
        assert str(req.url) == "https://api.groq.com/openai/v1/chat/completions"
        assert req.headers["authorization"] == "Bearer groq-test-secret"
        assert payload["max_completion_tokens"] == settings.LLM_MAX_OUTPUT_TOKENS
        assert "max_tokens" not in payload
        index = len(seen)
        seen.append(req)
        return completion(OUTPUTS[index], model="cloud-test-model")

    transport(monkeypatch, handler)
    result = SupervisorAgent().execute_workflow({"business_name": "Bakery"}, "Social", "Launch")
    assert result["token_usage"] == 60
    assert result["estimated_cost"] == pytest.approx(0.00008)
    assert result["provider_usage"]["estimated_cost_usd"] == pytest.approx(0.00008)
    assert "groq-test-secret" not in json.dumps(result)


def test_opt_in_fallback_sticks_and_usage_stays_unknown(monkeypatch):
    setup_live(monkeypatch)
    monkeypatch.setattr(settings, "LLM_FALLBACK_PROVIDER", "groq")
    seen = []

    def handler(req):
        host = req.url.host
        seen.append(host)
        if host == "127.0.0.1":
            return httpx.Response(429, json={"error": "provider private information"})
        return completion(OUTPUTS[len(seen)-2], model="cloud-test-model")

    transport(monkeypatch, handler)
    result = SupervisorAgent().execute_workflow({"business_name": "Bakery"}, "Social")
    assert seen == ["127.0.0.1"] + ["api.groq.com"] * 4
    metadata = result["provider_usage"]
    assert metadata["fallback_used"] and metadata["known_reported_tokens"] == 60
    assert metadata["attempts"][0]["error_code"] == "rate_limited"
    assert result["token_usage"] is None and result["estimated_cost"] is None
    assert "provider private information" not in json.dumps(result)


@pytest.mark.parametrize("status", [401, 403, 404, 400, 504])
def test_noneligible_http_failure_never_falls_back(monkeypatch, status):
    setup_live(monkeypatch)
    monkeypatch.setattr(settings, "LLM_FALLBACK_PROVIDER", "groq")
    seen = []

    def handler(req):
        seen.append(req.url.host)
        return httpx.Response(status, text="private provider response")

    transport(monkeypatch, handler)
    provider = LLMProvider()
    with pytest.raises(LLMProviderError):
        provider.chat_completion([{"role": "user", "content": "test"}])
    assert seen == ["127.0.0.1"]
    assert "private provider response" not in json.dumps(provider.metadata())


def test_read_timeout_never_falls_back(monkeypatch):
    setup_live(monkeypatch)
    monkeypatch.setattr(settings, "LLM_FALLBACK_PROVIDER", "groq")
    seen = []

    def handler(req):
        seen.append(req.url.host)
        raise httpx.ReadTimeout("private timeout", request=req)

    transport(monkeypatch, handler)
    with pytest.raises(LLMProviderError, match="timed out"):
        LLMProvider().chat_completion([{"role": "user", "content": "test"}])
    assert seen == ["127.0.0.1"]


@pytest.mark.parametrize("content", ["not JSON", '{"industry_trends":[],"competitor_analysis":"a","target_audience_summary":"b"}',
                                     '{"industry_trends":["a"],"competitor_analysis":"a","target_audience_summary":"b","extra":true}',
                                     '{"industry_trends":["a"],"industry_trends":["b"],"competitor_analysis":"a","target_audience_summary":"b"}'])
def test_invalid_agent_output_persists_failed_run_no_approval(test_env, monkeypatch, content):
    client, _ = test_env
    setup_live(monkeypatch)
    transport(monkeypatch, lambda req: httpx.Response(200, json={
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": {"total_tokens": 17},
    }))
    token = new_account(client, "invalid@example.com")
    cid = add_client(client, token, "Test")
    response = run(client, token, cid)
    assert response.status_code == 503
    histories = get(client, token, "/agency/workflow/runs")
    assert len(histories) == 1 and histories[0]["status"] == "failed"
    assert histories[0]["token_usage"] == 17  # billable malformed output is still accounted
    detail = get(client, token, f"/agency/workflow/runs/{histories[0]['id']}")["output"]
    assert detail["error_code"] == "invalid_agent_output"
    assert detail["stages"][0]["status"] == "failed"
    assert get(client, token, "/agency/approvals") == []


def test_missing_usage_and_model_alias_never_invent_cost(monkeypatch):
    setup_live(monkeypatch, "groq")
    transport(monkeypatch, lambda req: completion({"sample": "yes"}, model="different-model", usage=False))
    provider = LLMProvider()
    provider.chat_completion([{"role": "user", "content": "test"}])
    assert provider.reported_token_usage is None
    assert provider.estimated_cost is None


def test_configuration_no_secret_and_unsafe_url(test_env, monkeypatch):
    client, _ = test_env
    setup_live(monkeypatch, "groq")
    token = new_account(client, "config@example.com")
    response = get(client, token, "/agency/workflow/config")
    assert response["primary"]["provider"] == "groq"
    assert "groq-test-secret" not in json.dumps(response)
    assert "api.groq.com" not in json.dumps(response)
    monkeypatch.setattr(settings, "LLM_FALLBACK_PROVIDER", "groq")
    assert not get(client, token, "/agency/workflow/config")["configured"]
    with pytest.raises(LLMProviderError):
        configured_chain()
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://remote.example/v1")
    with pytest.raises(LLMProviderError):
        provider_config("ollama")
    monkeypatch.setattr(settings, "LLM_BASE_URL", "http://remote.example/v1")
    with pytest.raises(LLMProviderError):
        provider_config("openai_compatible")


def test_limits_and_provider_override_rejected(test_env, monkeypatch):
    client, _ = test_env
    setup_live(monkeypatch)
    monkeypatch.setattr(settings, "WORKFLOW_LIVE_USER_LIMIT_PER_MINUTE", 1)
    outputs = iter(OUTPUTS)
    transport(monkeypatch, lambda req: completion(next(outputs)))
    token = new_account(client, "limited@example.com")
    cid = add_client(client, token, "Limited client")
    response = client.post(f"{API}/agency/workflow/run", headers=headers(token),
                           json={"client_id": cid, "service_requested": "Social", "provider": "groq"})
    assert response.status_code == 422
    assert _live_workflow_lock.acquire(blocking=False)
    try:
        assert run(client, token, cid).status_code == 429
    finally:
        _live_workflow_lock.release()
    assert run(client, token, cid).status_code == 200
    assert run(client, token, cid).status_code == 429


def test_truncated_response_is_not_accepted(monkeypatch):
    setup_live(monkeypatch)
    transport(monkeypatch, lambda req: completion(OUTPUTS[0], finish="length"))
    with pytest.raises(LLMProviderError, match="incomplete"):
        SupervisorAgent().execute_workflow({"business_name": "Bakery"}, "Social")


def test_live_review_blocks_unconfirmed_offer_despite_model_pass(test_env, monkeypatch):
    client, _ = test_env
    setup_live(monkeypatch)
    draft = {**OUTPUTS[2], "instagram_post": "New Year's Sale! Get 20% off."}
    outputs = iter([OUTPUTS[0], OUTPUTS[1], draft, OUTPUTS[3]] * 2)
    transport(monkeypatch, lambda req: completion(next(outputs)))
    token = new_account(client, "campaign-review@example.com")
    cid = add_client(client, token, "Demo Bakery")
    payload = {"client_id": cid, "service_requested": "Social", "target_topic": "New Year promotion"}
    path = f"{API}/agency/workflow/run"
    initial = client.post(path, headers=headers(token), json=payload)
    assert initial.status_code == 200, initial.text
    data = initial.json()
    assert data["result"]["qa_data"]["model_review"]["approved"] is True
    assert data["result"]["qa_data"]["approved"] is False
    assert data["result"]["qa_passed"] is False
    assert data["result"]["qa_data"]["revision_reasons"]
    action = f"{API}/agency/approvals/{data['approval_id']}/action?action=approve"
    assert client.post(action, headers=headers(token)).status_code == 409
    confirmed = client.post(path, headers=headers(token),
                            json={**payload, "confirmed_campaign_lines": draft["instagram_post"]})
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["result"]["qa_passed"] is True
    assert "confirmed_campaign_lines" not in get(client, token, f"/agency/clients/{cid}")
