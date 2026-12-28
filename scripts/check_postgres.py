"""Run against a temporary CI Postgres database, never the live service."""
import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect, text


def verify():
    url = os.environ["TEST_POSTGRES_URL"]
    env = dict(os.environ, DATABASE_URL=url, ENVIRONMENT="development", WORKFLOW_AI_MODE="mock",
               SECRET_KEY="disposable-test-only-no-deployments")
    engine = create_engine(url.replace("postgresql://", "postgresql+psycopg2://", 1))
    if inspect(engine).get_table_names():
        raise RuntimeError("This test requires an empty disposable database")

    def upgrade():
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True)

    upgrade()
    upgrade()
    with engine.begin() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == "20261228_0003"
        # Recreate the observed legacy shape inside a temporary isolated schema.
        db.execute(text("CREATE SCHEMA legacy_test"))
        db.execute(text("SET LOCAL search_path = legacy_test"))
        db.execute(text("CREATE TABLE alembic_version (version_num varchar PRIMARY KEY)"))
        db.execute(text("INSERT INTO alembic_version VALUES ('20261123_0002')"))
        for name in ("users", "clients", "approval_requests", "agent_execution_logs"):
            db.execute(text(f"CREATE TABLE {name} (id integer primary key)"))
            db.execute(text(f"INSERT INTO {name} VALUES (1)"))
        db.exec_driver_sql(Path("scripts/neon_legacy_upgrade.sql").read_text())
        assert db.scalar(text("SELECT token_version FROM users")) == 0
        assert db.scalar(text("SELECT qa_passed FROM approval_requests")) is False
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == "20261227_0002"
        db.rollback()
    # Run the real API + queue against the migrated PostgreSQL schema.
    subprocess.run([sys.executable, "-m", "scripts.smoke_queue"], env=env, check=True)


if __name__ == "__main__":
    verify()
