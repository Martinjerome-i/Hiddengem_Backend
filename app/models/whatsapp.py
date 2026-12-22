"""PostgreSQL models for persistent WhatsApp conversation state and webhook deduplication."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, JSON, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin


class WhatsAppConversationState(StrEnum):
    """Supported states in the WhatsApp ordering state machine."""

    WELCOME = "welcome"
    CATEGORY_SELECTION = "category_selection"
    PRODUCT_SELECTION = "product_selection"
    QUANTITY_SELECTION = "quantity_selection"
    CART_REVIEW = "cart_review"
    CUSTOMER_DETAILS = "customer_details"
    LOCATION_REQUEST = "location_request"
    ORDER_CONFIRMATION = "order_confirmation"
    ORDER_COMPLETED = "order_completed"


class WhatsAppSession(TimestampMixin, Base):
    """Persistent WhatsApp customer conversation and cart state."""

    __tablename__ = "whatsapp_sessions"
    __table_args__ = (
        CheckConstraint(
            "current_state IN ('welcome', 'category_selection', 'product_selection', "
            "'quantity_selection', 'cart_review', 'customer_details', 'location_request', "
            "'order_confirmation', 'order_completed')",
            name="valid_whatsapp_state",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    phone_number: Mapped[str] = mapped_column(String(24), unique=True, index=True, nullable=False)
    current_state: Mapped[str] = mapped_column(
        String(32),
        default=WhatsAppConversationState.WELCOME.value,
        nullable=False,
    )
    selected_category_id: Mapped[int | None] = mapped_column(nullable=True)
    selected_product_id: Mapped[int | None] = mapped_column(nullable=True)
    cart_json: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        default=list,
        nullable=False,
    )
    customer_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    delivery_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    context_json: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        default=dict,
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)


class WhatsAppWebhookEvent(Base):
    """Deduplication log for incoming WhatsApp webhook events."""

    __tablename__ = "whatsapp_webhook_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    phone_number: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
