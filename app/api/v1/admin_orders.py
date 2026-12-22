"""Admin Order Management and Status Workflow endpoints."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import AdminRole, AdminUser
from app.schemas.admin_orders import (
    AdminOrderDetailResponse,
    AdminOrderListResponse,
    AdminOrderStatusHistoryResponse,
    AdminOrderStatusUpdate,
)
from app.services.admin_orders import (
    get_admin_order_detail,
    get_admin_order_history,
    list_admin_orders,
    update_admin_order_status,
)

router = APIRouter(prefix="/admin/orders", tags=["admin-orders"])

READ_ROLES = require_roles(AdminRole.SUPER_ADMIN, AdminRole.ADMIN, AdminRole.MANAGER)
WRITE_ROLES = require_roles(AdminRole.SUPER_ADMIN, AdminRole.ADMIN)


@router.get("", response_model=AdminOrderListResponse, summary="List Admin Orders")
def admin_list_orders(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None),
    status: str | None = Query(default=None),
    source: str | None = Query(default=None),
    payment_method: str | None = Query(default=None),
    payment_status: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    sort: Literal["newest", "oldest"] = Query(default="newest"),
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> AdminOrderListResponse:
    """List orders with search, filters, sorting, and pagination."""
    return list_admin_orders(
        db,
        page=page,
        page_size=page_size,
        search=search,
        order_status=status,
        source=source,
        payment_method=payment_method,
        payment_status=payment_status,
        date_from=date_from,
        date_to=date_to,
        sort=sort,
    )


@router.get("/{order_number}", response_model=AdminOrderDetailResponse, summary="Get Admin Order Detail")
def admin_get_order_detail(
    order_number: str,
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> AdminOrderDetailResponse:
    """Return full order details, customer info, item snapshots, and status history."""
    return get_admin_order_detail(db, order_number)


@router.patch(
    "/{order_number}/status",
    response_model=AdminOrderDetailResponse,
    summary="Update Order Status",
)
def admin_update_order_status(
    order_number: str,
    payload: AdminOrderStatusUpdate,
    admin: AdminUser = Depends(WRITE_ROLES),
    db: Session = Depends(get_db),
) -> AdminOrderDetailResponse:
    """Transition an order's status and record an immutable history entry."""
    return update_admin_order_status(db, order_number, payload, admin)


@router.get(
    "/{order_number}/history",
    response_model=list[AdminOrderStatusHistoryResponse],
    summary="Get Order Status History",
)
def admin_get_order_history(
    order_number: str,
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> list[AdminOrderStatusHistoryResponse]:
    """Return the complete immutable status history for an order."""
    return get_admin_order_history(db, order_number)
