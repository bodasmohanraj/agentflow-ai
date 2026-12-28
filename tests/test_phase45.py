"""Background execution, data integrity, and production boundaries."""
from datetime import timedelta
import json

import httpx
import pytest
from pydantic import ValidationError

from backend.app import queue
from backend.app.core.config import settings, Settings
from backend.app.core.time import utc_now_db
from backend.app.models.models import AgentExecutionLog, ApprovalRequest, WorkflowJob, User
from test_phase1 import API, add_client, get, headers, new_account, run
from test_phase3 import OUTPUTS, setup_live, transport, completion

BASE = f"{API}/agency/workflow"
CHANNELS = ("instagram_post", "linkedin_post", "blog_article")
BAKERY = {
    "instagram_post": "Join our journey to a healthier, more sustainable future! Discover our delicious, organic, and personalized baked goods. Share your favorite recipes and get exclusive discounts on your first order.",
    "linkedin_post": "Our healthy, organic and sustainable baked goods. Get exclusive discounts on your first order.",
}
BAKERY["blog_article"] = BAKERY["instagram_post"]


def prepare(api):
    token = new_account(api, "agency@example.com")
    cid = add_client(api, token, "Demo Bakery")
    body = dict(request_id="campaign_1234567890", client_id=cid, service_requested="Social media",
                target_topic="New Year", max_revisions=1)
    return token, body


def post(api, token, body):
    return api.post(BASE + "/jobs", headers=headers(token), json=body)


def enqueue(api, token, body):
    response = post(api, token, body)
    assert response.status_code == 202, response.text
    return response.json()["execution_id"]


def draft(copy, review=OUTPUTS[3]):
    return [{field: copy[field]} for field in CHANNELS] + [review]


def result(api, token, rid):
    return get(api, token, f"/agency/workflow/runs/{rid}")


def test_three_channel_repair_and_approval(test_env, monkeypatch):
    api, sessions = test_env
    token, body = prepare(api)
    setup_live(monkeypatch)
    monkeypatch.setattr(settings, "OLLAMA_WRITING_MODEL", "writer:3b")
    calls = []
    outputs = iter(OUTPUTS[:2] + draft(BAKERY) + draft(OUTPUTS[2]))
    rid = enqueue(api, token, body)
    assert result(api, token, rid)["status"] == "queued"

    def handler(request):
        payload = json.loads(request.content)
        with sessions() as db:
            state = db.get(AgentExecutionLog, rid)
            assert state.status == "running"
            calls.append((state.output["current_stage"], payload))
        return completion(next(outputs))

    transport(monkeypatch, handler)
    assert queue.process_one(sessions)
    assert not queue.process_one(sessions)
    data = result(api, token, rid)
    out = data["output"]
    assert data["status"] == "completed" and out["qa_passed"]
    assert data["token_usage"] == 150
    assert len(calls) == 10
    assert [stage for stage, _ in calls] == ["research", "strategy"] + [
        "write_instagram_post", "write_linkedin_post", "write_blog_article", "quality_assurance"] * 2
    for stage, payload in calls:
        assert payload["model"] == ("writer:3b" if stage.startswith("write_") else "local-test:3b")
    issues = " ".join(out["draft_history"][0]["qa_data"]["revision_reasons"])
    for word in ("organic", "personalized", "discounts", "healthier", "sustainable", "repeat", "80–150", "150–250"):
        assert word in issues
    assert "discounts" in calls[6][1]["messages"][1]["content"]
    with sessions() as db:
        assert db.get(WorkflowJob, rid).inputs is None
        approval = db.query(ApprovalRequest).one()
        assert approval.payload["blog_article"] == OUTPUTS[2]["blog_article"]
        assert approval.status == "pending" and approval.qa_passed


def test_repeated_model_rejection_stops_early(test_env, monkeypatch):
    api, sessions = test_env
    token, body = prepare(api)
    setup_live(monkeypatch)
    declined = dict(OUTPUTS[3], approved=False, notes="Wrong topic")
    outputs = iter(OUTPUTS[:2] + draft(OUTPUTS[2], declined) + draft(OUTPUTS[2]))
    transport(monkeypatch, lambda req: completion(next(outputs)))
    rid = enqueue(api, token, dict(body, max_revisions=2))
    queue.process_one(sessions)
    data = result(api, token, rid)["output"]
    assert not data["qa_passed"] and "repeats" in data["qa_data"]["revision_reasons"][-1]
    assert len(data["provider_usage"]["attempts"]) == 10
    req = get(api, token, "/agency/approvals")[0]
    assert not req["qa_passed"]
    assert api.post(f"{API}/agency/approvals/{req['id']}/action?action=approve",
                    headers=headers(token)).status_code == 409


def test_tenant_idempotency_and_cancellation(test_env):
    api, sessions = test_env
    token, body = prepare(api)
    other = new_account(api, "another@example.com")
    assert post(api, other, body).status_code == 404
    rid = enqueue(api, token, body)
    assert enqueue(api, token, body) == rid
    assert post(api, token, dict(body, target_topic="Changed")).status_code == 409
    url = f"{BASE}/runs/{rid}/cancel"
    assert api.post(url, headers=headers(other)).status_code == 404
    assert api.get(f"{BASE}/runs/{rid}", headers=headers(other)).status_code == 404
    assert api.post(url, headers=headers(token)).status_code == 200
    assert api.post(url, headers=headers(token)).status_code == 409
    assert not queue.process_one(sessions)
    assert result(api, token, rid)["status"] == "cancelled"
    assert not get(api, token, "/agency/approvals")


def test_cancel_during_final_qa(test_env, monkeypatch):
    api, sessions = test_env
    token, body = prepare(api)
    setup_live(monkeypatch)
    rid = enqueue(api, token, body)
    outputs = iter(OUTPUTS[:2] + draft(OUTPUTS[2]))

    def provider(request):
        value = next(outputs)
        if "approved" in value:
            with sessions() as db:
                assert queue.cancel(db, rid)
        return completion(value)
    transport(monkeypatch, provider)
    queue.process_one(sessions)
    assert result(api, token, rid)["status"] == "cancelled"
    assert not get(api, token, "/agency/approvals")


def test_limits_recovery_and_closed_configuration(test_env, monkeypatch):
    api, sessions = test_env
    token, body = prepare(api)
    monkeypatch.setattr(settings, "WORKFLOW_QUEUE_LIMIT", 1)
    assert post(api, token, dict(body, max_revisions=3)).status_code == 422
    assert post(api, token, dict(body, provider="cloud")).status_code == 422
    rid = enqueue(api, token, body)
    assert post(api, token, dict(body, request_id="another_campaign_123")).status_code == 429
    assert queue.claim(sessions)[0] == rid
    assert queue.claim(sessions) is None
    with sessions() as db:
        db.get(WorkflowJob, rid).touched_at = utc_now_db() - timedelta(days=1)
        db.commit()
    assert not queue.process_one(sessions)
    assert result(api, token, rid)["output"]["error_code"] == "interrupted"
    monkeypatch.setattr(settings, "WORKFLOW_AI_ENABLED", False)
    assert post(api, token, dict(body, request_id="another_campaign_123")).status_code == 503
    assert run(api, token, body["client_id"]).status_code == 409
    assert get(api, token, "/agency/workflow/config")["configured"] is False
    monkeypatch.setattr(settings, "REGISTRATION_ENABLED", False)
    assert api.post(f"{API}/auth/register", json={"email": "stranger@example.com",
                    "password": "example-only-1234"}).status_code == 403


@pytest.mark.parametrize("kind", ["provider", "ownership", "timeout", "invalid"])
def test_closed_failures(test_env, monkeypatch, kind):
    api, sessions = test_env
    token, body = prepare(api)
    setup_live(monkeypatch)
    calls = []
    def handle(req):
        calls.append(req)
        if kind == "timeout":
            raise httpx.ReadTimeout("never-log", request=req)
        return completion({"err": "never-log"})
    transport(monkeypatch, handle)
    rid = enqueue(api, token, body)
    if kind == "provider":
        monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    if kind == "ownership":
        with sessions() as db:
            db.query(User).one().is_active = False
            db.commit()
    queue.process_one(sessions)
    assert len(calls) == int(kind in ("timeout", "invalid"))
    with sessions() as db:
        log = db.get(AgentExecutionLog, rid)
        assert log.status == "failed" and "never-log" not in json.dumps(log.output)
        assert db.query(ApprovalRequest).count() == 0


def test_production_guards():
    cfg = dict(ENVIRONMENT="production", SECRET_KEY="x"*40, WORKFLOW_AI_MODE="live",
               WORKFLOW_AI_ENABLED=False, DATABASE_URL="postgresql://db/base",
               CORS_ORIGINS="https://agency.example")
    assert Settings(**cfg).allowed_origins == ["https://agency.example"]
    for key, value in [("CORS_ORIGINS", "*"), ("CORS_ORIGINS", "http://foo.com"),
                       ("CORS_ORIGINS", ""), ("DATABASE_URL", "sqlite://")]:
        with pytest.raises(ValueError):
            Settings(**{**cfg, key: value})
