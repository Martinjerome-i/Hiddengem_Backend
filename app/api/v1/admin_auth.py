"""Admin authentication endpoints."""

from datetime import datetime, timezone
import hmac

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.core.auth import create_access_token, hash_password, verify_password
from app.core.config import Settings
from app.core.rate_limit import SlidingWindowRateLimiter
from app.db.session import get_db
from app.models.admin_user import AdminRole, AdminUser
from app.models.revoked_token import RevokedToken
from app.models.setup_state import SystemSetup
from app.schemas.admin import (
    AdminLoginRequest,
    AdminTokenResponse,
    AdminUserResponse,
    SuperAdminSetupRequest,
    SuperAdminSetupResponse,
    SuperAdminSetupStatusResponse,
)

router = APIRouter(prefix="/admin/auth", tags=["admin-auth"])

DESIGNATED_SUPER_ADMIN_EMAIL = "owner@hiddengemcafe.com"
SETUP_KEY = "super_admin_bootstrap"
_setup_rate_limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=60)


@router.post("/login", response_model=AdminTokenResponse, summary="Admin Login")
def admin_login(
    payload: AdminLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AdminTokenResponse:
    """Authenticate an active admin user and issue a signed JWT."""
    user = db.scalar(select(AdminUser).where(AdminUser.email == payload.email.lower()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin account is inactive.",
        )

    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)

    settings: Settings = request.app.state.settings
    token, expires_in = create_access_token(
        subject=str(user.id),
        role=user.role,
        secret_key=settings.SECRET_KEY,
        token_version=user.token_version,
    )
    response.set_cookie(
        key="hg_admin_token",
        value=token,
        max_age=expires_in,
        httponly=True,
        secure=settings.APP_ENV == "production",
        samesite="lax",
        path="/",
    )
    return AdminTokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=AdminUserResponse.model_validate(user),
    )


@router.post("/logout", status_code=status.HTTP_200_OK, summary="Admin Logout")
def admin_logout(
    request: Request,
    response: Response,
    _: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Persistently revoke the current JWT token in PostgreSQL."""
    token_payload = getattr(request.state, "token_payload", {})
    jti = token_payload.get("jti")
    exp = int(token_payload.get("exp", 0))
    if jti and exp:
        now = datetime.now(timezone.utc)
        db.execute(delete(RevokedToken).where(RevokedToken.expires_at <= now))
        if db.scalar(select(RevokedToken.id).where(RevokedToken.jti == jti)) is None:
            db.add(RevokedToken(jti=jti, expires_at=datetime.fromtimestamp(exp, tz=timezone.utc)))
        db.commit()
    response.delete_cookie(key="hg_admin_token", path="/")
    return {"status": "logged_out"}


@router.get("/me", response_model=AdminUserResponse, summary="Current Admin Profile")
def admin_me(current_admin: AdminUser = Depends(get_current_admin)) -> AdminUserResponse:
    """Return the authenticated admin user's profile."""
    return AdminUserResponse.model_validate(current_admin)


@router.get(
    "/setup-status",
    response_model=SuperAdminSetupStatusResponse,
    summary="One-Time Super Admin Setup Availability",
)
def super_admin_setup_status(
    request: Request,
    db: Session = Depends(get_db),
) -> SuperAdminSetupStatusResponse:
    """Report whether one-time Super Admin setup is enabled and not yet completed."""
    settings: Settings = request.app.state.settings
    completed = db.get(SystemSetup, SETUP_KEY) is not None
    enabled = bool(settings.SUPER_ADMIN_SETUP_SECRET) and not completed
    return SuperAdminSetupStatusResponse(enabled=enabled, completed=completed)


@router.post(
    "/setup-super-admin",
    response_model=SuperAdminSetupResponse,
    summary="One-Time Protected Super Admin Setup",
)
def setup_super_admin(
    payload: SuperAdminSetupRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> SuperAdminSetupResponse:
    """Initialize or reset the designated Super Admin account once using SUPER_ADMIN_SETUP_SECRET."""
    client_ip = request.client.host if request.client else "unknown"
    _setup_rate_limiter.check(f"setup:{client_ip}")

    settings: Settings = request.app.state.settings
    configured_secret = settings.SUPER_ADMIN_SETUP_SECRET
    if not configured_secret:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Super Admin setup is not enabled.",
        )

    if db.get(SystemSetup, SETUP_KEY) is not None:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="One-time Super Admin setup has already been completed.",
        )

    if not hmac.compare_digest(payload.setup_secret, configured_secret):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid setup authorization secret.",
        )

    target_email = payload.email.strip().lower()
    if target_email != DESIGNATED_SUPER_ADMIN_EMAIL:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Setup is restricted to the designated Super Admin account.",
        )

    password_hash = hash_password(payload.password)
    clean_name = payload.name.strip() or "Owner"

    user = db.scalar(select(AdminUser).where(AdminUser.email == DESIGNATED_SUPER_ADMIN_EMAIL))
    if user is not None:
        user.password_hash = password_hash
        user.role = AdminRole.SUPER_ADMIN.value
        user.is_active = True
        user.name = clean_name
        user.token_version += 1
    else:
        user = AdminUser(
            name=clean_name,
            email=DESIGNATED_SUPER_ADMIN_EMAIL,
            password_hash=password_hash,
            role=AdminRole.SUPER_ADMIN.value,
            is_active=True,
        )
        db.add(user)

    db.add(SystemSetup(key=SETUP_KEY))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="One-time Super Admin setup has already been completed.",
        ) from exc

    db.refresh(user)
    return SuperAdminSetupResponse(user=AdminUserResponse.model_validate(user))
