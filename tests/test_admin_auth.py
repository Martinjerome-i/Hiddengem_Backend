"""Tests for admin authentication, token revocation, and role-based access control."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.auth import hash_password
from app.models import AdminRole, AdminUser


def test_admin_login_me_and_logout_flow(client: TestClient, db_session: Session) -> None:
    user = AdminUser(
        name="Owner",
        email="owner@hiddengem.test",
        password_hash=hash_password("OwnerSecret123!"),
        role=AdminRole.SUPER_ADMIN.value,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()

    login_resp = client.post(
        "/api/v1/admin/auth/login",
        json={"email": "owner@hiddengem.test", "password": "OwnerSecret123!"},
    )
    assert login_resp.status_code == 200
    body = login_resp.json()
    assert "access_token" in body
    assert "password_hash" not in login_resp.text
    assert body["user"]["role"] == "super_admin"

    headers = {"Authorization": f"Bearer {body['access_token']}"}
    me_resp = client.get("/api/v1/admin/auth/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "owner@hiddengem.test"

    logout_resp = client.post("/api/v1/admin/auth/logout", headers=headers)
    assert logout_resp.status_code == 200

    revoked_resp = client.get("/api/v1/admin/auth/me", headers=headers)
    assert revoked_resp.status_code == 401


def test_logged_out_token_remains_rejected_after_app_restart(
    test_settings,
    db_session: Session,
) -> None:
    """Verify JTI revocation is persisted in PostgreSQL across FastAPI app restarts."""
    from fastapi.testclient import TestClient as RestartTestClient
    from app.db.session import get_db
    from app.main import create_app

    user = AdminUser(
        name="Restart Admin",
        email="restart@hiddengem.test",
        password_hash=hash_password("RestartSecret123!"),
        role=AdminRole.ADMIN.value,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()

    app_1 = create_app(settings_override=test_settings)
    app_1.dependency_overrides[get_db] = lambda: db_session
    with RestartTestClient(app_1) as c1:
        login_resp = c1.post(
            "/api/v1/admin/auth/login",
            json={"email": "restart@hiddengem.test", "password": "RestartSecret123!"},
        )
        assert login_resp.status_code == 200
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert c1.post("/api/v1/admin/auth/logout", headers=headers).status_code == 200

    # Simulate fresh process / app restart with a brand-new FastAPI app instance
    app_2 = create_app(settings_override=test_settings)
    app_2.dependency_overrides[get_db] = lambda: db_session
    with RestartTestClient(app_2) as c2:
        me_resp = c2.get("/api/v1/admin/auth/me", headers=headers)
        assert me_resp.status_code == 401


def test_inactive_admin_cannot_login(client: TestClient, db_session: Session) -> None:
    user = AdminUser(
        name="Inactive",
        email="inactive@hiddengem.test",
        password_hash=hash_password("Secret1234!"),
        role=AdminRole.ADMIN.value,
        is_active=False,
    )
    db_session.add(user)
    db_session.commit()

    resp = client.post(
        "/api/v1/admin/auth/login",
        json={"email": "inactive@hiddengem.test", "password": "Secret1234!"},
    )
    assert resp.status_code == 403


def test_unauthorized_admin_endpoints_rejected(client: TestClient) -> None:
    assert client.get("/api/v1/admin/categories").status_code == 401
    assert client.post("/api/v1/admin/categories", json={"name": "X", "slug": "x"}).status_code == 401


def test_manager_can_read_but_cannot_mutate(
    client: TestClient,
    manager_headers: dict[str, str],
) -> None:
    assert client.get("/api/v1/admin/categories", headers=manager_headers).status_code == 200
    resp = client.post(
        "/api/v1/admin/categories",
        headers=manager_headers,
        json={"name": "Blocked", "slug": "blocked"},
    )
    assert resp.status_code == 403
