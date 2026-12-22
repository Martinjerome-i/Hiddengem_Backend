"""Tests for SQLAlchemy model constraints, seed idempotency, and Alembic migrations."""

import os
import subprocess
import sys
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.cli import seed_database
from app.core.auth import hash_password
from app.core.config import Settings
from app.models import AdminUser, Category, DeliverySettings, Product, Subcategory


def test_product_negative_price_rejected_at_db(db_session: Session) -> None:
    cat = Category(name="Test Cat", slug="test-cat-neg", display_order=1)
    db_session.add(cat)
    db_session.flush()

    bad_prod = Product(
        category_id=cat.id,
        name="Negative Item",
        slug="negative-item",
        price=Decimal("-5.00"),
    )
    db_session.add(bad_prod)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_category_unique_slug_constraint(db_session: Session) -> None:
    db_session.add(Category(name="Cat 1", slug="dup-slug"))
    db_session.flush()
    db_session.add(Category(name="Cat 2", slug="dup-slug"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_subcategory_unique_slug_per_category(db_session: Session) -> None:
    cat = Category(name="Cat", slug="cat-sub-uq")
    db_session.add(cat)
    db_session.flush()
    db_session.add(Subcategory(category_id=cat.id, name="Sub 1", slug="same-sub"))
    db_session.flush()
    db_session.add(Subcategory(category_id=cat.id, name="Sub 2", slug="same-sub"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_invalid_admin_role_rejected(db_session: Session) -> None:
    user = AdminUser(
        name="Bad Role",
        email="badrole@hiddengem.test",
        password_hash=hash_password("StrongPass123!"),
        role="customer",
    )
    db_session.add(user)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_delivery_radius_must_be_positive(db_session: Session) -> None:
    ds = DeliverySettings(max_delivery_radius_km=Decimal("0.00"))
    db_session.add(ds)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_seed_idempotency_and_preserves_edits(db_session: Session) -> None:
    first = seed_database(db_session)
    assert first["categories_created"] == 11
    assert first["products_created"] == 46

    # Simulate admin editing a product price and availability
    fries = db_session.scalar(select(Product).where(Product.slug == "snacks-french-fries"))
    assert fries is not None
    fries.price = Decimal("75.00")
    fries.is_available = False
    db_session.commit()

    second = seed_database(db_session)
    assert second["categories_created"] == 0
    assert second["products_created"] == 0

    db_session.refresh(fries)
    assert fries.price == Decimal("75.00")
    assert fries.is_available is False


def test_alembic_upgrade_and_downgrade_on_isolated_test_db(test_settings: Settings) -> None:
    if "hiddengem_test" not in test_settings.DATABASE_URL:
        pytest.skip("Not targeting hiddengem_test")

    env = os.environ.copy()
    env["DATABASE_URL"] = test_settings.DATABASE_URL
    # Drop tables first so Alembic owns schema state during this test
    from app.db.base import Base
    from app.db.session import create_db_engine

    engine = create_db_engine(test_settings)
    Base.metadata.drop_all(bind=engine)
    engine.dispose()

    up = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, capture_output=True, text=True)
    assert up.returncode == 0, up.stderr

    down = subprocess.run([sys.executable, "-m", "alembic", "downgrade", "base"], env=env, capture_output=True, text=True)
    assert down.returncode == 0, down.stderr

    # Restore schema for subsequent tests
    engine = create_db_engine(test_settings)
    Base.metadata.create_all(bind=engine)
    engine.dispose()
