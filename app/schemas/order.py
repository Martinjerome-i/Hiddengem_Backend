"""Pydantic v2 schemas for customer COD ordering and secure order lookup."""

import re
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class OrderItemCreate(BaseModel):
    """Line item requested by customer. Rejects client-supplied prices."""

    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(gt=0)
    quantity: int = Field(ge=1, le=50)


class OrderCreate(BaseModel):
    """Website COD order checkout payload."""

    model_config = ConfigDict(extra="forbid")

    customer_name: str = Field(min_length=2, max_length=120)
    customer_phone: str = Field(min_length=10, max_length=24)
    delivery_address: str = Field(min_length=5, max_length=500)
    latitude: Decimal = Field(ge=Decimal("-90"), le=Decimal("90"))
    longitude: Decimal = Field(ge=Decimal("-180"), le=Decimal("180"))
    items: list[OrderItemCreate] = Field(min_length=1, max_length=50)
    customer_notes: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("customer_name", "delivery_address")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("customer_phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        cleaned = re.sub(r"[\s\-()]+", "", value.strip())
        if not re.fullmatch(r"^\+?\d{10,15}$", cleaned):
            raise ValueError("Phone number must contain 10 to 15 digits (optional leading '+').")
        return cleaned


class OrderItemResponse(BaseModel):
    """Order line item snapshot."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int | None
    product_name_snapshot: str
    unit_price_snapshot: Decimal
    quantity: int
    line_total: Decimal


class OrderCreateResponse(BaseModel):
    """Checkout response returning one-time lookup token."""

    order_number: str
    status: str
    source: str
    payment_method: Literal["cod"]
    payment_status: str
    currency: str = "INR"
    subtotal: Decimal
    delivery_fee: Decimal
    total_amount: Decimal
    delivery_distance_km: Decimal
    items: list[OrderItemResponse]
    lookup_token: str | None = None
    idempotent_replay: bool = False
    created_at: datetime


class OrderLookupResponse(BaseModel):
    """Public-safe order status response requiring valid lookup token."""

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
    items: list[OrderItemResponse]
    created_at: datetime
