"""A durable campaign queue. One embedded consumer per API, no broker required."""
from datetime import timedelta
from hashlib import sha256
import json
import logging
from threading import Event, Lock, Thread
from time import perf_counter

from sqlalchemy import select, update

from backend.app.agents.llm_provider import LLMProviderError, configured_chain, writing_config
from backend.app.agents.workflow import SupervisorAgent
from backend.app.core.config import settings
from backend.app.core.time import utc_now_db
from backend.app.db.session import SessionLocal
from backend.app.models.models import AgentExecutionLog as Run, ApprovalRequest, Client, User, WorkflowJob

logger = logging.getLogger(__name__)
execution_lock = Lock()
submission_lock = Lock()
wake = Event()


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def route_digest():
    # A restart must never redirect pending local work to a different provider.
    if settings.WORKFLOW_AI_MODE == "mock":
        return digest("mock")
    return digest([(c.name, c.endpoint, c.model, writing_config(c).model, c.max_tokens)
                   for c in configured_chain()])


def profile_for(client, payload):
    fields = ("business_name", "industry", "website", "business_description", "target_audience",
              "competitors", "brand_voice", "marketing_goals")
    profile = {key: getattr(client, key) for key in fields}
    if payload.confirmed_campaign_lines:
        profile["confirmed_campaign_lines"] = payload.confirmed_campaign_lines
    return profile


def approval_for(run_id, client_id, business, result, mode):
    passed = mode == "live" and result.get("qa_data", {}).get("approved") is True
    return ApprovalRequest(
        action_type="Publish Deliverables" if passed else "Review Draft",
        title=f"Campaign Content Review for {business} · Run #{run_id}",
        payload=result["content_data"], qa_passed=passed, status="pending", client_id=client_id,
    )


class Stopped(Exception):
    """The run was cancelled or superseded while the worker was waiting."""


def change(db, run_id, expected, **values):
    return db.execute(update(Run).where(Run.id == run_id, Run.status.in_(expected))
                      .values(**values).execution_options(synchronize_session=False)).rowcount == 1


def touch(db, run_id, *, clear=False):
    fields = {"touched_at": utc_now_db()}
    if clear:
        fields["inputs"] = None
    db.execute(update(WorkflowJob).where(WorkflowJob.run_id == run_id).values(**fields))


def cancel(db, run_id):
    if not db.get(WorkflowJob, run_id):
        return False
    # Always lock the log before updating the job, including in the worker.
    if not change(db, run_id, ["queued", "running"], status="cancelled"):
        db.rollback()
        return False
    run = db.get(Run, run_id, populate_existing=True)
    run.output = {**(run.output or {}), "status": "cancelled", "current_stage": None}
    touch(db, run_id, clear=True)
    db.commit()
    return True


def recover(db):
    # A provider could already have billed an interrupted request. Fail closed.
    cutoff = utc_now_db() - timedelta(seconds=max(120, 4 * settings.LLM_TIMEOUT_SECONDS + 60))
    stale = select(WorkflowJob.run_id).where(WorkflowJob.touched_at < cutoff)
    ids = db.scalars(select(Run.id).where(Run.status == "running", Run.id.in_(stale))).all()
    for run_id in ids:
        stmt = update(Run).where(Run.id == run_id, Run.status == "running", Run.id.in_(stale))
        if db.execute(stmt.values(status="failed").execution_options(synchronize_session=False)).rowcount:
            run = db.get(Run, run_id, populate_existing=True)
            run.output = {**(run.output or {}), "status": "failed", "error_code": "interrupted",
                          "current_stage": None}
            touch(db, run_id, clear=True)
    db.commit()


def claim(factory):
    with factory() as db:
        recover(db)
        run_id = db.scalar(select(Run.id).join(WorkflowJob, WorkflowJob.run_id == Run.id)
                           .where(Run.status == "queued").order_by(Run.id).limit(1))
        if run_id is None or not change(db, run_id, ["queued"], status="running"):
            return None
        job = db.get(WorkflowJob, run_id)
        run = db.get(Run, run_id)
        user, client = db.get(User, job.requester_id), db.get(Client, run.client_id)
        allowed = bool(user and user.is_active and client and
                       (user.role == "admin" or client.user_id == user.id))
        data = (run_id, run.client_id, job.inputs, job.routing_hash, allowed)
        touch(db, run_id)
        db.commit()
        return data


def process_one(factory=SessionLocal):
    if not settings.WORKFLOW_AI_ENABLED:
        return False
    with execution_lock:
        work = claim(factory)
        if not work:
            return False
        run_id, client_id, inputs, route, allowed = work
        started = perf_counter()
        supervisor = None

        def progress(stage, attempt, trace):
            output = {**trace, "status": "running", "current_stage": stage,
                      "round": attempt, "max_revisions": inputs["max_revisions"]}
            with factory() as db:
                if not change(db, run_id, ["running"], output=output):
                    raise Stopped()
                touch(db, run_id)
                db.commit()

        try:
            if not allowed:
                raise LLMProviderError("Client unavailable", code="access_changed")
            if route != route_digest():
                raise LLMProviderError("Provider settings changed", code="configuration_changed")
            supervisor = SupervisorAgent()
            result = supervisor.execute_workflow(
                inputs["profile"], inputs["service"], inputs["topic"], channel_drafts=True,
                max_revisions=inputs["max_revisions"], progress=progress,
            )
            status = "completed"
        except Stopped:
            return True
        except Exception as exc:
            status = "failed"
            code = exc.code if isinstance(exc, LLMProviderError) else "workflow_error"
            logger.warning("Campaign %d failed (%s)", run_id, code)
            result = {"status": status, "error_code": code, **(supervisor.trace() if supervisor else {})}
            if supervisor and supervisor.provider:
                result.update(token_usage=supervisor.provider.reported_token_usage,
                              estimated_cost=supervisor.provider.estimated_cost)

        with factory() as db:
            if not change(db, run_id, ["running"], status=status, output=result,
                          execution_time_ms=(perf_counter() - started) * 1000,
                          token_usage=result.get("token_usage"), estimated_cost=result.get("estimated_cost")):
                return True  # Cancellation won. Never create an approval.
            touch(db, run_id, clear=True)
            if status == "completed":
                db.add(approval_for(run_id, client_id, inputs["profile"]["business_name"],
                                    result, supervisor.ai_mode))
            db.commit()
        return True


class CampaignWorker:
    def __init__(self):
        self.stop = Event()
        self.thread = Thread(target=self.loop, daemon=True, name="campaign-worker")

    def loop(self):
        # One startup sweep and enqueue wakeups avoid polling a sleeping managed database.
        while not self.stop.is_set():
            try:
                if process_one():
                    continue
            except Exception as exc:
                logger.error("Campaign worker unavailable (%s)", type(exc).__name__)
                self.stop.wait(5)
                continue
            wake.wait(30 if settings.ENVIRONMENT.lower() != "production" else 900)
            wake.clear()

    def close(self):
        self.stop.set()
        wake.set()
        self.thread.join(timeout=5)
