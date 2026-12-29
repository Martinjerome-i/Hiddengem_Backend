"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-driven application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    APP_NAME: str = "Hidden Gem Cafe API"
    APP_ENV: Literal["development", "test", "production"] = "development"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    SECRET_KEY: str = Field(
        default="dev-only-insecure-secret-key-do-not-use-in-prod",
        min_length=16,
    )

    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5432/hiddengem_dev"
    TEST_DATABASE_URL: str | None = None

    DB_POOL_SIZE: int = Field(default=5, ge=1, le=100)
    DB_MAX_OVERFLOW: int = Field(default=10, ge=0, le=100)
    DB_POOL_TIMEOUT: int = Field(default=30, ge=1, le=300)
    DB_POOL_RECYCLE: int = Field(default=1800, ge=60, le=86400)
    DB_ECHO: bool = False

    CORS_ALLOWED_ORIGINS: list[str] | str = Field(
        default_factory=lambda: ["http://localhost:8081", "http://127.0.0.1:8081"]
    )
    TRUSTED_HOSTS: list[str] | str = Field(
        default_factory=lambda: ["localhost", "127.0.0.1", "testserver"]
    )

    # XoftAPI WhatsApp Gateway (optional in dev/test; required when WhatsApp is enabled)
    XOFTAPI_BASE_URL: str = "https://xoftapi.lajix.com/api/v1"
    XOFTAPI_INSTANCE_ID: str = ""
    XOFTAPI_API_TOKEN: str = ""
    WHATSAPP_WEBHOOK_SECRET: str = "dev-whatsapp-webhook-secret"
    WHATSAPP_SESSION_TTL_MINUTES: int = Field(default=60, ge=5, le=1440)
    SUPER_ADMIN_SETUP_SECRET: str = ""

    # Optional persistent product image object storage (Cloudinary Free Plan)
    CLOUDINARY_CLOUD_NAME: str = ""
    CLOUDINARY_API_KEY: str = ""
    CLOUDINARY_API_SECRET: str = ""
    CLOUDINARY_UPLOAD_FOLDER: str = "hiddengem/products"
    CLOUDINARY_USAGE_CACHE_SECONDS: int = Field(default=600, ge=30, le=86400)
    CLOUDINARY_WARN_PERCENT: float = Field(default=70.0, ge=1.0, le=99.0)
    CLOUDINARY_HIGH_WARN_PERCENT: float = Field(default=85.0, ge=1.0, le=99.0)
    CLOUDINARY_CUTOFF_PERCENT: float = Field(default=95.0, ge=1.0, le=100.0)

    # Dedicated GitHub LFS Backup Repository (Hiddengem_Assets)
    GITHUB_ASSETS_TOKEN: str = ""
    GITHUB_ASSETS_OWNER: str = ""
    GITHUB_ASSETS_REPO: str = "Hiddengem_Assets"
    GITHUB_ASSETS_BRANCH: str = "main"
    ASSETS_PUBLIC_BASE_URL: str = ""

    # Durable PostgreSQL backup worker
    IMAGE_BACKUP_WORKER_ENABLED: bool = True
    IMAGE_BACKUP_MAX_ATTEMPTS: int = Field(default=5, ge=1, le=20)

    @field_validator("CORS_ALLOWED_ORIGINS", "TRUSTED_HOSTS", mode="before")
    @classmethod
    def parse_comma_separated(cls, value: list[str] | str) -> list[str]:
        """Accept either a JSON list or a comma-separated string."""
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("API_V1_PREFIX")
    @classmethod
    def normalize_prefix(cls, value: str) -> str:
        """Ensure API prefix starts with a slash and has no trailing slash."""
        if not value.startswith("/"):
            value = f"/{value}"
        return value.rstrip("/") or "/api/v1"

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_postgres_url(cls, value: str) -> str:
        """Ensure DATABASE_URL targets PostgreSQL."""
        if not value.startswith(("postgresql://", "postgresql+psycopg://", "postgresql+psycopg2://")):
            raise ValueError("DATABASE_URL must be a PostgreSQL connection string.")
        return value

    @model_validator(mode="after")
    def validate_production_constraints(self) -> "Settings":
        """Enforce strict security and CORS rules in production."""
        if self.APP_ENV == "production":
            if self.DEBUG:
                raise ValueError("DEBUG must be False in production.")
            if (
                not self.SECRET_KEY
                or "change-me" in self.SECRET_KEY
                or "dev-only" in self.SECRET_KEY
                or len(self.SECRET_KEY) < 32
            ):
                raise ValueError("A strong SECRET_KEY (>=32 chars) is required in production.")
            if not self.CORS_ALLOWED_ORIGINS or "*" in self.CORS_ALLOWED_ORIGINS:
                raise ValueError("Production CORS_ALLOWED_ORIGINS must be explicit and cannot contain '*'.")
            if not self.TRUSTED_HOSTS or "*" in self.TRUSTED_HOSTS:
                raise ValueError("Production TRUSTED_HOSTS must be explicit and cannot contain '*'.")
            if (
                not self.WHATSAPP_WEBHOOK_SECRET
                or "dev-" in self.WHATSAPP_WEBHOOK_SECRET
                or "change-me" in self.WHATSAPP_WEBHOOK_SECRET
                or len(self.WHATSAPP_WEBHOOK_SECRET) < 16
            ):
                raise ValueError("A strong WHATSAPP_WEBHOOK_SECRET (>=16 chars) is required in production.")
            if self.SUPER_ADMIN_SETUP_SECRET and (
                "change-me" in self.SUPER_ADMIN_SETUP_SECRET
                or len(self.SUPER_ADMIN_SETUP_SECRET) < 24
            ):
                raise ValueError("SUPER_ADMIN_SETUP_SECRET must be at least 24 characters in production.")
        elif self.SUPER_ADMIN_SETUP_SECRET and len(self.SUPER_ADMIN_SETUP_SECRET) < 16:
            raise ValueError("SUPER_ADMIN_SETUP_SECRET must be at least 16 characters when configured.")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
