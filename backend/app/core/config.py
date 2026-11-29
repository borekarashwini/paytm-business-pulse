"""Secure typed settings module powered by Pydantic Settings."""

from __future__ import annotations

from functools import lru_cache
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded exclusively from environment variables or .env."""

    app_name: str = "Paytm Business Pulse API"
    app_version: str = "1.0.0"
    api_v1_prefix: str = "/api/v1"

    environment: str = Field(default="development", alias="ENVIRONMENT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    database_url: str = Field(
        default="",
        alias="DATABASE_URL",
        description="Supabase PostgreSQL connection URI.",
    )
    gemini_api_key: str = Field(
        default="",
        alias="GEMINI_API_KEY",
        description="Google Gemini API key (backend-only; never used for math).",
    )
    gemini_model: str = Field(
        default="gemini-4-hydrogen",
        alias="GEMINI_MODEL",
        description="Active Gemini model for English/Hindi narrative explanations.",
    )
    gemini_timeout_seconds: float = Field(
        default=12.0,
        alias="GEMINI_TIMEOUT_SECONDS",
        ge=1.0,
        le=60.0,
        description="Maximum seconds to wait for a Gemini API response before safe fallback.",
    )
    gemini_max_retries: int = Field(
        default=1,
        alias="GEMINI_MAX_RETRIES",
        ge=0,
        le=3,
        description="Retry count for transient Gemini API failures.",
    )
    default_merchant_id: str = Field(
        default="11111111-1111-4111-8111-111111111111",
        alias="DEFAULT_MERCHANT_ID",
        description="Default seeded demo merchant UUID (Sharma Kirana & General Store).",
    )
    cors_origins: str = Field(
        default="*",
        alias="CORS_ORIGINS",
        description=(
            "Comma-separated allowed browser CORS origins. Wildcard '*' is allowed in development "
            "and automatically blocked in production (native Expo mobile clients do not require wildcard CORS)."
        ),
    )
    enable_docs: bool = Field(
        default=False,
        alias="ENABLE_DOCS",
        description="Explicitly enable /docs and /redoc in production (always enabled in non-production).",
    )
    host: str = Field(default="0.0.0.0", alias="HOST")
    port: int = Field(default=8000, alias="PORT")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    @field_validator("database_url", "gemini_api_key", "environment", "log_level", mode="before")
    @classmethod
    def clean_string_fields(cls, value: str | None) -> str:
        """Strip accidental whitespace from environment values."""
        return (value or "").strip()

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        """Ensure log level is a valid uppercase Python logging level."""
        level = value.upper()
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        return level if level in allowed else "INFO"

    @property
    def is_production(self) -> bool:
        """Return True when running in production (e.g., Google Cloud Run)."""
        return self.environment.lower() == "production"

    @property
    def docs_enabled(self) -> bool:
        """Enable OpenAPI docs in development/staging, or in production only when ENABLE_DOCS=true."""
        return (not self.is_production) or self.enable_docs

    @property
    def cors_origin_list(self) -> List[str]:
        """Return parsed list of CORS origins for FastAPI CORSMiddleware.

        In production, wildcard '*' is strictly rejected so only explicitly allowlisted
        browser origins are accepted (native React Native/Expo apps do not send browser
        Origin headers and continue working without wildcard CORS).
        """
        raw = (self.cors_origins or "").strip()
        if not raw or raw == "*":
            return [] if self.is_production else ["*"]

        origins: List[str] = []
        for item in raw.split(","):
            cleaned = item.strip().rstrip("/")
            if not cleaned:
                continue
            if self.is_production and cleaned == "*":
                continue
            origins.append(cleaned)
        return origins

    @property
    def is_database_configured(self) -> bool:
        """Return True when a non-placeholder database URI is supplied."""
        return bool(
            self.database_url
            and self.database_url.startswith(
                ("postgres://", "postgresql://", "postgresql+psycopg://", "sqlite://")
            )
            and "YOUR_PASSWORD" not in self.database_url
            and "YOUR_PROJECT_REF" not in self.database_url
        )

    @property
    def is_gemini_configured(self) -> bool:
        """Return True when a non-placeholder Gemini API key is configured."""
        return bool(
            self.gemini_api_key
            and self.gemini_api_key not in {"YOUR_GEMINI_API_KEY", "MY_GEMINI_API_KEY"}
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
