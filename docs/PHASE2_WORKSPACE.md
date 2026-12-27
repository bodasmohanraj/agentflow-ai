# Phase 2: Agency workspace

Base: Phase 1 backend hardening plus the Next.js 16 recovery branch.

## What changed

- Responsive navigation, light/dark appearance, account registration, login and overview.
- Client profiles: list, create, inspect and edit. Deletion is intentionally not exposed until an archival policy and referential integrity protections are implemented for all related records.
- Projects: tenant-scoped listing, create, edit (planned, active, paused, completed) and explicit confirmed deletion.
- Strategies: tenant-scoped manual strategy creation, editing and deletion. Existing structured KPI and social media fields are preserved when editing the displayed fields. Automated strategy generation is not part of this phase; existing workflows generate draft output.
- AI workflows: launch against an owned client, display server-configured mock/live mode, inspect stored output and paginated execution history. A run is synchronous; no queue, cancellation or automatic retry is added.
- Approvals: inspect draft content, filter by status, reject or approve QA-passed live content. Approval does not publish anything. Mock and failed-QA drafts cannot be approved.
- Analytics: tenant-scoped real counts, period-over-period growth and all-time project/workflow distributions.
- Account settings: current user details and password change with a replacement token.

All new endpoints use Phase 1 ownership checks and return 404 for records outside an ordinary user's scope. Project/strategy client ownership cannot be reassigned using PATCH. Legacy ownerless history remains hidden from ordinary users. Admin follows the existing global access rule.

## Local verification

From repository root, with the existing Python environment:

```sh
python -m pip install -r backend/requirements-dev.txt
python -m pytest -q
python -m alembic -c alembic.ini current
```

No new database revision is needed; keep the Phase 1 database at `20261227_0002`. Use the normal local backend startup command. In a separate terminal:

```sh
cd frontend
npm ci
npm audit --omit=dev
npm run build
npx tsc --noEmit
npm run dev -- --hostname 127.0.0.1
```

Open http://127.0.0.1:3000. Use the existing demo account locally or a fresh development account. For a safe smoke test, configure `WORKFLOW_AI_MODE=mock` in the backend environment before starting it. Do not expose a development mock server publicly.

## Remaining work

Production provider validation, durable queue and worker, distributed rate limiting, deployment, client archival, and automated publishing are separate changes. A successful production build is not a deployment or security certification.
