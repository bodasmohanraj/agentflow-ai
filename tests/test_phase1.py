from datetime import timedelta
import hashlib

import bcrypt
import pytest
from types import SimpleNamespace

from jose import jwt

from backend.app.agents import llm_provider
from backend.app.agents.llm_provider import LLMProviderError
from backend.app.api import agency
from backend.app.core.config import settings
from backend.app.core.security import ARGON2_PREFIX, create_access_token, get_password_hash, verify_password
from backend.app.core.time import utc_now_db
from backend.app.models.models import AgentExecutionLog, ApprovalRequest, Client, Project, Strategy, User

API = "/api/v1"
PASSWORD = "TestingPassword123!"
NEW_PASSWORD = "A-DifferentPassword123!"


def register(client, email, password=PASSWORD, **extra):
    return client.post(f"{API}/auth/register", json={"email": email, "password": password, **extra})


def login(client, email, password=PASSWORD):
    return client.post(f"{API}/auth/login", data={"username": email, "password": password})


def headers(token):
    return {"Authorization": f"Bearer {token}"}


def new_account(client, email):
    assert register(client, email).status_code == 200
    response = login(client, email)
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def add_client(client, token, name):
    response = client.post(f"{API}/agency/clients", headers=headers(token), json={"business_name": name})
    assert response.status_code == 200
    return response.json()["id"]


def run(client, token, client_id):
    return client.post(f"{API}/agency/workflow/run", headers=headers(token),
                       json={"client_id": client_id, "service_requested": "Social marketing"})


def get(client, token, path):
    result = client.get(API + path, headers=headers(token))
    assert result.status_code == 200, result.text
    return result.json()


def test_password_hash_and_legacy():
    password = "long unicode " + "🔑" * 30
    first, second = get_password_hash(password), get_password_hash(password)
    assert first.startswith(ARGON2_PREFIX)
    assert first != second
    assert verify_password(password, first)
    assert not verify_password(password + "x", first)
    assert not verify_password(password, "malformed")
    salt = "old_salt"
    legacy = f"sha256${salt}${hashlib.sha256((password + salt).encode()).hexdigest()}"
    assert verify_password(password, legacy)
    assert not verify_password("wrong", legacy)
    bcrypt_legacy = bcrypt.hashpw(b"old password", bcrypt.gensalt(rounds=10)).decode()
    assert verify_password("old password", bcrypt_legacy)
    assert not verify_password("wrong", bcrypt_legacy)


def test_registration_validation_and_role(test_env):
    client, Session = test_env
    assert register(client, "bad-email").status_code == 422
    assert register(client, "demo@agentflow.test", "short").status_code == 422
    registered = register(client, " Demo@AgentFlow.test ", role="admin")
    assert registered.status_code == 200, registered.text
    assert registered.json()["email"] == "demo@agentflow.test"
    assert registered.json()["role"] == "client"
    assert "hashed_password" not in registered.json()
    assert register(client, "DEMO@agentflow.test").status_code == 400
    with Session() as db:
        assert db.query(User).one().hashed_password.startswith(ARGON2_PREFIX)


def test_legacy_demo_login_upgrades_hash(test_env):
    client, Session = test_env
    salt = "legacy_salt"
    legacy = f"sha256${salt}${hashlib.sha256((PASSWORD + salt).encode()).hexdigest()}"
    with Session() as db:
        db.add(User(email="demo@agentflow.test", hashed_password=legacy, role="client", is_active=True))
        db.commit()
    response = login(client, "demo@agentflow.test")
    assert response.status_code == 200, response.text
    assert get(client, response.json()["access_token"], "/auth/me")["email"] == "demo@agentflow.test"
    with Session() as db:
        assert db.query(User).one().hashed_password.startswith(ARGON2_PREFIX)


def test_login_rejects_missing_wrong_and_inactive(test_env):
    client, Session = test_env
    assert register(client, "user@example.com").status_code == 200
    assert login(client, "none@example.com").status_code == 401
    assert login(client, "user@example.com", "wrong").status_code == 401
    with Session() as db:
        db.query(User).filter_by(email="user@example.com").one().is_active = False
        db.commit()
    assert login(client, "user@example.com").status_code == 401


def test_jwt_and_password_change_invalidate_old_token(test_env):
    client, _ = test_env
    token = new_account(client, "user@example.com")
    assert get(client, token, "/auth/me")["email"] == "user@example.com"
    invalid = client.get(f"{API}/auth/me", headers=headers("not-a-token"))
    assert invalid.status_code == 401
    expired = create_access_token("user@example.com", expires_delta=timedelta(seconds=-10))
    no_version = jwt.encode({"sub": "user@example.com", "exp": 9999999999, "iat": 1},
                            settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    for old in (expired, no_version):
        assert client.get(f"{API}/auth/me", headers=headers(old)).status_code == 401
    response = client.post(f"{API}/auth/change-password", headers=headers(token),
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD})
    assert response.status_code == 200, response.text
    assert client.get(f"{API}/auth/me", headers=headers(token)).status_code == 401
    assert get(client, response.json()["access_token"], "/auth/me")["email"] == "user@example.com"
    assert login(client, "user@example.com", PASSWORD).status_code == 401
    assert login(client, "user@example.com", NEW_PASSWORD).status_code == 200


def test_auth_rate_limit(test_env, monkeypatch):
    client, _ = test_env
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_MAX_ATTEMPTS", 2)
    assert login(client, "unknown@example.com").status_code == 401
    assert login(client, "unknown@example.com").status_code == 401
    response = login(client, "unknown@example.com")
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) >= 1


def test_tenant_isolation_and_mock_workflow_approval(test_env):
    client, Session = test_env
    first = new_account(client, "one@example.com")
    second = new_account(client, "two@example.com")
    one = add_client(client, first, "Tenant One")
    two = add_client(client, second, "Tenant Two")
    assert [c["id"] for c in get(client, first, "/agency/clients")] == [one]
    assert run(client, second, one).status_code == 404

    first_run = run(client, first, one)
    assert first_run.status_code == 200, first_run.text
    second_run = run(client, second, two)
    assert second_run.status_code == 200, second_run.text
    result = first_run.json()
    assert result["result"]["run_mode"] == "mock"
    assert result["result"]["qa_passed"] is False
    assert result["result"]["qa_data"]["status"] == "not_run"

    with Session() as db:
        log = db.get(AgentExecutionLog, result["execution_id"])
        assert log.client_id == one and log.run_mode == "mock"
        assert log.execution_time_ms >= 0
        assert log.token_usage == 0 and log.estimated_cost == 0.0
        # Legacy/unowned rows must not leak into tenant-level counts.
        db.add(AgentExecutionLog(agent_name="legacy", task="legacy", status="completed", client_id=None))
        db.add_all([Strategy(title="First strategy", client_id=one),
                    Strategy(title="Other strategy", client_id=two),
                    Project(name="Other project", client_id=two, status="active")])
        db.commit()

    stats = get(client, first, "/agency/dashboard/stats")
    assert stats["completed_tasks"] == 1 and stats["total_clients"] == 1
    assert stats["pending_approvals"] == 1 and stats["active_projects"] == 0
    summary = get(client, first, "/agency/analytics/summary")
    assert summary["total_agent_executions"] == 1 and summary["total_strategies"] == 1
    assert [row["title"] for row in get(client, first, "/agency/analytics/strategies")] == ["First strategy"]
    kpis = get(client, first, "/agency/analytics/kpis?days=30")
    assert kpis["success_count"] == 1 and kpis["top_clients"][0]["name"] == "Tenant One"
    assert kpis["top_clients"][0]["strategies"] == 1
    assert client.get(f"{API}/agency/analytics/kpis?days=0", headers=headers(first)).status_code == 422

    approval_id = result["approval_id"]
    assert [a["id"] for a in get(client, first, "/agency/approvals")] == [approval_id]
    action = f"{API}/agency/approvals/{approval_id}/action"
    assert client.post(action, params={"action": "reject"}, headers=headers(second)).status_code == 404
    assert client.post(action, params={"action": "approve"}, headers=headers(first)).status_code == 409
    assert client.post(action, params={"action": "reject"}, headers=headers(first)).status_code == 200
    assert client.post(action, params={"action": "reject"}, headers=headers(first)).status_code == 409


def test_failed_workflow_persists_failure_without_approval(test_env, monkeypatch):
    client, Session = test_env
    token = new_account(client, "user@example.com")
    client_id = add_client(client, token, "Client")

    class BrokenSupervisor:
        ai_mode = "live"
        provider = SimpleNamespace(reported_token_usage=None)

        def execute_workflow(self, *args):
            raise LLMProviderError("provider unavailable")

    monkeypatch.setattr(agency, "SupervisorAgent", BrokenSupervisor)
    assert run(client, token, client_id).status_code == 503
    assert get(client, token, "/agency/analytics/summary")["failed_executions"] == 1
    assert get(client, token, "/agency/approvals") == []
    with Session() as db:
        item = db.query(AgentExecutionLog).one()
        assert item.client_id == client_id and item.status == "failed"
        assert item.token_usage is None and item.estimated_cost is None


def test_live_qa_and_usage_approve_once(test_env, monkeypatch):
    client, Session = test_env
    token = new_account(client, "user@example.com")
    client_id = add_client(client, token, "Client")

    class FakeLiveSupervisor:
        ai_mode = "live"
        provider = SimpleNamespace(reported_token_usage=120)

        def execute_workflow(self, *args):
            return {"qa_data": {"approved": True}, "content_data": {"text": "test"},
                    "token_usage": 120, "estimated_cost": None}

    monkeypatch.setattr(agency, "SupervisorAgent", FakeLiveSupervisor)
    result = run(client, token, client_id)
    assert result.status_code == 200
    execution = result.json()
    with Session() as db:
        item = db.get(AgentExecutionLog, execution["execution_id"])
        assert item.token_usage == 120 and item.estimated_cost is None
    path = f"{API}/agency/approvals/{execution['approval_id']}/action"
    assert client.post(path, params={"action": "approve"}, headers=headers(token)).status_code == 200
    assert client.post(path, params={"action": "approve"}, headers=headers(token)).status_code == 409


def test_kpi_windows_and_tenant_scoping(test_env):
    client, Session = test_env
    one = new_account(client, "one@example.com")
    two = new_account(client, "two@example.com")
    now = utc_now_db()
    with Session() as db:
        one_id = db.query(User).filter_by(email="one@example.com").one().id
        two_id = db.query(User).filter_by(email="two@example.com").one().id
        # Current 2, immediately preceding 1, older 1 (not counted).
        for idx, age in enumerate([2, 4, 35, 70]):
            db.add(Client(business_name=f"One {idx}", user_id=one_id, created_at=now-timedelta(days=age)))
        db.add(Client(business_name="Other", user_id=two_id, created_at=now-timedelta(days=1)))
        db.flush()
        owned = db.query(Client).filter_by(user_id=one_id).first()
        for age in (1, 35):
            db.add(AgentExecutionLog(client_id=owned.id, agent_name="Supervisor", task="test",
                                     status="completed", created_at=now-timedelta(days=age)))
        db.commit()
    data = get(client, one, "/agency/analytics/kpis?days=30")
    assert data["client_growth_last_30d"] == 100.0
    assert data["agent_execution_trend"] == 0.0
    assert data["period_days"] == 30
    assert get(client, two, "/agency/analytics/kpis")["client_growth_last_30d"] is None


def test_provider_reported_tokens_only(monkeypatch):
    import httpx
    responses = iter([
        {"choices": [{"message": {"content": "{}"}}], "usage": {"total_tokens": 12}},
        {"choices": [{"message": {"content": "{}"}}], "usage": {"total_tokens": 18}},
        {"choices": [{"message": {"content": "{}"}}]},
    ])
    original_client = httpx.Client
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=next(responses)))
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original_client(transport=transport, **kwargs))
    monkeypatch.setattr(settings, "FREELLMAPI_BASE_URL", "https://provider.example/v1")
    monkeypatch.setattr(settings, "FREELLMAPI_API_KEY", "test-only")
    provider = llm_provider.FreeLLMAPIProvider()
    for _ in range(2):
        provider.chat_completion([{"role": "user", "content": "test"}])
    assert provider.reported_token_usage == 30
    provider.chat_completion([{"role": "user", "content": "test"}])
    assert provider.reported_token_usage is None


def test_legacy_bcrypt_login_upgrades_hash(test_env):
    client, Session = test_env
    legacy = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=10)).decode()
    with Session() as db:
        db.add(User(email="bcrypt@example.com", hashed_password=legacy, role="client", is_active=True))
        db.commit()
    assert login(client, "bcrypt@example.com").status_code == 200
    with Session() as db:
        assert db.query(User).one().hashed_password.startswith(ARGON2_PREFIX)


def test_production_settings_reject_mock_and_short_secret():
    from pydantic import ValidationError
    from backend.app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(ENVIRONMENT="production", SECRET_KEY="short", WORKFLOW_AI_MODE="live")
    with pytest.raises(ValidationError):
        Settings(ENVIRONMENT="production", SECRET_KEY="x" * 32, WORKFLOW_AI_MODE="mock")


def test_live_qa_rejection_cannot_be_approved(test_env, monkeypatch):
    client, Session = test_env
    token = new_account(client, "user@example.com")
    client_id = add_client(client, token, "Client")

    class FakeRejectedSupervisor:
        ai_mode = "live"
        provider = SimpleNamespace(reported_token_usage=None)

        def execute_workflow(self, *args):
            return {"qa_data": {"approved": False}, "content_data": {"text": "not verified"},
                    "token_usage": None, "estimated_cost": None}

    monkeypatch.setattr(agency, "SupervisorAgent", FakeRejectedSupervisor)
    result = run(client, token, client_id)
    assert result.status_code == 200
    approval_id = result.json()["approval_id"]
    with Session() as db:
        approval = db.get(ApprovalRequest, approval_id)
        assert approval.action_type == "Review Draft" and not approval.qa_passed
    path = f"{API}/agency/approvals/{approval_id}/action"
    assert client.post(path, params={"action": "approve"}, headers=headers(token)).status_code == 409
