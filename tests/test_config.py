"""Tests for Pydantic settings and production configuration validation."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_development_defaults_valid() -> None:
    settings = Settings(_env_file=None, APP_ENV="development")
    assert settings.API_V1_PREFIX == "/api/v1"
    assert settings.CORS_ALLOWED_ORIGINS == ["http://localhost:8081", "http://127.0.0.1:8081"]


def test_comma_separated_cors_parsing() -> None:
    settings = Settings(
        APP_ENV="development",
        CORS_ALLOWED_ORIGINS="https://hiddengemcafe.com, http://localhost:8081",
    )
    assert settings.CORS_ALLOWED_ORIGINS == ["https://hiddengemcafe.com", "http://localhost:8081"]


def test_non_postgres_database_url_rejected() -> None:
    with pytest.raises(ValidationError, match="PostgreSQL"):
        Settings(DATABASE_URL="sqlite:///./test.db")


def test_production_rejects_debug_mode() -> None:
    with pytest.raises(ValidationError, match="DEBUG must be False"):
        Settings(
            APP_ENV="production",
            DEBUG=True,
            SECRET_KEY="a-very-strong-production-secret-key-32-plus-chars",
            CORS_ALLOWED_ORIGINS=["https://hiddengemcafe.com"],
        )


def test_production_rejects_weak_secret_key() -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(
            APP_ENV="production",
            DEBUG=False,
            SECRET_KEY="change-me-in-production-placeholder",
            CORS_ALLOWED_ORIGINS=["https://hiddengemcafe.com"],
        )


def test_production_rejects_wildcard_cors() -> None:
    with pytest.raises(ValidationError, match="cannot contain '\\*'"):
        Settings(
            APP_ENV="production",
            DEBUG=False,
            SECRET_KEY="a-very-strong-production-secret-key-32-plus-chars",
            WHATSAPP_WEBHOOK_SECRET="strong-prod-webhook-secret-16plus",
            CORS_ALLOWED_ORIGINS=["*"],
        )


def test_production_rejects_default_webhook_secret_and_wildcard_hosts() -> None:
    with pytest.raises(ValidationError, match="WHATSAPP_WEBHOOK_SECRET"):
        Settings(
            APP_ENV="production",
            DEBUG=False,
            SECRET_KEY="a-very-strong-production-secret-key-32-plus-chars",
            CORS_ALLOWED_ORIGINS=["https://hiddengemcafe.com"],
            TRUSTED_HOSTS=["hiddengem-api.onrender.com"],
        )

    with pytest.raises(ValidationError, match="TRUSTED_HOSTS"):
        Settings(
            APP_ENV="production",
            DEBUG=False,
            SECRET_KEY="a-very-strong-production-secret-key-32-plus-chars",
            WHATSAPP_WEBHOOK_SECRET="strong-prod-webhook-secret-16plus",
            CORS_ALLOWED_ORIGINS=["https://hiddengemcafe.com"],
            TRUSTED_HOSTS=["*"],
        )
