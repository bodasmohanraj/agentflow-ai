"""Isolated test databases; never open the developer's local .env or database."""
import os

os.environ["ENVIRONMENT"] = "development"
os.environ["SECRET_KEY"] = "phase1-test-only-key-never-use-in-production"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["WORKFLOW_AI_MODE"] = "mock"
os.environ["WORKFLOW_WORKER_ENABLED"] = "false"
os.environ["WORKFLOW_AI_ENABLED"] = "true"
os.environ["WORKFLOW_QUEUE_LIMIT"] = "3"
os.environ["OLLAMA_WRITING_MODEL"] = ""
os.environ["REGISTRATION_ENABLED"] = "true"
os.environ["WORKFLOW_MAX_REVISIONS"] = "2"
os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "60"
os.environ["AUTH_RATE_LIMIT_MAX_ATTEMPTS"] = "100"
os.environ["AUTH_RATE_LIMIT_WINDOW_SECONDS"] = "60"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.core.rate_limit import auth_limiter
from backend.app.api.agency import workflow_limiter
from backend.app.db.session import Base, get_db
from backend.app.main import app


@pytest.fixture()
def test_env():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with Session() as db:
            yield db

    app.dependency_overrides[get_db] = override
    auth_limiter.clear()
    workflow_limiter.clear()
    try:
        with TestClient(app) as client:
            yield client, Session
    finally:
        app.dependency_overrides.clear()
        auth_limiter.clear()
        workflow_limiter.clear()
        engine.dispose()
