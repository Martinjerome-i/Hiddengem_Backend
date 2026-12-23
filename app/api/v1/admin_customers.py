"""Admin Customers directory and Audit Log endpoints."""

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import AdminRole, AdminUser, Customer, Order, OrderStatusHistory

router = APIRouter(prefix="/admin", tags=["admin-operations"])

READ_ROLES = require_roles(AdminRole.SUPER_ADMIN, AdminRole.ADMIN, AdminRole.MANAGER)
AUDIT_ROLES = require_roles(AdminRole.SUPER_ADMIN, AdminRole.ADMIN)


def _mask_phone(phone: str) -> str:
    cleaned = phone.strip()
    if len(cleaned) <= 4:
        return "****"
    return f"{cleaned[:3]}****{cleaned[-4:]}"


class AdminCustomerItem(BaseModel):
    id: int
    name: str
    phone_masked: str
    orders_count: int
    total_spent_inr: Decimal
    last_order_at: datetime | None
    created_at: datetime


class AdminCustomerListResponse(BaseModel):
    items: list[AdminCustomerItem]
    total: int
    page: int
    page_size: int


class AdminAuditLogItem(BaseModel):
    id: int
    order_number: str
    previous_status: str | None
    new_status: str
    changed_by_name: str | None
    changed_by_role: str | None
    reason: str | None
    created_at: datetime


class AdminAuditLogListResponse(BaseModel):
    items: list[AdminAuditLogItem]
    total: int
    page: int
    page_size: int


@router.get("/customers", response_model=AdminCustomerListResponse, summary="List Customers")
def admin_list_customers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None),
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> AdminCustomerListResponse:
    """List customers aggregated from PostgreSQL orders with masked phone numbers."""
    base_filter = []
    if search and search.strip():
        q = f"%{search.strip()}%"
        base_filter.append(or_(Customer.name.ilike(q), Customer.phone.ilike(q)))

    total = int(
        db.scalar(select(func.count(Customer.id)).where(*base_filter)) or 0
    )

    stmt = (
        select(
            Customer.id,
            Customer.name,
            Customer.phone,
            Customer.created_at,
            func.count(Order.id).label("orders_count"),
            func.coalesce(func.sum(Order.total_amount), Decimal("0.00")).label("total_spent_inr"),
            func.max(Order.created_at).label("last_order_at"),
        )
        .outerjoin(Order, Order.customer_id == Customer.id)
        .where(*base_filter)
        .group_by(Customer.id)
        .order_by(func.max(Order.created_at).desc().nulls_last(), Customer.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    rows = db.execute(stmt).all()
    items = [
        AdminCustomerItem(
            id=r.id,
            name=r.name,
            phone_masked=_mask_phone(r.phone),
            orders_count=int(r.orders_count),
            total_spent_inr=Decimal(r.total_spent_inr).quantize(Decimal("0.01")),
            last_order_at=r.last_order_at,
            created_at=r.created_at,
        )
        for r in rows
    ]

    return AdminCustomerListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/audit-logs", response_model=AdminAuditLogListResponse, summary="List Order Status Audit Logs")
def admin_list_audit_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    _: AdminUser = Depends(AUDIT_ROLES),
    db: Session = Depends(get_db),
) -> AdminAuditLogListResponse:
    """List immutable order status transition audit entries."""
    total = int(db.scalar(select(func.count(OrderStatusHistory.id))) or 0)

    stmt = (
        select(
            OrderStatusHistory.id,
            Order.order_number,
            OrderStatusHistory.previous_status,
            OrderStatusHistory.new_status,
            AdminUser.name.label("changed_by_name"),
            AdminUser.role.label("changed_by_role"),
            OrderStatusHistory.reason,
            OrderStatusHistory.created_at,
        )
        .join(Order, Order.id == OrderStatusHistory.order_id)
        .outerjoin(AdminUser, AdminUser.id == OrderStatusHistory.changed_by_admin_id)
        .order_by(OrderStatusHistory.created_at.desc(), OrderStatusHistory.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    rows = db.execute(stmt).all()
    items = [
        AdminAuditLogItem(
            id=r.id,
            order_number=r.order_number,
            previous_status=r.previous_status,
            new_status=r.new_status,
            changed_by_name=r.changed_by_name,
            changed_by_role=r.changed_by_role,
            reason=r.reason,
            created_at=r.created_at,
        )
        for r in rows
    ]

    return AdminAuditLogListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )
