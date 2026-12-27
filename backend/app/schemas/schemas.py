from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from email_validator import EmailNotValidError, validate_email
from backend.app.core.config import settings
from typing import Optional, List, Dict, Any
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
    pass

class ClientResponse(ClientBase):
    id: int
    user_id: Optional[int] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class WorkflowTrigger(BaseModel):
    client_id: int
    service_requested: str = Field(min_length=1, max_length=256)
    target_topic: Optional[str] = Field(default="", max_length=2000)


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
