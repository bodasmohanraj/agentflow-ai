from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from email_validator import EmailNotValidError, validate_email
from backend.app.core.config import settings
from typing import Optional, List, Dict, Any, Literal
from datetime import datetime

class UserBase(BaseModel):
    email: str
    full_name: Optional[str] = None
    role: Optional[str] = "client"

class UserCreate(UserBase):
    password: SecretStr = Field(min_length=12, max_length=256)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        try:
            return validate_email(
                value.strip(),
                check_deliverability=False,
                test_environment=settings.ENVIRONMENT.lower() != "production",
            ).normalized.lower()
        except EmailNotValidError as exc:
            raise ValueError("Invalid email address") from exc


class ChangePassword(BaseModel):
    current_password: SecretStr = Field(min_length=1, max_length=1024)
    new_password: SecretStr = Field(min_length=12, max_length=256)

class UserResponse(BaseModel):
    id: int
    email: str
    full_name: Optional[str] = None
    role: str
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class Token(BaseModel):
    access_token: str
    token_type: str

class ClientBase(BaseModel):
    business_name: str
    industry: Optional[str] = None
    website: Optional[str] = None
    business_description: Optional[str] = None
    target_audience: Optional[str] = None
    competitors: Optional[str] = None
    brand_voice: Optional[str] = None
    marketing_goals: Optional[str] = None
    social_media_links: Optional[Dict[str, str]] = None

class ClientCreate(ClientBase):
    model_config = ConfigDict(extra="forbid")
    business_name: str = Field(min_length=1, max_length=256)

    @field_validator("business_name")
    @classmethod
    def valid_name(cls, value):
        if not value.strip():
            raise ValueError("Business name is required")
        return value.strip()

class ClientResponse(ClientBase):
    id: int
    user_id: Optional[int] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class WorkflowTrigger(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: int = Field(gt=0)
    service_requested: str = Field(min_length=1, max_length=256)
    target_topic: Optional[str] = Field(default="", max_length=2000)
    confirmed_campaign_lines: str = Field(default="", max_length=2000)


class AnalyticsSummary(BaseModel):
    total_clients: int
    total_projects: int
    active_projects: int
    completed_projects: int
    total_strategies: int
    total_agent_executions: int
    successful_executions: int
    failed_executions: int
    pending_approvals: int


class KPIDashboard(BaseModel):
    client_growth_last_30d: Optional[float]
    agent_execution_trend: Optional[float]
    period_days: int
    project_status_distribution: Dict[str, int]
    top_clients: List[Dict[str, Any]]
    success_count: int
    failure_count: int


class StrategySummary(BaseModel):
    id: int
    title: str
    client_name: str
    created_at: Optional[str] = None


class ClientUpdate(ClientBase):
    model_config = ConfigDict(extra="forbid")
    business_name: Optional[str] = Field(default=None, min_length=1, max_length=256)

    @field_validator("business_name")
    @classmethod
    def valid_name(cls, value):
        if not value or not value.strip():
            raise ValueError("Business name is required")
        return value.strip()


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=256)
    description: Optional[str] = Field(default=None, max_length=20000)
    status: Literal["active", "completed", "planned", "paused"] = "active"

    @field_validator("name")
    @classmethod
    def valid_name(cls, value):
        if not value or not value.strip():
            raise ValueError("Project name is required")
        return value.strip()


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = Field(default=None, min_length=1, max_length=256)
    description: Optional[str] = Field(default=None, max_length=20000)
    status: Optional[Literal["active", "completed", "planned", "paused"]] = None

    @field_validator("name", "status")
    @classmethod
    def nonempty(cls, value):
        if not value or not value.strip():
            raise ValueError("Value is required")
        return value.strip()


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    client_id: int
    name: str
    description: Optional[str]
    status: Optional[str]
    created_at: Optional[datetime]


class StrategyFields(BaseModel):
    executive_summary: Optional[str] = Field(default=None, max_length=20000)
    business_analysis: Optional[str] = Field(default=None, max_length=20000)
    target_audience_personas: Optional[str] = Field(default=None, max_length=20000)
    competitor_positioning: Optional[str] = Field(default=None, max_length=20000)
    brand_positioning: Optional[str] = Field(default=None, max_length=20000)
    marketing_objectives: Optional[str] = Field(default=None, max_length=20000)
    recommended_channels: Optional[str] = Field(default=None, max_length=20000)
    content_pillars: Optional[str] = Field(default=None, max_length=20000)
    campaign_ideas: Optional[str] = Field(default=None, max_length=20000)
    kpis_and_metrics: Optional[Dict[str, Any]] = None
    thirty_day_action_plan: Optional[str] = Field(default=None, max_length=20000)


class StrategyCreate(StrategyFields):
    model_config = ConfigDict(extra="forbid")
    client_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=256)

    @field_validator("title")
    @classmethod
    def valid_title(cls, value):
        if not value or not value.strip():
            raise ValueError("Strategy title is required")
        return value.strip()


class StrategyUpdate(StrategyFields):
    model_config = ConfigDict(extra="forbid")
    title: Optional[str] = Field(default=None, min_length=1, max_length=256)

    @field_validator("title")
    @classmethod
    def valid_title(cls, value):
        if not value or not value.strip():
            raise ValueError("Strategy title is required")
        return value.strip()


class StrategyResponse(StrategyFields):
    model_config = ConfigDict(from_attributes=True)
    id: int
    client_id: int
    title: str
    created_at: Optional[datetime]


class ExecutionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    client_id: Optional[int]
    agent_name: str
    task: str
    status: str
    run_mode: Optional[str]
    execution_time_ms: Optional[float]
    token_usage: Optional[int]
    estimated_cost: Optional[float]
    created_at: Optional[datetime]


class ExecutionDetail(ExecutionSummary):
    output: Optional[Dict[str, Any]]


class ApprovalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    client_id: Optional[int]
    action_type: str
    title: str
    payload: Dict[str, Any]
    qa_passed: bool
    status: Optional[str]
    created_at: Optional[datetime]


class QueuedCampaign(WorkflowTrigger):
    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{16,64}$")
    max_revisions: int = Field(default=0, ge=0, le=3, strict=True)
