"""FastAPI authentication and role-based authorization dependencies."""

from collections.abc import Callable
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import decode_access_token
from app.core.config import Settings
from app.db.session import get_db
from app.models.admin_user import AdminRole, AdminUser
from app.models.revoked_token import RevokedToken

bearer_scheme = HTTPBearer(auto_error=False)


def _verify_cookie_csrf(request: Request, settings: Settings) -> None:
    """Enforce Origin/Referer validation on cookie-authenticated state-changing requests."""
    if request.method.upper() not in {"POST", "PUT", "PATCH", "DELETE"}:
        return

    origin = request.headers.get("origin")
    referer = request.headers.get("referer")
    candidate = origin
    if not candidate and referer:
        parsed = urlparse(referer)
        if parsed.scheme and parsed.netloc:
            candidate = f"{parsed.scheme}://{parsed.netloc}"

    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed: missing Origin or Referer header.",
        )

    allowed = {o.rstrip("/") for o in settings.CORS_ALLOWED_ORIGINS}
    if candidate.rstrip("/") not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed: untrusted request origin.",
        )


def get_current_admin(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> AdminUser:
    """Authenticate Bearer JWT (or HttpOnly admin cookie) and return the active AdminUser."""
    settings: Settings = request.app.state.settings
    raw_token: str | None = None
    used_cookie = False
    if credentials is not None and credentials.scheme.lower() == "bearer":
        raw_token = credentials.credentials
    else:
        cookie_token = request.cookies.get("hg_admin_token")
        if cookie_token:
            raw_token = cookie_token
            used_cookie = True

    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    if used_cookie:
        _verify_cookie_csrf(request, settings)

    try:
        payload = decode_access_token(raw_token, settings.SECRET_KEY)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        ) from exc

    jti = payload.get("jti", "")
    if jti and db.scalar(select(RevokedToken.id).where(RevokedToken.jti == jti)) is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has been revoked.",
        )

    try:
        admin_id = int(payload["sub"])
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token subject.",
        ) from exc

    admin = db.get(AdminUser, admin_id)
    if admin is None or not admin.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is inactive or not found.",
        )

    try:
        token_tv = int(payload.get("tv", 1))
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token version.",
        ) from exc

    if token_tv != admin.token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication session has been revoked.",
        )

    request.state.token_payload = payload
    return admin


def require_roles(*allowed_roles: AdminRole | str) -> Callable[[AdminUser], AdminUser]:
    """Return a dependency that enforces role-based access control."""
    allowed = {r.value if isinstance(r, AdminRole) else r for r in allowed_roles}

    def _check_role(current_admin: AdminUser = Depends(get_current_admin)) -> AdminUser:
        if current_admin.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this action.",
            )
        return current_admin

    return _check_role
