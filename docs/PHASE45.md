# AgentFlow automation and release

## Mac

Start with a clean Phase 3 checkout at commit cf634b5 and apply the combined patch once. Keep the previous computer's SQLite database and credentials private. A fresh clone starts with a new local database. Never point a development server at a production database.

Use Python 3.12, Node.js 24 or newer and npm. From the repository root run 'bash scripts/mac.sh setup'. This installs dependencies, creates a local secret only when .env is absent, runs tests, backs up any existing local database before migration, applies Alembic and builds the UI. In separate terminal tabs at the project root run 'bash scripts/mac.sh api' and 'bash scripts/mac.sh web'. Open http://127.0.0.1:3000/register for a new local account. For an offline demonstration use 'bash scripts/mac.sh mock' in place of the live API.

Live mode requires a running local Ollama daemon with qwen2.5-coder:3b installed. To try a general-purpose writer, first install a local model using 'ollama pull qwen2.5:3b' and launch with 'OLLAMA_WRITING_MODEL=qwen2.5:3b bash scripts/mac.sh api'. This selection applies only to content. Compare drafts on the same brief before choosing a default. Model changes can add memory pressure and delay on an 8 GB Mac. No fallback is enabled by the launcher.

## Campaign lifecycle

Use AI workflows, select a client and topic, add only confirmed lines, and choose the maximum number of rewrites. The UI defaults to one local rewrite and zero when an external service is involved. The server default cap is two, configurable from zero to three with WORKFLOW_MAX_REVISIONS. The single-process queue limit defaults to three outstanding jobs per requester. POST /api/v1/agency/workflow/jobs accepts a request_id of 16–64 ASCII letters, digits, underscores or hyphens and returns an execution_id. Repeat the same ID and body after a lost response. Reusing it for different work returns 409.

The embedded worker takes a durable snapshot of the brief and checks ownership and routing before generation. It writes a separate caption, professional post and blog before QA. Each additional round uses feedback, costs up to four further model calls and receives fresh QA. Cross-channel repetition, repeated rejected drafts, unconfirmed keyword claims and word counts are checked locally. English keyword checks have false positives and omissions. The writer and QA model cannot verify client assertions. Revisions stop on success, repeated rejected copy, exhaustion or a provider error. No automatic publication is implemented.

Use GET /api/v1/agency/workflow/runs/{id} to inspect progress or POST /api/v1/agency/workflow/runs/{id}/cancel to stop future steps. In-flight calls may still complete and incur charges. No cancelled or failed run creates an approval. Completed drafts have one pending review. Only a successful live review enables human approval. History retains content, review evidence and provider attempts. Treat that data as confidential. The development-only synchronous endpoint remains for compatibility.

Use one API process and one instance. A wakeup follows enqueue. On startup the consumer checks outstanding jobs. It periodically marks abandoned jobs failed after the provider timeout safety window. Interrupted work is never silently billed a second time. When generation is disabled no jobs are accepted or processed. An inactive or sleeping host may delay execution. Distributed scheduling and multi-instance rate limits are outside this release.

## Production

Deploy the frontend folder to Vercel as Next.js, with NEXT_PUBLIC_API_URL set to the exact HTTPS API origin and NEXT_PUBLIC_REGISTRATION=closed. The Vercel project for this release was uploaded directly from frontend. No automatic Git deployment is configured.

Use a separate Neon release branch. Confirm counts and schema before and after changes. A fresh database or standard Phase 3 schema uses 'python -m alembic upgrade head' with an owner role on a direct database connection. For the older stand-alone PostgreSQL revision 20261123_0002 only, first verify the columns against the pre-hardening schema and run scripts/neon_legacy_upgrade.sql transactionally on a clone. Then apply the standard Alembic queue migration. The application uses a distinct read/write role and a pooled TLS connection. Never share credentials with the frontend. The original Neon branch remains a snapshot of pre-release data. Changes on the release branch are independent.

For a new Render service after committing the release, use the repository root and render.yaml on that commit. The tested runtime dependencies are in backend/requirements-production.txt. Supply DATABASE_URL, a strong SECRET_KEY, and exact HTTPS CORS_ORIGINS. Keep WORKFLOW_AI_MODE=live, WORKFLOW_AI_ENABLED=false, REGISTRATION_ENABLED=false, LLM_FALLBACK_PROVIDER=none and ACCESS_TOKEN_EXPIRE_MINUTES=60. Check /health for the process and /ready for the database revision and worker. Monitor build logs, HTTP error rates and stalled runs. The readiness check does not contact a model.

For the initial direct deployment, Render builds the pinned cf634b5 source plus the backend-only patch held in AGENTFLOW_RELEASE_GZIP. Its build command checks the base commit and patch SHA-256 before applying the patch. Auto-deploy is off. After pushing the combined branch, switch the service branch and build command together to the committed source and 'python -m pip install -r backend/requirements-production.txt && python -m pip check'. Remove AGENTFLOW_RELEASE_GZIP when the direct Git release is verified. Keep the API secrets and runtime settings. The Blueprint is a template for fresh services, not linked to the running service.

To opt in to hosted AI later, configure a supported provider, model and credential only in Render. For example, set LLM_PROVIDER=groq, GROQ_API_KEY and GROQ_MODEL. Keep fallback disabled. Set WORKFLOW_AI_ENABLED=true only after approving the provider's data handling and costs. Redeploy and test with a synthetic brief. Never expose your Mac's Ollama socket. To pause, disable generation and redeploy. Review queued work before re-enabling.

For rollback, stop intake, preserve a fresh database snapshot, then restore a known compatible application release and its matching schema. Keep new writes on the release branch until reconciled. Do not run destructive downgrades or switch to a stale branch without accounting for new data.
