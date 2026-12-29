"""ORM models for dual-provider product image assets, durable backup jobs, and quota status."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.product import Product


class ProductImageAsset(TimestampMixin, Base):
    """Tracks primary (Cloudinary) and backup (GitHub LFS) state for an uploaded image."""

    __tablename__ = "product_image_assets"
    __table_args__ = (
        Index("ix_product_image_assets_product_current", "product_id", "is_current"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    image_uuid: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    image_checksum: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    active_image_provider: Mapped[str] = mapped_column(
        String(32), default="cloudinary", nullable=False
    )
    cloudinary_status: Mapped[str] = mapped_column(
        String(32), default="SKIPPED", nullable=False
    )
    cloudinary_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cloudinary_public_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    backup_status: Mapped[str] = mapped_column(
        String(32), default="PENDING", nullable=False
    )
    github_backup_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    github_asset_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    last_backup_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    product: Mapped["Product | None"] = relationship()
    backup_jobs: Mapped[list["ImageBackupJob"]] = relationship(
        back_populates="asset",
        cascade="all, delete-orphan",
    )


class ImageBackupJob(TimestampMixin, Base):
    """Durable PostgreSQL queue for GitHub LFS image backup and verification."""

    __tablename__ = "image_backup_jobs"
    __table_args__ = (
        Index("ix_image_backup_jobs_status_retry", "status", "next_retry_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    asset_id: Mapped[int] = mapped_column(
        ForeignKey("product_image_assets.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    locked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    asset: Mapped["ProductImageAsset"] = relationship(back_populates="backup_jobs")


class StorageProviderStatus(TimestampMixin, Base):
    """Cached usage & health snapshot for primary object storage (Cloudinary)."""

    __tablename__ = "storage_provider_status"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    usage_percent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    storage_used_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    bandwidth_used_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    transformations_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    credits_used: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    credits_limit: Mapped[float] = mapped_column(Float, default=25.0, nullable=False)
    is_healthy: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
