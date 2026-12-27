# Phase 3 — Live AI workflow integration

This builds on Phase 2 (commit `421ba6a`). It does not deploy the application, change existing database records, or require a new migration.

## What works

- Explicit development mock mode is preserved. It makes no provider request, reports zero provider usage, and cannot receive publication approval.
- Live mode runs the four stages in order: research context, strategy, content, and model QA. Each stage has a strict JSON contract, elapsed time, completion status, and (for live calls) provider/model and reported usage. A malformed, truncated or failed response stops the workflow and creates no approval.
- Research uses supplied context and clearly labels hypotheses. No external market research, browsing or independent fact-checking tool is attached. QA is a model review against the original business context and draft, not a factual certification. Human approval remains separate and never publishes content.
- Tenant-scoped histories include actual provider attempts, safe error codes, known partial tokens, and complete totals only when available.
- Optional explicit fallback on connection failure, 429 or 503. No fallback for authentication failures, invalid outputs, missing model, or ambiguous read timeouts. Fallback persists for remaining stages; it can incur additional charges and transfer data externally. Opt-in only.
- Operator-configured provider selection; API users cannot select an arbitrary provider, model, endpoint or token budget. No credentials or provider URLs are returned by the configuration endpoint.
- One live workflow at a time per API process, plus per-user and global per-minute launch limits. This is not a distributed queue or a monetary spending cap.

## Supported provider configurations

Keep the current `.env` unchanged while installing the upgrade. The existing FreeLLMAPI variables are still supported, and the default selection is `freellmapi`. If the existing environment uses `WORKFLOW_AI_MODE=mock`, it remains simulated.

| Provider | Selection | Required configuration |
|---|---|---|
| Local Ollama | `LLM_PROVIDER=ollama` | `OLLAMA_MODEL` (installed local model), loopback `OLLAMA_BASE_URL` |
| FreeLLMAPI / existing gateway | `LLM_PROVIDER=freellmapi` | `FREELLMAPI_BASE_URL`, `FREELLMAPI_API_KEY`, `FREELLMAPI_MODEL` |
| Groq | `LLM_PROVIDER=groq` | `GROQ_API_KEY`, `GROQ_MODEL` (choose a currently supported chat model) |
| Generic OpenAI-compatible | `LLM_PROVIDER=openai_compatible` | `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` for external HTTPS endpoints; choose `LLM_COMPAT_TOKEN_FIELD` if the provider uses `max_completion_tokens` |

Ollama's OpenAI-compatible endpoint: https://docs.ollama.com/api/openai-chat-completions

Groq chat completions and current parameters: https://console.groq.com/docs/api-reference

The Ollama adapter requires a loopback endpoint and rejects obvious cloud model tags. A loopback URL by itself does not prove the daemon actually runs a model locally; confirm your installed model and server configuration. No API key is sent to Ollama. The local provider estimate is zero API fees, not an estimate of device/electricity expenses.

## Recommended setup for an existing 8 GB Mac

Check that Ollama is installed, running and the model you select is actually installed locally.

```sh
ollama list
```

If needed, pull the previously used model:

```sh
ollama pull qwen2.5-coder:3b
```

This is a small-model starting point, not a guarantee of campaign quality or reliable JSON. A structured response check and a full campaign are separate checks. If Ollama is not running, launch the Ollama app or start `ollama serve` in its own terminal.

From the repository root, activate the existing Python environment:

```sh
source .venv/bin/activate
```

Configuration-only check (no provider call):

```sh
LLM_PROVIDER=ollama LLM_FALLBACK_PROVIDER=none \
OLLAMA_MODEL=qwen2.5-coder:3b \
python -m backend.app.agents.check_provider
```

Explicit tiny synthetic request (no client data, primary only):

```sh
LLM_PROVIDER=ollama LLM_FALLBACK_PROVIDER=none \
OLLAMA_MODEL=qwen2.5-coder:3b \
python -m backend.app.agents.check_provider --send
```

A pass confirms a single structured completion, not all four agents. Stop the existing API process before launching live mode. These one-command overrides do not modify your existing `.env`:

```sh
WORKFLOW_AI_MODE=live LLM_PROVIDER=ollama LLM_FALLBACK_PROVIDER=none \
OLLAMA_MODEL=qwen2.5-coder:3b \
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Start or restart the frontend from its directory; open AI workflows. Check that the primary is Ollama with no fallback. Choose a demo client and topic, run a campaign, and inspect the structured results and usage.

If the smaller model returns incomplete or invalid JSON, inspect the failed stage and choose a more capable installed model or use a shorter client profile. The API does not silently switch to mock. To return to mock mode, restart the backend with `WORKFLOW_AI_MODE=mock`.

## Costs and safety

Cloud accounts may have fees/quotas. Don't enable fallbacks unless you accept the additional provider's data handling and pricing. The app never fetches current pricing; rates are optional server-side USD per million input/output tokens, configured for the exact model. If split usage, correct model ID, or rates are missing, cost remains unknown. Failed or partly reported attempts result in unknown aggregate totals rather than pretending they were free. Local hardware costs are excluded.

Providers receive the necessary business profile and campaign context. Do not put personal information, keys or secrets in client profiles or topics. The server does not persist provider raw error bodies or raw provider response wrappers. API keys belong in local server environment only.

## Verification, limitations, and next steps

```sh
python -m pytest -q
cd frontend
npm run build
npx tsc --noEmit
npm audit --omit=dev
```

The regression tests exercise live code through simulated provider HTTP responses, not paid services or an actual model. A real Ollama run on the target Mac (or a configured cloud provider) must still be validated. Synchronous calls may take several minutes on small hardware. There is no durable job queue, cancellation, distributed quota, external verification, or automatic publishing yet. These are later-phase tasks.

## Optional follow-up — draft review

The run status shows whether generation finished. The review outcome shows whether a human can approve the draft. An unsuccessful model verdict still blocks approval. For new live runs, local checks also block publication approval if the LinkedIn post is outside 80–150 words, the blog is outside 150–250 words, or the copy contains selected English offer, health or sustainability terms without a matching confirmed line. Counts include words in hashtags, ignore emoji, and treat hyphenated words as one.

Use **Client-confirmed lines** only for exact copy the client has confirmed, one complete line per entry. Matching ignores case and spacing. Leave it empty if there is no confirmed offer. These lines go to the configured provider with the campaign and are retained with its execution record. They do not update the client profile. The campaign topic and generated strategy cannot confirm an offer. This field records the operator's input only. It cannot independently verify a client's consent.

Inspect **Needs revision** for the specific findings. The model's original QA response remains under **Stored JSON → qa_data → model_review**. Existing records keep the original verdict. Re-run a campaign for a new review. Keyword checks can miss paraphrases or flag unrelated wording, especially outside English. Human review is still necessary and no approval automatically publishes.
