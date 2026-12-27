from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    PROJECT_NAME: str = "AgentFlow AI"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"
    CORS_ORIGINS: str = ""

    SECRET_KEY: str
    ALGORITHM: Literal["HS256", "HS384", "HS512"] = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=60 * 24 * 7, ge=1, le=10080)
    AUTH_RATE_LIMIT_MAX_ATTEMPTS: int = Field(default=10, ge=1, le=1000)
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1, le=3600)

    DATABASE_URL: str

    FREELLMAPI_BASE_URL: str = ""
    FREELLMAPI_API_KEY: str = ""
    FREELLMAPI_MODEL: str = "gpt-3.5-turbo"
    FREELLMAPI_TEMPERATURE: float = 0.7
    FREELLMAPI_MAX_TOKENS: int = 1000
    WORKFLOW_AI_MODE: Literal["live", "mock"] = "live"

    @model_validator(mode="after")
    def validate_production_settings(self):
        if self.ENVIRONMENT.lower() == "production":
            if len(self.SECRET_KEY) < 32 or self.SECRET_KEY.startswith("your-"):
                raise ValueError("Production requires a strong, unique SECRET_KEY")
            if self.WORKFLOW_AI_MODE != "live":
                raise ValueError("Mock workflows are disabled in production")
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
