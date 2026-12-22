"""Admin order listing, detail inspection, and concurrency-safe status workflow."""

import math
from datetime import date, datetime, time, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models import (
    AdminUser,
    Customer,
    Order,
    OrderStatus,
    OrderStatusHistory,
)
from app.schemas.admin_orders import (
    AdminCustomerSummary,
    AdminOrderDetailResponse,
    AdminOrderListItem,
    AdminOrderListResponse,
    AdminOrderStatusHistoryResponse,
    AdminOrderStatusUpdate,
)
from app.schemas.order import OrderItemResponse
from app.services.orders import mask_phone

ALLOWED_STATUS_TRANSITIONS: dict[str, set[str]] = {
    OrderStatus.PENDING.value: {OrderStatus.CONFIRMED.value, OrderStatus.CANCELLED.value},
    OrderStatus.CONFIRMED.value: {OrderStatus.PREPARING.value, OrderStatus.CANCELLED.value},
    OrderStatus.PREPARING.value: {OrderStatus.READY.value, OrderStatus.CANCELLED.value},
    OrderStatus.READY.value: {
        OrderStatus.OUT_FOR_DELIVERY.value,
        OrderStatus.DELIVERED.value,
        OrderStatus.CANCELLED.value,
    },
    OrderStatus.OUT_FOR_DELIVERY.value: {OrderStatus.DELIVERED.value, OrderStatus.CANCELLED.value},
    OrderStatus.DELIVERED.value: set(),
    OrderStatus.CANCELLED.value: set(),
}


def list_admin_orders(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    search: str | None = None,
    order_status: str | None = None,
    source: str | None = None,
    payment_method: str | None = None,
    payment_status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    sort: str = "newest",
) -> AdminOrderListResponse:
    """List orders with search, filters, sorting, and pagination."""
    stmt = select(Order).join(Customer, Order.customer_id == Customer.id)

    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Order.order_number.ilike(term),
                Customer.name.ilike(term),
                Customer.phone.ilike(term),
            )
        )
    if order_status:
        stmt = stmt.where(Order.status == order_status)
    if source:
        stmt = stmt.where(Order.source == source)
    if payment_method:
        stmt = stmt.where(Order.payment_method == payment_method)
    if payment_status:
        stmt = stmt.where(Order.payment_status == payment_status)
    if date_from:
        start_dt = datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        stmt = stmt.where(Order.created_at >= start_dt)
    if date_to:
        end_dt = datetime.combine(date_to, time.max, tzinfo=timezone.utc)
        stmt = stmt.where(Order.created_at <= end_dt)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 0

    order_col = Order.created_at.asc() if sort == "oldest" else Order.created_at.desc()
    id_col = Order.id.asc() if sort == "oldest" else Order.id.desc()
    offset = (page - 1) * page_size

    orders = db.scalars(
        stmt.options(joinedload(Order.customer), selectinload(Order.items))
        .order_by(order_col, id_col)
        .limit(page_size)
        .offset(offset)
    ).all()

    items = [
        AdminOrderListItem(
            order_number=o.order_number,
            status=o.status,
            source=o.source,
            payment_method=o.payment_method,
            payment_status=o.payment_status,
            subtotal=o.subtotal,
            delivery_fee=o.delivery_fee,
            total_amount=o.total_amount,
            delivery_distance_km=o.delivery_distance_km,
            customer_name=o.customer.name,
            customer_phone_masked=mask_phone(o.customer.phone),
            item_count=sum(i.quantity for i in o.items),
            items_summary=", ".join(f"{i.product_name_snapshot} × {i.quantity}" for i in o.items),
            created_at=o.created_at,
            updated_at=o.updated_at,
        )
        for o in orders
    ]

    return AdminOrderListResponse(
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        items=items,
    )


def get_admin_order_detail(db: Session, order_number: str) -> AdminOrderDetailResponse:
    """Return full order details, customer info, item snapshots, and status history."""
    order = db.scalar(
        select(Order)
        .where(Order.order_number == order_number)
        .options(
            joinedload(Order.customer),
            selectinload(Order.items),
            selectinload(Order.status_history),
        )
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")

    return AdminOrderDetailResponse(
        order_number=order.order_number,
        status=order.status,
        source=order.source,
        payment_method=order.payment_method,
        payment_status=order.payment_status,
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        total_amount=order.total_amount,
        delivery_address=order.delivery_address,
        latitude=order.latitude,
        longitude=order.longitude,
        delivery_distance_km=order.delivery_distance_km,
        customer_notes=order.customer_notes,
        customer=AdminCustomerSummary.model_validate(order.customer),
        items=[OrderItemResponse.model_validate(i) for i in order.items],
        status_history=[AdminOrderStatusHistoryResponse.model_validate(h) for h in order.status_history],
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


def update_admin_order_status(
    db: Session,
    order_number: str,
    payload: AdminOrderStatusUpdate,
    admin: AdminUser,
) -> AdminOrderDetailResponse:
    """Atomically validate and transition order status with row-level locking and audit trail."""
    order = db.scalar(
        select(Order)
        .where(Order.order_number == order_number)
        .with_for_update()
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")

    if payload.expected_status is not None and order.status != payload.expected_status:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Order status has already changed to '{order.status}'.",
        )

    current_status = order.status
    target_status = payload.status

    if current_status in (OrderStatus.DELIVERED.value, OrderStatus.CANCELLED.value):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Order in terminal status '{current_status}' cannot be modified.",
        )

    allowed = ALLOWED_STATUS_TRANSITIONS.get(current_status, set())
    if target_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid status transition from '{current_status}' to '{target_status}'.",
        )

    reason = (payload.reason or "").strip() or None
    if target_status == OrderStatus.CANCELLED.value and not reason:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A cancellation reason is required when cancelling an order.",
        )

    try:
        order.status = target_status
        history_entry = OrderStatusHistory(
            order_id=order.id,
            previous_status=current_status,
            new_status=target_status,
            changed_by_admin_id=admin.id,
            reason=reason,
        )
        db.add(history_entry)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return get_admin_order_detail(db, order_number)


def get_admin_order_history(db: Session, order_number: str) -> list[AdminOrderStatusHistoryResponse]:
    """Return immutable status history for an order."""
    order = db.scalar(
        select(Order)
        .where(Order.order_number == order_number)
        .options(selectinload(Order.status_history))
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    return [AdminOrderStatusHistoryResponse.model_validate(h) for h in order.status_history]
