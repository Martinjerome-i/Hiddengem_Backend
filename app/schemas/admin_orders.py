"""Pydantic v2 schemas for Admin Order Management and Status Workflow."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.order import OrderItemResponse


class AdminCustomerSummary(BaseModel):
    """Full customer details exposed only on single-order admin detail view."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    phone: str


class AdminOrderStatusHistoryResponse(BaseModel):
    """Immutable status transition record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    previous_status: str | None
    new_status: str
    changed_by_admin_id: int | None
    reason: str | None
    created_at: datetime


class AdminOrderListItem(BaseModel):
    """Privacy-safe order summary for admin list views (excludes full address and tokens)."""

    order_number: str
    status: str
    source: str
    payment_method: str
    payment_status: str
    currency: str = "INR"
    subtotal: Decimal
    delivery_fee: Decimal
    total_amount: Decimal
    delivery_distance_km: Decimal
    customer_name: str
    customer_phone_masked: str
    item_count: int
    items_summary: str
    created_at: datetime
    updated_at: datetime


class AdminOrderListResponse(BaseModel):
    """Paginated admin order list response."""

    total: int
    page: int
    page_size: int
    total_pages: int
    items: list[AdminOrderListItem]


class AdminOrderDetailResponse(BaseModel):
    """Complete admin order view including customer contact, address, snapshots, and history."""

    order_number: str
    status: str
    source: str
    payment_method: str
    payment_status: str
    currency: str = "INR"
    subtotal: Decimal
    delivery_fee: Decimal
    total_amount: Decimal
    delivery_address: str
    latitude: Decimal
    longitude: Decimal
    delivery_distance_km: Decimal
    customer_notes: str | None
    customer: AdminCustomerSummary
    items: list[OrderItemResponse]
    status_history: list[AdminOrderStatusHistoryResponse]
    created_at: datetime
    updated_at: datetime


class AdminOrderStatusUpdate(BaseModel):
    """Status transition payload with optional optimistic concurrency check."""

    status: Literal[
        "pending",
        "confirmed",
        "preparing",
        "ready",
        "out_for_delivery",
        "delivered",
        "cancelled",
    ]
    reason: str | None = Field(default=None, max_length=500)
    expected_status: Literal[
        "pending",
        "confirmed",
        "preparing",
        "ready",
        "out_for_delivery",
        "delivered",
        "cancelled",
    ] | None = None
