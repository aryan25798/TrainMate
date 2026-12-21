"""Validated application settings loaded strictly from environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration. Refuses startup on missing or malformed values."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_name: str = "trainmate-chatbot"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # PostgreSQL
    database_url: str = Field(..., min_length=10)
    database_direct_url: str = Field(..., min_length=10)
    db_pool_min_size: int = Field(default=2, ge=1, le=50)
    db_pool_max_size: int = Field(default=10, ge=2, le=100)
    db_set_chatbot_role: bool = True

    # JWT
    jwt_algorithm: Literal["HS256", "RS256"] = "HS256"
    jwt_secret_key: str = Field(..., min_length=32)
    jwt_public_key: str = ""
    jwt_issuer: str = Field(default="trainmate-chatbot", min_length=2)
    jwt_audience: str = Field(default="trainmate-chatbot-web", min_length=2)
    access_token_ttl_seconds: int = Field(default=900, ge=60, le=86400)
    refresh_token_ttl_seconds: int = Field(default=604800, ge=300, le=2592000)

    # Security & CORS
    cors_allowed_origins: str = "http://localhost:5173"
    csrf_cookie_secure: bool = False
    rate_limit_login_per_minute: int = Field(default=10, ge=1, le=1000)
    rate_limit_lockout_seconds: int = Field(default=60, ge=5, le=3600)
    max_request_body_bytes: int = Field(default=1048576, ge=1024, le=10485760)
    max_chat_message_chars: int = Field(default=4000, ge=100, le=32000)

    # LLM
    llm_provider: Literal["openai", "gemini"] = "openai"
    llm_fallback_provider: Literal["", "openai", "gemini"] = ""
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    llm_routing_model: str = ""
    llm_max_output_tokens: int = Field(default=1024, ge=128, le=8192)
    llm_timeout_seconds: float = Field(default=30.0, ge=1.0, le=300.0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_max_tokens_per_request: int = Field(default=4096, ge=256, le=32768)
    llm_daily_user_token_budget: int = Field(default=200000, ge=1000, le=10000000)

    # Agents & HITL
    agent_max_turns: int = Field(default=12, ge=1, le=30)
    agent_max_tool_depth: int = Field(default=25, ge=1, le=40)
    hitl_ttl_seconds: int = Field(default=1800, ge=60, le=86400)
    checkpoint_keep_per_thread: int = Field(default=3, ge=1, le=20)

    # Bulk Operations Engine
    bulk_max_rows_admin: int = Field(default=10000, ge=1, le=50000)
    bulk_max_rows_coach: int = Field(default=1000, ge=1, le=10000)
    bulk_chunk_size: int = Field(default=500, ge=1, le=2000)
    snapshot_ttl_seconds: int = Field(default=1800, ge=60, le=86400)

    # Email intake allowlist
    email_sender_allowlist: str = "aryan@gmail.com"

    # MCP server
    mcp_server_url: str = ""
    mcp_host: str = "0.0.0.0"  # noqa: S104
    mcp_port: int = Field(default=8090, ge=1, le=65535)

    # Optional PG NOTIFY
    enable_pg_notify: bool = False

    # Observability
    otel_enabled: bool = False
    otel_exporter_otlp_endpoint: str = ""
    metrics_auth_token: str = ""

    @field_validator("database_url", "database_direct_url")
    @classmethod
    def validate_postgres_dsn(cls, value: str) -> str:
        lower = value.strip().lower()
        if not (lower.startswith("postgresql://") or lower.startswith("postgres://")):
            raise ValueError("Database URL must start with postgresql:// or postgres://")
        return value.strip()

    @model_validator(mode="after")
    def validate_cross_fields(self) -> Settings:
        if self.db_pool_max_size < self.db_pool_min_size:
            raise ValueError("db_pool_max_size must be >= db_pool_min_size")
        if self.jwt_algorithm == "RS256" and not self.jwt_public_key.strip():
            raise ValueError("jwt_public_key is required when jwt_algorithm is RS256")
        if self.app_env == "production" and not self.csrf_cookie_secure:
            raise ValueError("csrf_cookie_secure must be true in production")
        if self.app_env == "production":
            if self.llm_provider == "openai" and not self.openai_api_key.strip():
                raise ValueError("openai_api_key is required when llm_provider=openai in production")
            if self.llm_provider == "gemini" and not self.gemini_api_key.strip():
                raise ValueError("gemini_api_key is required when llm_provider=gemini in production")
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]

    @property
    def allowlisted_senders(self) -> set[str]:
        return {e.strip().lower() for e in self.email_sender_allowlist.split(",") if e.strip()}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached validated Settings instance."""
    return Settings()
