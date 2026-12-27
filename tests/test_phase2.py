"""Workspace CRUD and workflow history regressions against isolated databases."""
from test_phase1 import API, new_account, add_client, headers, run


def test_client_profile_isolation(test_env):
    client, _ = test_env
    a, b = [new_account(client, f"{name}@agentflow.test") for name in ("one", "two")]
    owned = add_client(client, a, "Original")
    path = f"{API}/agency/clients/{owned}"
    assert client.get(path, headers=headers(b)).status_code == 404
    assert client.patch(path, headers=headers(b), json={"business_name": "Stolen"}).status_code == 404
    assert client.patch(path, headers=headers(a), json={"user_id": 999}).status_code == 422
    for value in ("  ", None):
        assert client.patch(path, headers=headers(a), json={"business_name": value}).status_code == 422
    updated = client.patch(path, headers=headers(a), json={"business_name": "  Renamed  ", "industry": "Food"})
    assert updated.status_code == 200, updated.text
    assert updated.json()["business_name"] == "Renamed"
    assert client.get(path, headers=headers(a)).json()["industry"] == "Food"


def test_project_crud_isolation(test_env):
    client, _ = test_env
    a, b = [new_account(client, f"{name}@agentflow.test") for name in ("one", "two")]
    owned = add_client(client, a, "Client A")
    path = f"{API}/agency/projects"
    data = {"client_id": owned, "name": "Summer campaign", "status": "planned"}
    assert client.post(path, headers=headers(b), json=data).status_code == 404
    assert client.post(path, headers=headers(a), json={**data, "status": "invalid"}).status_code == 422
    created = client.post(path, headers=headers(a), json=data)
    assert created.status_code == 201, created.text
    item = path + "/" + str(created.json()["id"])
    assert client.get(path, headers=headers(b)).json() == []
    for method in ("get", "delete"):
        assert getattr(client, method)(item, headers=headers(b)).status_code == 404
    assert client.patch(item, headers=headers(b), json={"status": "completed"}).status_code == 404
    assert client.patch(item, headers=headers(a), json={"client_id": 99}).status_code == 422
    assert client.patch(item, headers=headers(a), json={"status": None}).status_code == 422
    assert client.patch(item, headers=headers(a), json={"status": "completed"}).json()["status"] == "completed"
    assert client.get(f"{API}/agency/dashboard/stats", headers=headers(a)).json()["completed_projects"] == 1
    assert client.delete(item, headers=headers(a)).status_code == 204
    assert client.get(item, headers=headers(a)).status_code == 404


def test_strategy_crud_isolation(test_env):
    client, _ = test_env
    a, b = [new_account(client, f"{name}@agentflow.test") for name in ("one", "two")]
    owned = add_client(client, a, "Client A")
    path = f"{API}/agency/strategies"
    data = {"client_id": owned, "title": "Launch", "kpis_and_metrics": {"conversion": 3}}
    assert client.post(path, headers=headers(b), json=data).status_code == 404
    created = client.post(path, headers=headers(a), json=data)
    assert created.status_code == 201, created.text
    item = path + "/" + str(created.json()["id"])
    assert client.get(path, headers=headers(b)).json() == []
    assert client.get(item, headers=headers(b)).status_code == 404
    assert client.patch(item, headers=headers(b), json={"title": "Stolen"}).status_code == 404
    assert client.delete(item, headers=headers(b)).status_code == 404
    assert client.patch(item, headers=headers(a), json={"title": None}).status_code == 422
    updated = client.patch(item, headers=headers(a), json={"executive_summary": "New summary"})
    assert updated.json()["kpis_and_metrics"] == {"conversion": 3}
    assert client.get(f"{API}/agency/analytics/summary", headers=headers(a)).json()["total_strategies"] == 1
    assert client.delete(item, headers=headers(a)).status_code == 204


def test_workflow_history_and_approval_scope(test_env):
    client, _ = test_env
    a, b = [new_account(client, f"{name}@agentflow.test") for name in ("one", "two")]
    owned = add_client(client, a, "Client A")
    r = run(client, a, owned)
    assert r.status_code == 200, r.text
    path = f"{API}/agency/workflow/runs"
    item = path + "/" + str(r.json()["execution_id"])
    listing = client.get(path, headers=headers(a)).json()
    assert len(listing) == 1 and listing[0]["run_mode"] == "mock"
    assert "output" not in listing[0]
    assert client.get(path + "?offset=1", headers=headers(a)).json() == []
    assert client.get(path + "?limit=101", headers=headers(a)).status_code == 422
    assert client.get(path, headers=headers(b)).json() == []
    assert client.get(item, headers=headers(b)).status_code == 404
    detail = client.get(item, headers=headers(a)).json()
    assert detail["output"]["qa_data"]["approved"] is False
    assert client.get(f"{API}/agency/workflow/config", headers=headers(a)).json() == {"mode": "mock"}
    approval = client.get(f"{API}/agency/approvals", headers=headers(a)).json()[0]
    assert approval["qa_passed"] is False
    assert client.post(f"{API}/agency/approvals/{approval['id']}/action?action=approve", headers=headers(a)).status_code == 409
