"""Tests for Phase 6 Admin Dashboard, Admin Users RBAC, and Git-based image path validation."""

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cli import seed_database
from app.models import Order, OrderStatus, PaymentStatus, Product
from app.services.storage import get_storage_provider


def test_admin_dashboard_real_counts_and_paid_only_sales(
    client: TestClient,
    db_session: Session,
    admin_headers: dict[str, str],
) -> None:
    seed_database(db_session)
    fries = db_session.scalar(select(Product).where(Product.slug == "snacks-french-fries"))
    assert fries is not None

    r1 = client.post(
        "/api/v1/orders",
        json={
            "customer_name": "Test One",
            "customer_phone": "+919876511111",
            "delivery_address": "10 Main St, Pollachi",
            "latitude": "10.665000",
            "longitude": "77.008200",
            "items": [{"product_id": fries.id, "quantity": 2}],
        },
    )
    assert r1.status_code == 201
    ord1_num = r1.json()["order_number"]

    # Mark ord1 delivered -> payment_status remains 'pending', so collected_sales_inr must stay 0.00
    for st in ("confirmed", "preparing", "ready", "delivered"):
        assert client.patch(
            f"/api/v1/admin/orders/{ord1_num}/status",
            headers=admin_headers,
            json={"status": st},
        ).status_code == 200

    dash1 = client.get("/api/v1/admin/dashboard", headers=admin_headers).json()
    assert dash1["total_orders"] == 1
    assert dash1["delivered_orders"] == 1
    assert dash1["website_orders"] == 1
    assert dash1["whatsapp_orders"] == 0
    assert dash1["collected_sales_inr"] == "0.00"

    # Explicitly mark order paid -> collected_sales_inr becomes 120.00
    ord1 = db_session.scalar(select(Order).where(Order.order_number == ord1_num))
    assert ord1 is not None
    ord1.payment_status = PaymentStatus.PAID.value
    db_session.commit()

    dash2 = client.get("/api/v1/admin/dashboard", headers=admin_headers).json()
    assert dash2["collected_sales_inr"] == "120.00"


def test_admin_users_rbac_and_self_deactivation_guard(
    client: TestClient,
    super_admin_headers: dict[str, str],
    admin_headers: dict[str, str],
    manager_headers: dict[str, str],
) -> None:
    # Manager cannot list users (403); admin can list but cannot create (403)
    assert client.get("/api/v1/admin/users", headers=manager_headers).status_code == 403
    assert client.get("/api/v1/admin/users", headers=admin_headers).status_code == 200
    assert (
        client.post(
            "/api/v1/admin/users",
            headers=admin_headers,
            json={
                "name": "Blocked",
                "email": "blocked@hiddengem.test",
                "password": "Password123!",
                "role": "manager",
            },
        ).status_code
        == 403
    )

    # Super admin can create and toggle users
    created = client.post(
        "/api/v1/admin/users",
        headers=super_admin_headers,
        json={
            "name": "New Manager",
            "email": "newmgr@hiddengem.test",
            "password": "Password123!",
            "role": "manager",
        },
    )
    assert created.status_code == 201
    assert "password_hash" not in created.text
    uid = created.json()["id"]

    toggled = client.patch(
        f"/api/v1/admin/users/{uid}",
        headers=super_admin_headers,
        json={"is_active": False},
    )
    assert toggled.status_code == 200
    assert toggled.json()["is_active"] is False

    # Super admin cannot self-deactivate
    me = client.get("/api/v1/admin/auth/me", headers=super_admin_headers).json()
    self_deact = client.patch(
        f"/api/v1/admin/users/{me['id']}",
        headers=super_admin_headers,
        json={"is_active": False},
    )
    assert self_deact.status_code == 400


def test_repo_image_path_validation_prevents_traversal_and_remote_urls() -> None:
    storage = get_storage_provider()
    assert (
        storage.validate_url("/wp-content/themes/emg-topas/assets/img/menu/menu-snacks.png")
        == "/wp-content/themes/emg-topas/assets/img/menu/menu-snacks.png"
    )
    for bad in (
        "/wp-content/themes/emg-topas/assets/img/../../etc/passwd",
        "https://evil.example.com/image.png",
        "/other/path/image.png",
    ):
        try:
            storage.validate_url(bad)
            assert False, f"Expected ValueError for {bad}"
        except ValueError:
            pass
