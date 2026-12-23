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


def test_dashboard_catalog_counts_customers_and_audit_logs(
    client: TestClient,
    db_session: Session,
    super_admin_headers: dict[str, str],
    manager_headers: dict[str, str],
) -> None:
    seed_database(db_session)
    fries = db_session.scalar(select(Product).where(Product.slug == "snacks-french-fries"))
    assert fries is not None

    order_resp = client.post(
        "/api/v1/orders",
        json={
            "customer_name": "Priya Anand",
            "customer_phone": "+919876543210",
            "delivery_address": "12 Gandhi Rd, Pollachi",
            "latitude": "10.665000",
            "longitude": "77.008200",
            "items": [{"product_id": fries.id, "quantity": 1}],
        },
    )
    assert order_resp.status_code == 201
    order_num = order_resp.json()["order_number"]

    assert (
        client.patch(
            f"/api/v1/admin/orders/{order_num}/status",
            headers=super_admin_headers,
            json={"status": "confirmed", "reason": "Verified by super admin"},
        ).status_code
        == 200
    )

    dash = client.get("/api/v1/admin/dashboard", headers=super_admin_headers)
    assert dash.status_code == 200
    d = dash.json()
    assert d["total_categories"] == 11
    assert d["active_categories"] == 11
    assert d["total_products"] == 46
    assert d["active_products"] == 46

    cust = client.get("/api/v1/admin/customers?search=Priya", headers=super_admin_headers)
    assert cust.status_code == 200
    c_body = cust.json()
    assert c_body["total"] == 1
    assert c_body["items"][0]["name"] == "Priya Anand"
    assert "987654" not in c_body["items"][0]["phone_masked"]
    assert c_body["items"][0]["orders_count"] == 1

    # Manager cannot view audit logs; super_admin can
    assert client.get("/api/v1/admin/audit-logs", headers=manager_headers).status_code == 403
    logs = client.get("/api/v1/admin/audit-logs", headers=super_admin_headers)
    assert logs.status_code == 200
    l_body = logs.json()
    assert l_body["total"] >= 1
    assert any(item["order_number"] == order_num and item["new_status"] == "confirmed" for item in l_body["items"])


def test_admin_httponly_cookie_session_flow(client: TestClient, db_session: Session) -> None:
    from app.core.auth import hash_password
    from app.models import AdminRole, AdminUser

    user = AdminUser(
        name="Cookie Super Admin",
        email="cookie-super@hiddengem.test",
        password_hash=hash_password("CookieSecret123!"),
        role=AdminRole.SUPER_ADMIN.value,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()

    login_resp = client.post(
        "/api/v1/admin/auth/login",
        json={"email": "cookie-super@hiddengem.test", "password": "CookieSecret123!"},
    )
    assert login_resp.status_code == 200
    assert "hg_admin_token" in login_resp.cookies
    set_cookie_header = login_resp.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie_header

    # Subsequent /me without Authorization header succeeds via HttpOnly cookie
    me_resp = client.get("/api/v1/admin/auth/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["role"] == "super_admin"

    # Cookie-authenticated state-changing request without Origin/Referer is rejected (403 CSRF)
    csrf_missing = client.post("/api/v1/admin/auth/logout")
    assert csrf_missing.status_code == 403

    # Cookie-authenticated state-changing request from untrusted Origin is rejected (403 CSRF)
    csrf_bad = client.post(
        "/api/v1/admin/auth/logout",
        headers={"Origin": "https://evil.example.com"},
    )
    assert csrf_bad.status_code == 403

    # Logout with trusted Origin revokes token and clears cookie
    logout_resp = client.post(
        "/api/v1/admin/auth/logout",
        headers={"Origin": "http://localhost:8081"},
    )
    assert logout_resp.status_code == 200
    assert client.get("/api/v1/admin/auth/me").status_code == 401
