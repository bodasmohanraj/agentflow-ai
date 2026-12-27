# Phase 1: backend hardening

This phase builds on the Next.js 16 recovery branch. It deliberately does not change the frontend routes, create a remote account, deploy services or enable a live AI provider.

## Safe local migration

Stop the backend process before applying the migration, and back up the configured database. For the recovery setup (SQLite at `backend/agentflow.db`), from the repository root with the virtual environment active:

```sh
mkdir -p backend/backups
sqlite3 backend/agentflow.db ".backup 'backend/backups/agentflow-before-phase1.db'"
python -m pip install -r backend/requirements-dev.txt
python -m alembic -c alembic.ini upgrade head
python -m pytest -q
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Choose a unique backup filename if the example backup already exists. Keep backups and `.env` private; do not commit them. Existing SQLite records are not replaced. The migration also handles an empty database created using the metadata-based baseline. Managed PostgreSQL was not exercised by the local test suite; back it up and verify migrations in staging first. The security revision refuses downgrade because dropping the ownership and token-version fields is unsafe; use a verified backup if rollback is necessary.

## Authentication
- New passwords use Argon2id (19 MiB memory, two iterations, one lane), following [OWASP password-storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html). Legacy salted SHA-256 and supported raw bcrypt hashes are upgraded on successful login, with conditional database writes to avoid overwriting concurrent password changes.
- New passwords are 12–256 characters; email syntax is checked without requiring a DNS lookup. Development allows `.test` addresses; production does not.
- The existing demo user remains valid. Sign in again after upgrading: JWTs without an account token-version claim are intentionally rejected.
- `GET /api/v1/auth/me` returns the authenticated account, excluding secrets.
- `POST /api/v1/auth/change-password` takes `current_password` and `new_password` and returns a new access token. Old tokens are invalidated.
- The default per-process auth limiter allows ten requests per endpoint and client IP per sixty seconds. Adjust `AUTH_RATE_LIMIT_MAX_ATTEMPTS` and `AUTH_RATE_LIMIT_WINDOW_SECONDS` if necessary. It does not replace a shared production rate limiter; behind a proxy, configure trusted forwarding correctly.
- Use a generated production signing secret and a short appropriate access token lifetime. The old example's 604800-minute value is intentionally rejected; maximum is 10080 minutes. This phase does not implement distributed rate limiting, refresh-token rotation, email verification or account recovery.

## Ownership and metrics
- Ordinary users see only their own clients' projects, strategies, approvals and new execution logs. Administrators retain system-wide access. Do not infer ownership from the old workflow output: legacy logs with null client IDs remain unassigned and are excluded from ordinary users' analytics.
- Execution rows record real elapsed milliseconds. Mock execution consumes zero provider tokens and has zero estimated cost. Live usage is recorded only if every provider call reports valid token totals; cost is null without a trusted pricing model. Legacy metric fields are retained as historical values, not verified telemetry.
- Completed tasks count supervisor workflow executions, not individual agent steps. The current workflow endpoint is synchronous; a process failure can leave a running record, pending a future durable job queue.
- KPI growth compares adjacent equal-duration windows. Percentage growth is null when the previous count is zero and current count is positive. `period_days` clarifies the historically named `client_growth_last_30d` field.

## Approval gate
Mock QA is explicitly `not_run`. A mock or failed-QA draft is still available for human review/rejection but cannot be approved for publication. Existing approval records without QA evidence default to false. Successful live QA is necessary but not sufficient for publishing: a human approval is still required, and no publishing integration exists yet. A resolved approval cannot be changed via the same endpoint.

## Tests
`python -m pytest -q` uses isolated, temporary SQLite databases. It covers fresh and legacy migrations, registration and authentication, password upgrades, token invalidation, request limiting, two-tenant isolation, real workflow recording, QA transitions, KPI windows and provider-supplied token accounting with a simulated HTTP provider. It never uses a real AI key or the developer's database.
