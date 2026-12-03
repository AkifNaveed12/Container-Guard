"""Application configuration loaded exclusively from environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the ContainerGuard API service."""

    model_config = SettingsConfigDict(
        env_prefix="CG_",
        env_file=None,
        case_sensitive=False,
        extra="ignore",
    )

    env: Literal["dev", "test", "prod"] = "dev"
    log_level: str = "INFO"

    database_url: str = Field(default="")
    session_secret: str = Field(default="")
    approval_key: str = Field(default="")

    session_ttl_seconds: int = Field(default=86400, ge=300, le=604800)
    cookie_secure: bool = False
    session_cookie_name: str = "cg_session"
    csrf_cookie_name: str = "csrf_token"

    login_rate_limit_max_attempts: int = Field(default=5, ge=1, le=100)
    login_rate_limit_window_seconds: int = Field(default=60, ge=10, le=3600)

    ingest_max_body_bytes: int = Field(default=1_048_576, ge=1024, le=10_485_760)
    ingest_rate_limit_per_sec: int = Field(default=50, ge=1, le=1000)
    ingest_clock_skew_seconds: int = Field(default=300, ge=10, le=3600)
    host_offline_after_seconds: int = Field(default=45, ge=15, le=600)

    def validate_runtime(self) -> None:
        """Verify mandatory runtime secrets and connection settings are present."""
        if not self.database_url:
            raise RuntimeError("CG_DATABASE_URL must be configured")
        if len(self.session_secret) < 32:
            raise RuntimeError("CG_SESSION_SECRET must be at least 32 characters")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
