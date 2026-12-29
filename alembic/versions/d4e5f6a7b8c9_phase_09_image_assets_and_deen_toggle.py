"""Add product_image_assets, image_backup_jobs, storage_provider_status, and product_image_upload_enabled.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-29 12:45:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "business_settings",
        sa.Column(
            "product_image_upload_enabled",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )

    op.create_table(
        "product_image_assets",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("image_uuid", sa.String(length=64), nullable=False),
        sa.Column("image_checksum", sa.String(length=64), nullable=False),
        sa.Column("active_image_provider", sa.String(length=32), nullable=False),
        sa.Column("cloudinary_status", sa.String(length=32), nullable=False),
        sa.Column("cloudinary_url", sa.String(length=500), nullable=True),
        sa.Column("cloudinary_public_id", sa.String(length=255), nullable=True),
        sa.Column("backup_status", sa.String(length=32), nullable=False),
        sa.Column("github_backup_url", sa.String(length=500), nullable=True),
        sa.Column("github_asset_path", sa.String(length=500), nullable=True),
        sa.Column("last_backup_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_product_image_assets_image_uuid", "product_image_assets", ["image_uuid"], unique=True)
    op.create_index("ix_product_image_assets_image_checksum", "product_image_assets", ["image_checksum"], unique=False)
    op.create_index("ix_product_image_assets_product_id", "product_image_assets", ["product_id"], unique=False)
    op.create_index(
        "ix_product_image_assets_product_current",
        "product_image_assets",
        ["product_id", "is_current"],
        unique=False,
    )

    op.create_table(
        "image_backup_jobs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("asset_id", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["asset_id"], ["product_image_assets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index("ix_image_backup_jobs_asset_id", "image_backup_jobs", ["asset_id"], unique=False)
    op.create_index("ix_image_backup_jobs_status_retry", "image_backup_jobs", ["status", "next_retry_at"], unique=False)

    op.create_table(
        "storage_provider_status",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("usage_percent", sa.Float(), nullable=False),
        sa.Column("storage_used_bytes", sa.BigInteger(), nullable=False),
        sa.Column("bandwidth_used_bytes", sa.BigInteger(), nullable=False),
        sa.Column("transformations_count", sa.BigInteger(), nullable=False),
        sa.Column("credits_used", sa.Float(), nullable=False),
        sa.Column("credits_limit", sa.Float(), nullable=False),
        sa.Column("is_healthy", sa.Boolean(), nullable=False),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider"),
    )


def downgrade() -> None:
    op.drop_table("storage_provider_status")
    op.drop_index("ix_image_backup_jobs_status_retry", table_name="image_backup_jobs")
    op.drop_index("ix_image_backup_jobs_asset_id", table_name="image_backup_jobs")
    op.drop_table("image_backup_jobs")
    op.drop_index("ix_product_image_assets_product_current", table_name="product_image_assets")
    op.drop_index("ix_product_image_assets_product_id", table_name="product_image_assets")
    op.drop_index("ix_product_image_assets_image_checksum", table_name="product_image_assets")
    op.drop_index("ix_product_image_assets_image_uuid", table_name="product_image_assets")
    op.drop_table("product_image_assets")
    op.drop_column("business_settings", "product_image_upload_enabled")
