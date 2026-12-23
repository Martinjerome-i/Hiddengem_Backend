"""Shared pytest fixtures for backend foundation and Phase 3 tests."""

import os
from collections.abc import Generator

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.auth import create_access_token, hash_password
from app.core.config import Settings
from app.db.base import Base
from app.db.session import create_db_engine, get_db
from app.main import create_app
from app.models import AdminRole, AdminUser

_DOTENV = dotenv_values(".env")


def _get_test_db_url() -> str:
    url = os.getenv("TEST_DATABASE_URL") or _DOTENV.get("TEST_DATABASE_URL")
    if not url:
        return "postgresql+psycopg://postgres:postgres@localhost:5432/hiddengem_test"
    return url


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    """Provide isolated test settings targeting hiddengem_test."""
    return Settings(
        _env_file=None,
        APP_NAME="Hidden Gem Cafe API (Test)",
        APP_ENV="test",
        DEBUG=False,
        SECRET_KEY="test-only-secret-key-at-least-32-chars",
        DATABASE_URL=_get_test_db_url(),
        TEST_DATABASE_URL=_get_test_db_url(),
        CORS_ALLOWED_ORIGINS=["http://localhost:8081", "http://127.0.0.1:8081"],
        TRUSTED_HOSTS=["localhost", "127.0.0.1", "testserver"],
        WHATSAPP_WEBHOOK_SECRET="dev-whatsapp-webhook-secret",
    )


@pytest.fixture(scope="session")
def test_engine(test_settings: Settings):
    """Create a session-scoped engine on hiddengem_test and ensure clean schema."""
    if "hiddengem_test" not in test_settings.DATABASE_URL:
        raise RuntimeError("Refusing to run destructive test setup outside hiddengem_test.")
    engine = create_db_engine(test_settings)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture
def db_session(test_engine) -> Generator[Session, None, None]:
    """Yield an isolated SQLAlchemy session backed by a rolled-back transaction."""
    connection = test_engine.connect()
    transaction = connection.begin()
    TestingSessionLocal = sessionmaker(bind=connection, autoflush=False, autocommit=False, expire_on_commit=False)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def client(test_settings: Settings, db_session: Session) -> Generator[TestClient, None, None]:
    """Yield a FastAPI TestClient wired to the isolated test DB session."""
    app = create_app(settings_override=test_settings)
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _make_admin_headers(db_session: Session, test_settings: Settings, role: AdminRole, email: str) -> dict[str, str]:
    user = AdminUser(
        name=f"Test {role.value}",
        email=email,
        password_hash=hash_password("StrongPass123!"),
        role=role.value,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    token, _ = create_access_token(str(user.id), user.role, test_settings.SECRET_KEY)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def super_admin_headers(db_session: Session, test_settings: Settings) -> dict[str, str]:
    return _make_admin_headers(db_session, test_settings, AdminRole.SUPER_ADMIN, "super@hiddengem.test")


@pytest.fixture
def admin_headers(db_session: Session, test_settings: Settings) -> dict[str, str]:
    return _make_admin_headers(db_session, test_settings, AdminRole.ADMIN, "admin@hiddengem.test")


@pytest.fixture
def manager_headers(db_session: Session, test_settings: Settings) -> dict[str, str]:
    return _make_admin_headers(db_session, test_settings, AdminRole.MANAGER, "manager@hiddengem.test")
