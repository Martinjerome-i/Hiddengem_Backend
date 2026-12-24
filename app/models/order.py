"""Customer, Order, and OrderItem ORM models for COD and future WhatsApp ordering."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Sequence,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.product import Product


class OrderSource(StrEnum):
    """Supported order origination channels."""

    WEBSITE = "website"
    WHATSAPP = "whatsapp"


class OrderStatus(StrEnum):
    """Order lifecycle states."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    PREPARING = "preparing"
    READY = "ready"
    OUT_FOR_DELIVERY = "out_for_delivery"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class PaymentMethod(StrEnum):
    """Supported payment methods (COD initially)."""

    COD = "cod"


class PaymentStatus(StrEnum):
    """Payment lifecycle states."""

    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"
    REFUNDED = "refunded"


order_number_seq = Sequence("order_number_seq", start=1, increment=1, metadata=Base.metadata)


class Customer(TimestampMixin, Base):
    """Customer contact record identified by normalized phone number."""

    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(24), unique=True, index=True, nullable=False)

    orders: Mapped[list["Order"]] = relationship(back_populates="customer")


class Order(TimestampMixin, Base):
    """Customer order with immutable pricing totals and delivery snapshot."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("source IN ('website', 'whatsapp')", name="valid_order_source"),
        CheckConstraint(
            "status IN ('pending', 'confirmed', 'preparing', 'ready', 'out_for_delivery', 'delivered', 'cancelled')",
            name="valid_order_status",
        ),
        CheckConstraint("payment_method IN ('cod')", name="valid_payment_method"),
        CheckConstraint(
            "payment_status IN ('pending', 'paid', 'failed', 'refunded')",
            name="valid_payment_status",
        ),
        CheckConstraint("subtotal >= 0", name="non_negative_subtotal"),
        CheckConstraint("delivery_fee >= 0", name="non_negative_delivery_fee"),
        CheckConstraint("total_amount >= 0", name="non_negative_total_amount"),
        CheckConstraint("delivery_distance_km >= 0", name="non_negative_distance"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_number: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    source: Mapped[str] = mapped_column(
        String(24),
        default=OrderSource.WEBSITE.value,
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        default=OrderStatus.PENDING.value,
        index=True,
        nullable=False,
    )
    payment_method: Mapped[str] = mapped_column(
        String(24),
        default=PaymentMethod.COD.value,
        nullable=False,
    )
    payment_status: Mapped[str] = mapped_column(
        String(24),
        default=PaymentStatus.PENDING.value,
        nullable=False,
    )
    subtotal: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    delivery_address: Mapped[str] = mapped_column(Text, nullable=False)
    latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    delivery_distance_km: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    customer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, index=True, nullable=True)
    lookup_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    customer: Mapped["Customer"] = relationship(back_populates="orders")
    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
        order_by="OrderItem.id",
    )
    status_history: Mapped[list["OrderStatusHistory"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
        order_by="OrderStatusHistory.created_at, OrderStatusHistory.id",
    )


class OrderStatusHistory(Base):
    """Immutable audit trail of order status transitions."""

    __tablename__ = "order_status_history"
    __table_args__ = (
        CheckConstraint(
            "previous_status IS NULL OR previous_status IN ('pending', 'confirmed', 'preparing', 'ready', 'out_for_delivery', 'delivered', 'cancelled')",
            name="valid_prev_order_status",
        ),
        CheckConstraint(
            "new_status IN ('pending', 'confirmed', 'preparing', 'ready', 'out_for_delivery', 'delivered', 'cancelled')",
            name="valid_new_order_status",
        ),
        Index("ix_order_status_history_created_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    previous_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    changed_by_admin_id: Mapped[int | None] = mapped_column(
        ForeignKey("admin_users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    order: Mapped["Order"] = relationship(back_populates="status_history")


class OrderItem(Base):
    """Historical line item preserving product name and unit price at purchase time."""

    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("unit_price_snapshot >= 0", name="non_negative_unit_price"),
        CheckConstraint("quantity > 0", name="positive_quantity"),
        CheckConstraint("line_total >= 0", name="non_negative_line_total"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    product_name_snapshot: Mapped[str] = mapped_column(String(160), nullable=False)
    unit_price_snapshot: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    order: Mapped["Order"] = relationship(back_populates="items")
    product: Mapped["Product | None"] = relationship()
