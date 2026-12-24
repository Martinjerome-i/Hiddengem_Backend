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


def test_one_time_super_admin_setup_creates_account_and_blocks_repeat(
    test_settings,
    db_session: Session,
) -> None:
    from fastapi.testclient import TestClient as SetupTestClient
    from sqlalchemy import func, select
    from app.api.v1.admin_auth import _setup_rate_limiter
    from app.db.session import get_db
    from app.main import create_app

    _setup_rate_limiter._hits.clear()

    # Disabled when SUPER_ADMIN_SETUP_SECRET is empty
    disabled_app = create_app(settings_override=test_settings)
    disabled_app.dependency_overrides[get_db] = lambda: db_session
    with SetupTestClient(disabled_app) as c:
        st = c.get("/api/v1/admin/auth/setup-status")
        assert st.status_code == 200
        assert st.json() == {"enabled": False, "completed": False}
        assert (
            c.post(
                "/api/v1/admin/auth/setup-super-admin",
                json={
                    "email": "owner@hiddengemcafe.com",
                    "password": "SetupPassword123!",
                    "name": "Owner",
                    "setup_secret": "test-setup-secret-min-16",
                },
            ).status_code
            == 404
        )

    enabled_settings = test_settings.model_copy(
        update={"SUPER_ADMIN_SETUP_SECRET": "test-setup-secret-min-16"}
    )
    app = create_app(settings_override=enabled_settings)
    app.dependency_overrides[get_db] = lambda: db_session
    with SetupTestClient(app) as c:
        assert c.get("/api/v1/admin/auth/setup-status").json() == {
            "enabled": True,
            "completed": False,
        }

        # Invalid setup secret -> 403
        assert (
            c.post(
                "/api/v1/admin/auth/setup-super-admin",
                json={
                    "email": "owner@hiddengemcafe.com",
                    "password": "SetupPassword123!",
                    "name": "Owner",
                    "setup_secret": "wrong-secret",
                },
            ).status_code
            == 403
        )

        # Non-designated email -> 400
        assert (
            c.post(
                "/api/v1/admin/auth/setup-super-admin",
                json={
                    "email": "other@hiddengemcafe.com",
                    "password": "SetupPassword123!",
                    "name": "Other",
                    "setup_secret": "test-setup-secret-min-16",
                },
            ).status_code
            == 400
        )

        # Valid one-time setup -> 200, creates super_admin, hashes password, no secrets leaked
        ok = c.post(
            "/api/v1/admin/auth/setup-super-admin",
            json={
                "email": "owner@hiddengemcafe.com",
                "password": "SetupPassword123!",
                "name": "Owner",
                "setup_secret": "test-setup-secret-min-16",
            },
        )
        assert ok.status_code == 200
        assert "password_hash" not in ok.text
        assert "SetupPassword123!" not in ok.text
        assert "test-setup-secret-min-16" not in ok.text
        assert ok.json()["user"]["email"] == "owner@hiddengemcafe.com"
        assert ok.json()["user"]["role"] == "super_admin"
        assert ok.json()["user"]["is_active"] is True

        # Setup status is now completed and repeat attempt returns 410 Gone
        assert c.get("/api/v1/admin/auth/setup-status").json() == {
            "enabled": False,
            "completed": True,
        }
        assert (
            c.post(
                "/api/v1/admin/auth/setup-super-admin",
                json={
                    "email": "owner@hiddengemcafe.com",
                    "password": "AnotherPassword123!",
                    "name": "Owner",
                    "setup_secret": "test-setup-secret-min-16",
                },
            ).status_code
            == 410
        )

        # Login with initialized password succeeds
        login = c.post(
            "/api/v1/admin/auth/login",
            json={"email": "owner@hiddengemcafe.com", "password": "SetupPassword123!"},
        )
        assert login.status_code == 200
        assert login.json()["user"]["role"] == "super_admin"
        assert (
            db_session.scalar(
                select(func.count(AdminUser.id)).where(
                    AdminUser.email == "owner@hiddengemcafe.com"
                )
            )
            == 1
        )


def test_one_time_super_admin_setup_updates_existing_without_duplicating(
    test_settings,
    db_session: Session,
) -> None:
    from fastapi.testclient import TestClient as SetupTestClient
    from sqlalchemy import func, select
    from app.api.v1.admin_auth import _setup_rate_limiter
    from app.db.session import get_db
    from app.main import create_app

    _setup_rate_limiter._hits.clear()

    existing_owner = AdminUser(
        name="Old Owner",
        email="owner@hiddengemcafe.com",
        password_hash=hash_password("OldLostPassword123!"),
        role=AdminRole.ADMIN.value,
        is_active=True,
    )
    other_user = AdminUser(
        name="Other Staff",
        email="staff@hiddengemcafe.com",
        password_hash=hash_password("StaffPassword123!"),
        role=AdminRole.MANAGER.value,
        is_active=True,
    )
    db_session.add_all([existing_owner, other_user])
    db_session.commit()

    enabled_settings = test_settings.model_copy(
        update={"SUPER_ADMIN_SETUP_SECRET": "test-setup-secret-min-16"}
    )
    app = create_app(settings_override=enabled_settings)
    app.dependency_overrides[get_db] = lambda: db_session
    with SetupTestClient(app) as c:
        old_owner_login = c.post(
            "/api/v1/admin/auth/login",
            json={"email": "owner@hiddengemcafe.com", "password": "OldLostPassword123!"},
        )
        assert old_owner_login.status_code == 200
        old_owner_headers = {"Authorization": f"Bearer {old_owner_login.json()['access_token']}"}
        assert c.get("/api/v1/admin/auth/me", headers=old_owner_headers).status_code == 200

        other_login = c.post(
            "/api/v1/admin/auth/login",
            json={"email": "staff@hiddengemcafe.com", "password": "StaffPassword123!"},
        )
        assert other_login.status_code == 200
        other_headers = {"Authorization": f"Bearer {other_login.json()['access_token']}"}
        assert c.get("/api/v1/admin/auth/me", headers=other_headers).status_code == 200

        resp = c.post(
            "/api/v1/admin/auth/setup-super-admin",
            json={
                "email": "owner@hiddengemcafe.com",
                "password": "ResetPassword123!",
                "name": "Owner",
                "setup_secret": "test-setup-secret-min-16",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["user"]["id"] == existing_owner.id
        assert resp.json()["user"]["role"] == "super_admin"
        assert resp.json()["user"]["is_active"] is True

        # Previously issued Super Admin token is immediately revoked (401)
        assert c.get("/api/v1/admin/auth/me", headers=old_owner_headers).status_code == 401
        # Other admin user's active session remains valid (200)
        assert c.get("/api/v1/admin/auth/me", headers=other_headers).status_code == 200

        # No duplicate created and other user untouched
        assert (
            db_session.scalar(
                select(func.count(AdminUser.id)).where(
                    AdminUser.email == "owner@hiddengemcafe.com"
                )
            )
            == 1
        )
        db_session.refresh(other_user)
        assert other_user.role == "manager"

        # New password works, old password fails
        assert (
            c.post(
                "/api/v1/admin/auth/login",
                json={"email": "owner@hiddengemcafe.com", "password": "OldLostPassword123!"},
            ).status_code
            == 401
        )
        new_login = c.post(
            "/api/v1/admin/auth/login",
            json={"email": "owner@hiddengemcafe.com", "password": "ResetPassword123!"},
        )
        assert new_login.status_code == 200
        new_headers = {"Authorization": f"Bearer {new_login.json()['access_token']}"}
        assert c.get("/api/v1/admin/auth/me", headers=new_headers).status_code == 200
