"""Agency endpoints with consistent client ownership for records and analytics."""
import logging
from datetime import timedelta
from contextlib import contextmanager
from threading import Lock
from time import perf_counter
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from backend.app.agents.llm_provider import LLMProviderError, workflow_provider_status
from backend.app.agents.workflow import SupervisorAgent, WorkflowConfigurationError
from backend.app.core.dependencies import get_current_user
from backend.app.core.config import settings
from backend.app.core.rate_limit import SlidingWindowLimiter
from backend.app.core.time import utc_now_db
from backend.app.db.session import get_db
from backend.app.models.models import AgentExecutionLog, ApprovalRequest, Client, Project, Strategy, User
from backend.app.schemas.schemas import (
    AnalyticsSummary, ClientCreate, ClientResponse, ClientUpdate, KPIDashboard, StrategySummary, WorkflowTrigger,
    ProjectCreate, ProjectUpdate, ProjectResponse, StrategyCreate, StrategyUpdate, StrategyResponse,
    ExecutionSummary, ExecutionDetail, ApprovalResponse,
)

router = APIRouter(prefix="/agency", tags=["agency"])
logger = logging.getLogger(__name__)
workflow_limiter = SlidingWindowLimiter()
# One live workflow at a time per API process avoids concurrent calls competing
# for local model memory. A durable/distributed queue is Phase 4.
_live_workflow_lock = Lock()


@contextmanager
def live_workflow_slot(user_id: int):
    if settings.WORKFLOW_AI_MODE != "live":
        yield
        return
    if not _live_workflow_lock.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Another live workflow is running. Try again shortly.",
                            headers={"Retry-After": "10"})
    try:
        for key, limit in (
            (("live_workflow_user", str(user_id)), settings.WORKFLOW_LIVE_USER_LIMIT_PER_MINUTE),
            (("live_workflow_global", "all"), settings.WORKFLOW_LIVE_GLOBAL_LIMIT_PER_MINUTE),
        ):
            retry = workflow_limiter.check(key, limit, 60)
            if retry is not None:
                raise HTTPException(status_code=429, detail="Live workflow limit reached. Try again later.",
                                    headers={"Retry-After": str(retry)})
        yield
    finally:
        _live_workflow_lock.release()



def is_admin(user: User) -> bool:
    return user.role == "admin"


def get_owned_client_query(db: Session, user: User):
    query = db.query(Client)
    return query if is_admin(user) else query.filter(Client.user_id == user.id)


def scoped_records(db: Session, model, user: User):
    query = db.query(model)
    if is_admin(user):
        return query
    # Null ownership on legacy logs/approvals is deliberately excluded.
    owned_ids = get_owned_client_query(db, user).with_entities(Client.id)
    return query.filter(model.client_id.in_(owned_ids))


@router.post("/clients", response_model=ClientResponse)
def create_client(
    client_in: ClientCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    client = Client(**client_in.model_dump(), user_id=current_user.id)
    db.add(client)
    db.commit()
    db.refresh(client)
    return client


@router.get("/clients", response_model=List[ClientResponse])
def get_clients(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return get_owned_client_query(db, current_user).order_by(Client.id.desc()).all()


@router.get("/dashboard/stats")
def get_dashboard_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    projects = scoped_records(db, Project, current_user)
    logs = scoped_records(db, AgentExecutionLog, current_user)
    approvals = scoped_records(db, ApprovalRequest, current_user)
    return {
        "total_clients": get_owned_client_query(db, current_user).count(),
        "active_projects": projects.filter(Project.status == "active").count(),
        "completed_projects": projects.filter(Project.status == "completed").count(),
        "pending_approvals": approvals.filter(ApprovalRequest.status == "pending").count(),
        "running_agents": logs.filter(AgentExecutionLog.status == "running").count(),
        "completed_tasks": logs.filter(AgentExecutionLog.status == "completed").count(),
    }


@router.post("/workflow/run")
def run_workflow(
    payload: WorkflowTrigger,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    client = get_owned_client_query(db, current_user).filter(Client.id == payload.client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    with live_workflow_slot(current_user.id):
        return execute_owned_workflow(payload, client, db)


def execute_owned_workflow(payload: WorkflowTrigger, client: Client, db: Session):
    client_id, business_name = client.id, client.business_name
    client_info = {
        "business_name": business_name,
        "industry": client.industry,
        "website": client.website,
        "business_description": client.business_description,
        "target_audience": client.target_audience,
        "competitors": client.competitors,
        "brand_voice": client.brand_voice,
        "marketing_goals": client.marketing_goals,
    }

    if payload.confirmed_campaign_lines:
        # Campaign-specific copy, never written back to the client's profile.
        client_info["confirmed_campaign_lines"] = payload.confirmed_campaign_lines

    # Commit a durable running record before the (synchronous) provider calls.
    log = AgentExecutionLog(
        client_id=client_id,
        agent_name="SupervisorAgent",
        task=f"Service: {payload.service_requested}",
        status="running",
    )
    db.add(log)
    db.flush()
    log_id = log.id
    db.commit()

    start = perf_counter()
    supervisor = None
    try:
        supervisor = SupervisorAgent()
        res = supervisor.execute_workflow(client_info, payload.service_requested, payload.target_topic or "")
    except Exception as exc:
        elapsed_ms = (perf_counter() - start) * 1000
        failed_log = db.get(AgentExecutionLog, log_id)
        failed_log.status = "failed"
        failed_log.execution_time_ms = elapsed_ms
        failed_log.run_mode = supervisor.ai_mode if supervisor else settings.WORKFLOW_AI_MODE
        failure_code = exc.code if isinstance(exc, LLMProviderError) else (
            "configuration" if isinstance(exc, WorkflowConfigurationError) else "workflow_error")
        failed_log.output = {"status": "failed", "error_code": failure_code}
        if supervisor and hasattr(supervisor, "trace"):
            failed_log.output = {**failed_log.output, **supervisor.trace()}
        if supervisor and supervisor.ai_mode == "mock":
            failed_log.token_usage, failed_log.estimated_cost = 0, 0.0
        elif supervisor and supervisor.provider:
            failed_log.token_usage = supervisor.provider.reported_token_usage
            failed_log.estimated_cost = getattr(supervisor.provider, "estimated_cost", None)
        db.commit()
        logger.error("Workflow failed: %s", type(exc).__name__)
        if isinstance(exc, (LLMProviderError, WorkflowConfigurationError)):
            messages = {
                "configuration": "AI provider configuration is incomplete",
                "authentication": "AI provider credentials were rejected",
                "permission": "AI provider refused access",
                "rate_limited": "AI provider rate limit reached",
                "unavailable": "AI provider is unavailable",
                "connection_failed": "Unable to connect to the AI provider",
                "timeout": "AI provider timed out; check history before retrying",
                "model_or_endpoint": "Configured AI model or endpoint was not found",
                "context_too_large": "Client/campaign context exceeds the configured size limit",
                "invalid_agent_output": "AI agent returned invalid structured output",
                "incomplete_response": "AI provider returned an incomplete response",
            }
            raise HTTPException(status_code=503, detail=f"{messages.get(failure_code, 'Workflow is temporarily unavailable')} (run #{log_id})") from exc
        raise HTTPException(status_code=500, detail="Workflow execution failed") from exc

    elapsed_ms = (perf_counter() - start) * 1000
    log = db.get(AgentExecutionLog, log_id)
    log.status = "completed"
    log.output = res
    log.execution_time_ms = elapsed_ms
    log.token_usage = res.get("token_usage")
    log.estimated_cost = res.get("estimated_cost")
    log.run_mode = supervisor.ai_mode

    # Both failed-QA and mock deliverables can be reviewed/rejected, but they
    # cannot receive publication approval. A human approval still never publishes.
    qa_passed = (
        supervisor.ai_mode == "live"
        and res.get("qa_data", {}).get("approved") is True
    )
    approval = ApprovalRequest(
        action_type="Publish Deliverables" if qa_passed else "Review Draft",
        title=f"Campaign Content Review for {business_name} · Run #{log_id}",
        payload=res["content_data"],
        qa_passed=qa_passed,
        status="pending",
        client_id=client_id,
    )
    db.add(approval)
    db.flush()
    approval_id = approval.id
    db.commit()
    return {
        "message": "Workflow executed successfully",
        "execution_id": log_id,
        "approval_id": approval_id,
        "result": res,
    }


@router.get("/approvals", response_model=List[ApprovalResponse])
def get_approvals(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return scoped_records(db, ApprovalRequest, current_user).order_by(ApprovalRequest.id.desc()).all()


@router.post("/approvals/{approval_id}/action")
def action_approval(
    approval_id: int,
    action: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = scoped_records(db, ApprovalRequest, current_user).filter(ApprovalRequest.id == approval_id)
    req = query.first()
    if not req:
        raise HTTPException(status_code=404, detail="Approval request not found")
    if action not in ("approve", "reject"):
        raise HTTPException(status_code=400, detail="Invalid action")
    if req.status != "pending":
        raise HTTPException(status_code=409, detail="Approval request has already been resolved")
    if action == "approve" and not req.qa_passed:
        raise HTTPException(status_code=409, detail="Publication approval requires a successful live QA review")

    new_status = "approved" if action == "approve" else "rejected"
    transition = query.filter(ApprovalRequest.status == "pending")
    if action == "approve":
        transition = transition.filter(ApprovalRequest.qa_passed.is_(True))
    if transition.update({"status": new_status}, synchronize_session=False) != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Approval request changed; refresh and try again")
    db.commit()
    return {"message": f"Request {new_status}", "approval_id": approval_id}


@router.get("/analytics/summary", response_model=AnalyticsSummary)
def get_analytics_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    projects = scoped_records(db, Project, current_user)
    logs = scoped_records(db, AgentExecutionLog, current_user)
    return {
        "total_clients": get_owned_client_query(db, current_user).count(),
        "total_projects": projects.count(),
        "active_projects": projects.filter(Project.status == "active").count(),
        "completed_projects": projects.filter(Project.status == "completed").count(),
        "total_strategies": scoped_records(db, Strategy, current_user).count(),
        "total_agent_executions": logs.count(),
        "successful_executions": logs.filter(AgentExecutionLog.status == "completed").count(),
        "failed_executions": logs.filter(AgentExecutionLog.status == "failed").count(),
        "pending_approvals": scoped_records(db, ApprovalRequest, current_user).filter(
            ApprovalRequest.status == "pending"
        ).count(),
    }


def growth_percent(current: int, previous: int) -> float | None:
    # There is no meaningful percentage increase from a zero baseline.
    if previous == 0:
        return 0.0 if current == 0 else None
    return 100.0 * (current - previous) / previous


@router.get("/analytics/kpis", response_model=KPIDashboard)
def get_analytics_kpis(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    days: int = Query(30, ge=1, le=365),
):
    clients = get_owned_client_query(db, current_user)
    projects = scoped_records(db, Project, current_user)
    logs = scoped_records(db, AgentExecutionLog, current_user)
    end = utc_now_db()
    start = end - timedelta(days=days)
    previous_start = start - timedelta(days=days)

    def period_growth(query, timestamp):
        current = query.filter(timestamp >= start, timestamp < end).count()
        previous = query.filter(timestamp >= previous_start, timestamp < start).count()
        return growth_percent(current, previous)

    project_dist = projects.with_entities(Project.status, func.count(Project.id)).group_by(Project.status).all()

    top_clients = (
        clients.join(Strategy, Strategy.client_id == Client.id)
        .with_entities(Client.business_name, func.count(Strategy.id).label("strategy_count"))
        .group_by(Client.id, Client.business_name)
        .order_by(desc("strategy_count"), Client.id)
        .limit(5).all()
    )

    return {
        # Preserve the historical API field name; period_days describes the actual window.
        "client_growth_last_30d": period_growth(clients, Client.created_at),
        "agent_execution_trend": period_growth(logs, AgentExecutionLog.created_at),
        "period_days": days,
        "project_status_distribution": {str(name): count for name, count in project_dist},
        "top_clients": [{"name": row.business_name, "strategies": row.strategy_count} for row in top_clients],
        "success_count": logs.filter(AgentExecutionLog.status == "completed").count(),
        "failure_count": logs.filter(AgentExecutionLog.status == "failed").count(),
    }


@router.get("/analytics/strategies", response_model=List[StrategySummary])
def get_analytics_strategies(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = (
        scoped_records(db, Strategy, current_user)
        .join(Client, Strategy.client_id == Client.id)
        .with_entities(Strategy.id, Strategy.title, Client.business_name, Strategy.created_at)
        .all()
    )
    return [
        {"id": row.id, "title": row.title, "client_name": row.business_name,
         "created_at": row.created_at.isoformat() if row.created_at else None}
        for row in rows
    ]


def require_client(db: Session, user: User, client_id: int):
    client = get_owned_client_query(db, user).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    return client


def require_record(db: Session, user: User, model, record_id: int):
    record = scoped_records(db, model, user).filter(model.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Record not found")
    return record


def save_changes(db: Session, record, payload):
    for name, value in payload.model_dump(exclude_unset=True).items():
        setattr(record, name, value)
    db.commit()
    db.refresh(record)
    return record


@router.get("/clients/{client_id}", response_model=ClientResponse)
def get_client(client_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return require_client(db, current_user, client_id)


@router.patch("/clients/{client_id}", response_model=ClientResponse)
def update_client(client_id: int, payload: ClientUpdate, db: Session = Depends(get_db),
                  current_user: User = Depends(get_current_user)):
    return save_changes(db, require_client(db, current_user, client_id), payload)


# Client deletion is intentionally deferred until foreign keys and archival are
# available for all dependent record types. Existing history must not be orphaned.


@router.get("/projects", response_model=List[ProjectResponse])
def get_projects(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return scoped_records(db, Project, current_user).order_by(Project.id.desc()).all()


@router.post("/projects", response_model=ProjectResponse, status_code=201)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db),
                   current_user: User = Depends(get_current_user)):
    require_client(db, current_user, payload.client_id)
    project = Project(**payload.model_dump())
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.get("/projects/{project_id}", response_model=ProjectResponse)
def get_project(project_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return require_record(db, current_user, Project, project_id)


@router.patch("/projects/{project_id}", response_model=ProjectResponse)
def update_project(project_id: int, payload: ProjectUpdate, db: Session = Depends(get_db),
                   current_user: User = Depends(get_current_user)):
    return save_changes(db, require_record(db, current_user, Project, project_id), payload)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    db.delete(require_record(db, current_user, Project, project_id))
    db.commit()


@router.get("/strategies", response_model=List[StrategyResponse])
def get_strategies(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return scoped_records(db, Strategy, current_user).order_by(Strategy.id.desc()).all()


@router.post("/strategies", response_model=StrategyResponse, status_code=201)
def create_strategy(payload: StrategyCreate, db: Session = Depends(get_db),
                    current_user: User = Depends(get_current_user)):
    require_client(db, current_user, payload.client_id)
    strategy = Strategy(**payload.model_dump())
    db.add(strategy)
    db.commit()
    db.refresh(strategy)
    return strategy


@router.get("/strategies/{strategy_id}", response_model=StrategyResponse)
def get_strategy(strategy_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return require_record(db, current_user, Strategy, strategy_id)


@router.patch("/strategies/{strategy_id}", response_model=StrategyResponse)
def update_strategy(strategy_id: int, payload: StrategyUpdate, db: Session = Depends(get_db),
                    current_user: User = Depends(get_current_user)):
    return save_changes(db, require_record(db, current_user, Strategy, strategy_id), payload)


@router.delete("/strategies/{strategy_id}", status_code=204)
def delete_strategy(strategy_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    db.delete(require_record(db, current_user, Strategy, strategy_id))
    db.commit()


@router.get("/workflow/runs", response_model=List[ExecutionSummary])
def get_workflow_runs(db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
                      limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    return (scoped_records(db, AgentExecutionLog, current_user)
            .order_by(AgentExecutionLog.id.desc()).offset(offset).limit(limit).all())


@router.get("/workflow/runs/{run_id}", response_model=ExecutionDetail)
def get_workflow_run(run_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return require_record(db, current_user, AgentExecutionLog, run_id)


@router.get("/workflow/config")
def get_workflow_config(current_user: User = Depends(get_current_user)):
    return workflow_provider_status()
