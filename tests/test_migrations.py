import os
from pathlib import Path
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def migrate(path):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{path}"}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
        cwd=ROOT, env=env, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_fresh_database(tmp_path):
    path = tmp_path / "fresh.db"
    migrate(path)
    with sqlite3.connect(path) as db:
        names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"users", "clients", "projects", "strategies", "agent_execution_logs",
                "approval_requests", "alembic_version", "workflow_jobs"} <= names
        assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "20261228_0003"
    migrate(path)


def test_old_database_rows_are_preserved(tmp_path):
    path = tmp_path / "existing.db"
    with sqlite3.connect(path) as db:
        db.executescript("""
          CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
          INSERT INTO alembic_version VALUES ('20261122_0001');
          CREATE TABLE users (
            id INTEGER PRIMARY KEY, email VARCHAR NOT NULL UNIQUE, hashed_password VARCHAR NOT NULL,
            full_name VARCHAR, role VARCHAR, is_active BOOLEAN, created_at DATETIME
          );
          INSERT INTO users (id,email,hashed_password,role,is_active) VALUES (1,'demo@agentflow.test','legacy','client',1);
          CREATE TABLE clients (id INTEGER PRIMARY KEY, business_name VARCHAR NOT NULL, user_id INTEGER);
          INSERT INTO clients VALUES (1,'Existing client',1);
          CREATE TABLE agent_execution_logs (
            id INTEGER PRIMARY KEY, agent_name VARCHAR NOT NULL, task TEXT NOT NULL, status VARCHAR NOT NULL,
            output JSON, execution_time_ms FLOAT, token_usage INTEGER, estimated_cost FLOAT, created_at DATETIME
          );
          INSERT INTO agent_execution_logs (id,agent_name,task,status,token_usage,estimated_cost) VALUES (1,'Supervisor','Old run','completed',1250,0.025);
          CREATE TABLE approval_requests (
            id INTEGER PRIMARY KEY, action_type VARCHAR NOT NULL, title VARCHAR NOT NULL,
            payload JSON NOT NULL, status VARCHAR, client_id INTEGER, created_at DATETIME
          );
          INSERT INTO approval_requests (id,action_type,title,payload,status,client_id) VALUES (1,'Publish','Legacy approval','{}','pending',1);
        """)
    migrate(path)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT email,hashed_password,token_version FROM users").fetchone() == ("demo@agentflow.test","legacy",0)
        assert db.execute("SELECT business_name FROM clients").fetchone() == ("Existing client",)
        assert db.execute("SELECT client_id,run_mode,token_usage FROM agent_execution_logs").fetchone() == (None,None,1250)
        assert db.execute("SELECT status,qa_passed FROM approval_requests").fetchone() == ("pending",0)
        assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "20261228_0003"
    migrate(path)
