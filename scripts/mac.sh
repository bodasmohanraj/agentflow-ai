#!/bin/bash
# Local-only AgentFlow launch for a new checkout. No cloud connection required.
set -eu
cd "$(dirname "$0")/.."
export ENVIRONMENT=development DATABASE_URL=sqlite:///./backend/agentflow.db
export WORKFLOW_AI_ENABLED=true WORKFLOW_WORKER_ENABLED=true REGISTRATION_ENABLED=true
export LLM_PROVIDER=ollama LLM_FALLBACK_PROVIDER=none OLLAMA_BASE_URL=http://127.0.0.1:11434/v1
export OLLAMA_HOST=127.0.0.1:11434
export OLLAMA_MODEL="$(printenv OLLAMA_MODEL || echo qwen2.5-coder:3b)"
export OLLAMA_WRITING_MODEL="$(printenv OLLAMA_WRITING_MODEL || true)"
export NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 NEXT_PUBLIC_REGISTRATION=open
export CORS_ORIGINS=http://127.0.0.1:3000,http://localhost:3000
check_port() {
  if lsof -nP -iTCP:"$1" -sTCP:LISTEN 2>/dev/null; then
    echo "Port $1 is busy. Use Ctrl+C in the old server terminal before restarting." >&2
    exit 1
  fi
}
case "$*" in
  setup)
    command -v python3.12 >/dev/null || { echo "Install Python with brew install python@3.12"; exit 1; }
    command -v node >/dev/null && command -v npm >/dev/null || { echo "Install Node.js and npm first."; exit 1; }
    if [ ! -d .venv ]; then python3.12 -m venv .venv; fi
    .venv/bin/python -m pip install -r backend/requirements-dev.txt
    .venv/bin/python -m pip check
    .venv/bin/python - <<'PY'
from pathlib import Path
import os, secrets, sqlite3
from datetime import datetime
if not os.path.lexists(".env"):
    with os.fdopen(os.open(".env", os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "w") as f:
        f.write("SECRET_KEY=" + secrets.token_urlsafe(48) + "\n")
        f.write("DATABASE_URL=sqlite:///./backend/agentflow.db\nWORKFLOW_AI_MODE=mock\n")
db = Path("backend/agentflow.db")
if db.is_symlink():
    raise SystemExit("Refusing to migrate a linked database")
if db.is_file():
    directory = Path("backend/backups")
    directory.mkdir(exist_ok=True)
    backup = directory / ("before-phase45-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".db")
    with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as source, sqlite3.connect(backup) as target:
        source.backup(target)
        if target.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise SystemExit("Backup failed integrity check")
    print("Verified backup", backup)
PY
    .venv/bin/python -m pytest -q
    .venv/bin/python -m alembic upgrade head
    (cd frontend && npm ci && npm run build && npx --no-install tsc --noEmit)
    echo 'Setup complete. Run bash scripts/mac.sh api and bash scripts/mac.sh web in separate tabs.'
    ;;
  api|mock)
    check_port 8000
    if [ "$1" = api ]; then
      export WORKFLOW_AI_MODE=live
      command -v ollama >/dev/null || { echo 'Install Ollama first or use bash scripts/mac.sh mock.'; exit 1; }
      ollama list >/dev/null || { echo 'Start Ollama in its own tab with ollama serve.'; exit 1; }
      ollama show "$OLLAMA_MODEL" >/dev/null || { echo "Install your model with ollama pull $OLLAMA_MODEL"; exit 1; }
      if [ -n "$OLLAMA_WRITING_MODEL" ]; then ollama show "$OLLAMA_WRITING_MODEL" >/dev/null; fi
    else
      export WORKFLOW_AI_MODE=mock
    fi
    exec .venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
    ;;
  web)
    check_port 3000
    cd frontend
    exec npm run dev -- --hostname 127.0.0.1 --port 3000
    ;;
  *) echo "Usage: bash scripts/mac.sh setup|api|mock|web"; exit 2;;
esac
