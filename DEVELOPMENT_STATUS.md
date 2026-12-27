# AgentFlow AI development status

## Verified recovery baseline
- FastAPI, Next.js 16.5.3, React 19, local SQLite and a development-only mock agent workflow.
- Client management basics, authenticated dashboard and pending approval records.
- The recovery branch contains the dependency upgrade; no production deployment has been verified.

## Phase 1 — Backend hardening
- Argon2id password hashes; legacy salted SHA-256 and compatible raw bcrypt hashes are upgraded after a successful login.
- Registration validates email syntax and password length; roles remain server-controlled. Authentication endpoints have a bounded, process-local request limiter.
- Versioned JWTs, profile endpoint, password-change endpoint and invalidation of old access tokens after a password change.
- Additive Alembic migration for execution ownership, run mode, approval QA evidence and user token versions. Existing rows remain intact.
- Tenant-scoped dashboard, approval and analytics queries. New workflow execution logs contain the owning client.
- Actual elapsed milliseconds and reported provider token usage; unknown costs/usage are null, mock usage is zero.
- Mock or failed-QA drafts can be reviewed and rejected but cannot receive publication approval.
- SQLite migration/authentication/tenant/workflow regression tests and a GitHub Actions test workflow.

## Remaining work
- Test against managed PostgreSQL and a real AI provider; validate backups and migrations on a staging deployment.
- Production authentication still needs a distributed rate limiter, account recovery, email verification, and operational security review.
- Durable asynchronous job execution and recovery of abandoned running jobs.
- Complete CRUD and professional SaaS screens, real LangGraph graph, remaining agents, integrations and publishing.
- Frontend lint migration, modern Docker configuration and deployment verification.

See [Phase 1 guide](docs/PHASE1_SECURITY.md) for migration and test commands.

## Phase 2 — Agency workspace

- Responsive app shell with overview, clients, projects, workflows, strategies, approvals, analytics and account settings; light/dark themes.
- Scoped client creation/editing, project and strategy CRUD, paginated execution history, live/mock indicator, approval review and real analytics.
- No new migration; Phase 1 ownership and live-QA restrictions preserved.
- Client deletion and automated publishing are intentionally deferred.
- See [Phase 2 workspace](docs/PHASE2_WORKSPACE.md) for verification and remaining work.
