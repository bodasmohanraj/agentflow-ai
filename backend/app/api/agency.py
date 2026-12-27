"""Agency endpoints with consistent client ownership for records and analytics."""
import logging
from datetime import timedelta
from time import perf_counter
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from backend.app.agents.llm_provider import LLMProviderError
from backend.app.agents.workflow import SupervisorAgent, WorkflowConfigurationError
from backend.app.core.dependencies import get_current_user
from backend.app.core.time import utc_now_db
from backend.app.db.session import get_db
from backend.app.models.models import AgentExecutionLog, ApprovalRequest, Client, Project, Strategy, User
from backend.app.schemas.schemas import (
    AnalyticsSummary, ClientCreate, ClientResponse, KPIDashboard, StrategySummary, WorkflowTrigger,
)

router = APIRouter(prefix="/agency", tags=["agency"])
logger = logging.getLogger(__name__)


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
    return get_owned_client_query(db, current_user).all()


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
        failed_log.run_mode = supervisor.ai_mode if supervisor else None
        if supervisor and supervisor.ai_mode == "mock":
            failed_log.token_usage, failed_log.estimated_cost = 0, 0.0
        elif supervisor and supervisor.provider:
            failed_log.token_usage = supervisor.provider.reported_token_usage
        db.commit()
        logger.error("Workflow failed: %s", type(exc).__name__)
        if isinstance(exc, (LLMProviderError, WorkflowConfigurationError)):
            raise HTTPException(status_code=503, detail="Workflow is temporarily unavailable") from exc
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
        title=f"Campaign Content Review for {business_name}",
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


@router.get("/approvals")
def get_approvals(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return scoped_records(db, ApprovalRequest, current_user).all()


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
