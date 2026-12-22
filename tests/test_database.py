"""Tests for PostgreSQL connectivity and unavailable database handling."""

import os

import pytest
from sqlalchemy import create_engine

from app.core.config import Settings
from app.db.session import check_db_connection, create_db_engine


def test_check_db_connection_returns_false_when_unreachable() -> None:
    unreachable_engine = create_engine(
        "postgresql+psycopg://postgres:invalid@127.0.0.1:59999/nonexistent",
        connect_args={"connect_timeout": 1},
    )
    try:
        assert check_db_connection(unreachable_engine) is False
    finally:
        unreachable_engine.dispose()


def test_live_postgresql_connectivity() -> None:
    test_db_url = os.getenv("TEST_DATABASE_URL")
    if not test_db_url:
        pytest.skip("TEST_DATABASE_URL not set; skipping live PostgreSQL connectivity test.")

    settings = Settings(APP_ENV="test", DATABASE_URL=test_db_url)
    live_engine = create_db_engine(settings)
    try:
        assert check_db_connection(live_engine) is True
    finally:
        live_engine.dispose()
