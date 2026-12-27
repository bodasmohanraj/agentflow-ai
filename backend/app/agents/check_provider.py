"""Operator CLI: validate configuration or explicitly send a small test request."""
import argparse
import json

from backend.app.agents.llm_provider import LLMProvider, LLMProviderError, configured_chain


def main() -> int:
    parser = argparse.ArgumentParser(description="Check AgentFlow's server-side AI provider configuration")
    parser.add_argument("--send", action="store_true", help="Send a small test request to primary only (may incur a fee)")
    args = parser.parse_args()
    try:
        configs = configured_chain()
        print(json.dumps({"configured": True, "primary": configs[0].public(),
                          "fallback": configs[1].public() if len(configs) > 1 else None}, indent=2))
        if not args.send:
            print("Configuration only. No request sent; connection is not verified.")
            return 0
        # Never test a fallback implicitly. The sample contains no client data.
        provider = LLMProvider([configs[0]])
        provider.stage = "connection_check"
        response = provider.chat_completion([
            {"role": "system", "content": "Return only a JSON object."},
            {"role": "user", "content": 'Reply with exactly {"check":"OK"}.'},
        ], max_tokens=64, json_mode=True)
        try:
            check = json.loads(response["content"])
        except (TypeError, ValueError) as exc:
            raise LLMProviderError("Connection responded but structured output failed", code="invalid_agent_output") from exc
        if check != {"check": "OK"}:
            raise LLMProviderError("Connection responded but structured output failed", code="invalid_agent_output")
        print(json.dumps({"connection_check": "passed", "usage": provider.metadata()}, indent=2))
        print("One structured response validated. Run a full campaign to test all four stages.")
        return 0
    except LLMProviderError as exc:
        print(json.dumps({"connection_check": "failed", "code": exc.code, "message": str(exc)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
