from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    PROJECT_NAME: str = "AgentFlow AI"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"
    CORS_ORIGINS: str = ""

    SECRET_KEY: str = Field(repr=False)
    ALGORITHM: Literal["HS256", "HS384", "HS512"] = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=60 * 24 * 7, ge=1, le=10080)
    AUTH_RATE_LIMIT_MAX_ATTEMPTS: int = Field(default=10, ge=1, le=1000)
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1, le=3600)

    DATABASE_URL: str

    FREELLMAPI_BASE_URL: str = ""
    FREELLMAPI_API_KEY: str = Field(default="", repr=False)
    FREELLMAPI_MODEL: str = "gpt-3.5-turbo"
    FREELLMAPI_TEMPERATURE: float = Field(default=0.7, ge=0, le=2)
    FREELLMAPI_MAX_TOKENS: int = Field(default=1000, ge=64, le=8192)
    WORKFLOW_AI_MODE: Literal["live", "mock"] = "live"

    # Server-side provider selection. Existing FreeLLMAPI installations keep working.
    LLM_PROVIDER: Literal["freellmapi", "ollama", "groq", "openai_compatible"] = "freellmapi"
    LLM_FALLBACK_PROVIDER: Literal["none", "freellmapi", "ollama", "groq", "openai_compatible"] = "none"
    LLM_TIMEOUT_SECONDS: float = Field(default=120, ge=5, le=300)
    LLM_TEMPERATURE: float = Field(default=0.3, ge=0, le=2)
    LLM_MAX_OUTPUT_TOKENS: int = Field(default=1600, ge=64, le=8192)
    LLM_MAX_CONTEXT_CHARS: int = Field(default=60000, ge=4000, le=200000)
    WORKFLOW_LIVE_USER_LIMIT_PER_MINUTE: int = Field(default=3, ge=1, le=60)
    WORKFLOW_LIVE_GLOBAL_LIMIT_PER_MINUTE: int = Field(default=8, ge=1, le=120)

    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434/v1"
    WORKFLOW_MAX_REVISIONS: int = Field(default=2, ge=0, le=3)
    WORKFLOW_QUEUE_LIMIT: int = Field(default=3, ge=1, le=20)
    WORKFLOW_WORKER_ENABLED: bool = True
    WORKFLOW_AI_ENABLED: bool = True
    # Optional local-only writing model. Never changes the configured provider.
    OLLAMA_WRITING_MODEL: str = ""
    REGISTRATION_ENABLED: bool | None = None
    OLLAMA_MODEL: str = "qwen2.5-coder:3b"
    GROQ_API_KEY: str = Field(default="", repr=False)
    GROQ_MODEL: str = ""
    LLM_BASE_URL: str = ""
    LLM_API_KEY: str = Field(default="", repr=False)
    LLM_MODEL: str = ""
    LLM_COMPAT_TOKEN_FIELD: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"

    # Optional operator-supplied USD rates. Unknown rates stay unknown.
    FREELLMAPI_INPUT_USD_PER_MILLION: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    FREELLMAPI_OUTPUT_USD_PER_MILLION: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    GROQ_INPUT_USD_PER_MILLION: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    GROQ_OUTPUT_USD_PER_MILLION: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    LLM_INPUT_USD_PER_MILLION: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    LLM_OUTPUT_USD_PER_MILLION: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_production_settings(self):
        if self.ENVIRONMENT.lower() == "production":
            if len(self.SECRET_KEY) < 32 or self.SECRET_KEY.startswith("your-"):
                raise ValueError("Production requires a strong, unique SECRET_KEY")
            if self.WORKFLOW_AI_MODE != "live":
                raise ValueError("Mock workflows are disabled in production")
            if not self.DATABASE_URL.startswith(("postgresql://", "postgres://")):
                raise ValueError("Production requires PostgreSQL")
            origins = self.allowed_origins
            if not origins:
                raise ValueError("Production requires an explicit frontend origin")
            for origin in origins:
                parsed = urlsplit(origin)
                if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                        or parsed.path or parsed.query or parsed.fragment or "*" in origin):
                    raise ValueError("Use exact HTTPS origins in production")
            if self.WORKFLOW_AI_ENABLED and not self.WORKFLOW_WORKER_ENABLED:
                raise ValueError("Production AI requires the background worker")
        return self

    @property
    def allowed_origins(self) -> list[str]:
        origins = [origin.strip().rstrip("/") for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
        if self.ENVIRONMENT.lower() == "production" and "*" in origins:
            raise ValueError("CORS_ORIGINS must list explicit origins in production")
        if origins:
            return origins
        if self.ENVIRONMENT.lower() != "production":
            return ["http://localhost:3000", "http://localhost:3001", "http://127.0.0.1:3000", "http://127.0.0.1:3001"]
        return []


settings = Settings()
