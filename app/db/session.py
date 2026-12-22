"""Database engine, session factory, and lifecycle helpers."""

import logging
from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


def create_db_engine(settings: Settings) -> Engine:
    """Create a pooled SQLAlchemy 2.x PostgreSQL engine."""
    return create_engine(
        settings.DATABASE_URL,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_POOL_RECYCLE,
        pool_pre_ping=True,
        echo=settings.DB_ECHO,
        future=True,
    )


_settings = get_settings()
engine = create_db_engine(_settings)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_db_connection(db_engine: Engine | None = None) -> bool:
    """Verify PostgreSQL connectivity and migrated schema availability."""
    target_engine = db_engine or engine
    try:
        with target_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            conn.execute(text("SELECT 1 FROM categories LIMIT 1"))
        return True
    except SQLAlchemyError as exc:
        logger.error("PostgreSQL readiness check failed: %s", exc.__class__.__name__)
        return False


def dispose_db_engine(db_engine: Engine | None = None) -> None:
    """Dispose pooled database connections on shutdown."""
    target_engine = db_engine or engine
    target_engine.dispose()
