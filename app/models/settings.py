"""Business and delivery configuration ORM models."""

from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Numeric, String, Time
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin


class BusinessSettings(TimestampMixin, Base):
    """Singleton-style business profile and operating hours."""

    __tablename__ = "business_settings"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    shop_name: Mapped[str] = mapped_column(String(160), default="Hidden Gem Cafe", nullable=False)
    contact_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    whatsapp_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    opening_time: Mapped[str] = mapped_column(String(16), default="11:00", nullable=False)
    closing_time: Mapped[str] = mapped_column(String(16), default="22:00", nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata", nullable=False)
    shop_latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), default=Decimal("10.658900"), nullable=False)
    shop_longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), default=Decimal("77.008200"), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="INR", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    menu_availability_policy: Mapped[str] = mapped_column(
        String(32), default="available_only", nullable=False
    )
    product_image_upload_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )


class DeliverySettings(TimestampMixin, Base):
    """Configurable delivery radius, fee, and distance calculation settings."""

    __tablename__ = "delivery_settings"
    __table_args__ = (
        CheckConstraint("max_delivery_radius_km > 0", name="positive_delivery_radius"),
        CheckConstraint("delivery_fee >= 0", name="non_negative_delivery_fee"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    shop_latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), default=Decimal("10.658900"), nullable=False)
    shop_longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), default=Decimal("77.008200"), nullable=False)
    max_delivery_radius_km: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal("3.00"), nullable=False)
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    is_delivery_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    distance_calculation_method: Mapped[str] = mapped_column(String(32), default="straight_line", nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="INR", nullable=False)
