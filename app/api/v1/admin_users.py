"""Admin user management endpoints (no public registration)."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from typing import Literal

from app.api.deps import require_roles
from app.core.auth import hash_password
from app.db.session import get_db
from app.models import AdminRole, AdminUser
from app.schemas.admin import AdminUserResponse
from app.schemas.pagination import (
    DEFAULT_PAGE_SIZE,
    PaginatedResponse,
    compute_total_pages,
    validate_page_size,
)

router = APIRouter(prefix="/admin/users", tags=["admin-users"])

READ_ROLES = require_roles(AdminRole.SUPER_ADMIN, AdminRole.ADMIN)
SUPER_ADMIN_ONLY = require_roles(AdminRole.SUPER_ADMIN)


class AdminUserCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["super_admin", "admin", "manager"] = "admin"
    is_active: bool = True


class AdminUserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    role: Literal["super_admin", "admin", "manager"] | None = None
    is_active: bool | None = None


@router.get(
    "",
    response_model=list[AdminUserResponse] | PaginatedResponse[AdminUserResponse],
    summary="List Admin Users",
)
def list_admin_users(
    paginated: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE),
    search: str | None = Query(default=None),
    role: Literal["super_admin", "admin", "manager"] | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    sort: Literal["id_asc", "newest", "name_asc"] = Query(default="id_asc"),
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> list[AdminUserResponse] | PaginatedResponse[AdminUserResponse]:
    filters = []
    if role is not None:
        filters.append(AdminUser.role == role)
    if is_active is not None:
        filters.append(AdminUser.is_active.is_(is_active))
    if search and search.strip():
        q = f"%{search.strip()}%"
        filters.append(or_(AdminUser.name.ilike(q), AdminUser.email.ilike(q)))

    order_clauses = {
        "id_asc": (AdminUser.id.asc(),),
        "newest": (AdminUser.created_at.desc(), AdminUser.id.desc()),
        "name_asc": (AdminUser.name.asc(), AdminUser.id.asc()),
    }[sort]

    stmt = select(AdminUser).where(*filters).order_by(*order_clauses)
    if not paginated:
        users = db.scalars(stmt).all()
        return [AdminUserResponse.model_validate(u) for u in users]

    valid_size = validate_page_size(page_size)
    total = int(db.scalar(select(func.count(AdminUser.id)).where(*filters)) or 0)
    users = db.scalars(stmt.offset((page - 1) * valid_size).limit(valid_size)).all()
    return PaginatedResponse[AdminUserResponse](
        items=[AdminUserResponse.model_validate(u) for u in users],
        total=total,
        page=page,
        page_size=valid_size,
        total_pages=compute_total_pages(total, valid_size),
    )


@router.post("", response_model=AdminUserResponse, status_code=status.HTTP_201_CREATED, summary="Create Admin User")
def create_admin_user(
    payload: AdminUserCreate,
    _: AdminUser = Depends(SUPER_ADMIN_ONLY),
    db: Session = Depends(get_db),
) -> AdminUserResponse:
    user = AdminUser(
        name=payload.name.strip(),
        email=payload.email.strip().lower(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=payload.is_active,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Admin email already exists.") from exc
    db.refresh(user)
    return AdminUserResponse.model_validate(user)


@router.patch("/{user_id}", response_model=AdminUserResponse, summary="Update Admin User")
def update_admin_user(
    user_id: int,
    payload: AdminUserUpdate,
    current_admin: AdminUser = Depends(SUPER_ADMIN_ONLY),
    db: Session = Depends(get_db),
) -> AdminUserResponse:
    user = db.get(AdminUser, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Admin user not found.")

    updates = payload.model_dump(exclude_unset=True)
    if user.id == current_admin.id and updates.get("is_active") is False:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot deactivate your own account.")

    for key, val in updates.items():
        setattr(user, key, val)
    db.commit()
    db.refresh(user)
    return AdminUserResponse.model_validate(user)
