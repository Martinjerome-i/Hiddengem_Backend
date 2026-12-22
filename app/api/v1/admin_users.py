"""Admin user management endpoints (no public registration)."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from typing import Literal

from app.api.deps import require_roles
from app.core.auth import hash_password
from app.db.session import get_db
from app.models import AdminRole, AdminUser
from app.schemas.admin import AdminUserResponse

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


@router.get("", response_model=list[AdminUserResponse], summary="List Admin Users")
def list_admin_users(
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> list[AdminUserResponse]:
    users = db.scalars(select(AdminUser).order_by(AdminUser.id.asc())).all()
    return [AdminUserResponse.model_validate(u) for u in users]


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
