"""Integration smoke for a disposable CI database only."""
import os
from time import monotonic, sleep

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.core.config import settings


def check():
    if (not os.getenv("TEST_POSTGRES_URL") or settings.DATABASE_URL != os.environ["TEST_POSTGRES_URL"]
            or settings.WORKFLOW_AI_MODE != "mock" or settings.ENVIRONMENT != "development"):
        raise RuntimeError("Expected an isolated development test database")
    with TestClient(app) as api:
        assert api.get("/ready").status_code == 200
        root = "/api/v1"
        identity = {"email": "ci@example.com", "password": "test-account-ci-1234"}
        assert api.post(root + "/auth/register", json=identity).status_code == 200
        token = api.post(root + "/auth/login", data={"username": identity["email"],
                                                     "password": identity["password"]}).json()["access_token"]
        headers = {"Authorization": "Bearer " + token}
        root += "/agency"
        client = api.post(root + "/clients", headers=headers, json={"business_name": "Demo Bakery"}).json()
        body = {"request_id": "test-smoke-123456", "client_id": client["id"], "service_requested": "Marketing"}
        run = api.post(root + "/workflow/jobs", headers=headers, json=body)
        assert run.status_code == 202, run.text
        url = root + "/workflow/runs/" + str(run.json()["execution_id"])
        until = monotonic() + 10
        while monotonic() < until:
            detail = api.get(url, headers=headers).json()
            if detail["status"] == "completed":
                assert not detail["output"]["qa_passed"]
                assert len(api.get(root + "/approvals", headers=headers).json()) == 1
                return
            sleep(0.1)
        raise AssertionError("Queue did not finish")


if __name__ == "__main__":
    check()
