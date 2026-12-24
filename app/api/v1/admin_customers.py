"""Admin Customers directory and Audit Log endpoints."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import AdminRole, AdminUser, Customer, Order, OrderStatusHistory
from app.schemas.pagination import DEFAULT_PAGE_SIZE, compute_total_pages, validate_page_size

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
    total_pages: int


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
    total_pages: int


@router.get("/customers", response_model=AdminCustomerListResponse, summary="List Customers")
def admin_list_customers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE),
    search: str | None = Query(default=None),
    sort: Literal["recent", "name_asc", "most_orders", "highest_spent"] = Query(default="recent"),
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> AdminCustomerListResponse:
    """List customers aggregated from PostgreSQL orders with masked phone numbers."""
    valid_size = validate_page_size(page_size)
    base_filter = []
    if search and search.strip():
        q = f"%{search.strip()}%"
        base_filter.append(or_(Customer.name.ilike(q), Customer.phone.ilike(q)))

    total = int(
        db.scalar(select(func.count(Customer.id)).where(*base_filter)) or 0
    )

    orders_count_col = func.count(Order.id).label("orders_count")
    total_spent_col = func.coalesce(func.sum(Order.total_amount), Decimal("0.00")).label("total_spent_inr")
    last_order_col = func.max(Order.created_at).label("last_order_at")

    order_clauses = {
        "recent": (last_order_col.desc().nulls_last(), Customer.id.desc()),
        "name_asc": (Customer.name.asc(), Customer.id.asc()),
        "most_orders": (orders_count_col.desc(), Customer.id.desc()),
        "highest_spent": (total_spent_col.desc(), Customer.id.desc()),
    }[sort]

    stmt = (
        select(
            Customer.id,
            Customer.name,
            Customer.phone,
            Customer.created_at,
            orders_count_col,
            total_spent_col,
            last_order_col,
        )
        .outerjoin(Order, Order.customer_id == Customer.id)
        .where(*base_filter)
        .group_by(Customer.id)
        .order_by(*order_clauses)
        .offset((page - 1) * valid_size)
        .limit(valid_size)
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
        page_size=valid_size,
        total_pages=compute_total_pages(total, valid_size),
    )


@router.get("/audit-logs", response_model=AdminAuditLogListResponse, summary="List Order Status Audit Logs")
def admin_list_audit_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE),
    search: str | None = Query(default=None),
    new_status: str | None = Query(default=None),
    sort: Literal["newest", "oldest"] = Query(default="newest"),
    _: AdminUser = Depends(AUDIT_ROLES),
    db: Session = Depends(get_db),
) -> AdminAuditLogListResponse:
    """List immutable order status transition audit entries."""
    valid_size = validate_page_size(page_size)
    filters = []
    if new_status and new_status.strip():
        filters.append(OrderStatusHistory.new_status == new_status.strip())
    if search and search.strip():
        q = f"%{search.strip()}%"
        filters.append(
            or_(
                Order.order_number.ilike(q),
                OrderStatusHistory.reason.ilike(q),
                AdminUser.name.ilike(q),
            )
        )

    total = int(
        db.scalar(
            select(func.count(OrderStatusHistory.id))
            .select_from(OrderStatusHistory)
            .join(Order, Order.id == OrderStatusHistory.order_id)
            .outerjoin(AdminUser, AdminUser.id == OrderStatusHistory.changed_by_admin_id)
            .where(*filters)
        )
        or 0
    )

    order_clauses = (
        (OrderStatusHistory.created_at.desc(), OrderStatusHistory.id.desc())
        if sort == "newest"
        else (OrderStatusHistory.created_at.asc(), OrderStatusHistory.id.asc())
    )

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
        .where(*filters)
        .order_by(*order_clauses)
        .offset((page - 1) * valid_size)
        .limit(valid_size)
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
        page_size=valid_size,
        total_pages=compute_total_pages(total, valid_size),
    )
