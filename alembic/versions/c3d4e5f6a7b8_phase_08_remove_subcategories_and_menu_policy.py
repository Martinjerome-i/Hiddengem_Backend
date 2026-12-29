"""Remove subcategories and add business_settings.menu_availability_policy.

Revision ID: c3d4e5f6a7b8
Revises: a7b8c9d0e1f2
Create Date: 2026-12-29 11:45:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "a7b8c9d0e1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add configurable menu availability policy to business_settings (default: available_only / Mode B)
    op.add_column(
        "business_settings",
        sa.Column(
            "menu_availability_policy",
            sa.String(length=32),
            server_default="available_only",
            nullable=False,
        ),
    )

    # 2. Safely remove subcategory_id from products (preserves all product rows)
    op.drop_index("ix_products_subcategory_id", table_name="products", if_exists=True)
    op.execute("ALTER TABLE products DROP COLUMN IF EXISTS subcategory_id CASCADE")

    # 3. Drop obsolete subcategories table and its indexes
    op.drop_index("ix_subcategories_cat_active_order_id", table_name="subcategories", if_exists=True)
    op.drop_index("ix_subcategories_category_id", table_name="subcategories", if_exists=True)
    op.drop_index("ix_subcategories_display_order", table_name="subcategories", if_exists=True)
    op.drop_index("ix_subcategories_is_active", table_name="subcategories", if_exists=True)
    op.execute("DROP TABLE IF EXISTS subcategories CASCADE")


def downgrade() -> None:
    op.create_table(
        "subcategories",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("slug", sa.String(length=140), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("image_url", sa.String(length=500), nullable=True),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("category_id", "slug", name="uq_subcategory_category_slug"),
    )
    op.create_index("ix_subcategories_is_active", "subcategories", ["is_active"], unique=False)
    op.create_index("ix_subcategories_slug", "subcategories", ["slug"], unique=False)
    op.create_index("ix_subcategories_display_order", "subcategories", ["display_order"], unique=False)
    op.create_index("ix_subcategories_category_id", "subcategories", ["category_id"], unique=False)
    op.create_index(
        "ix_subcategories_cat_active_order_id",
        "subcategories",
        ["category_id", "is_active", "display_order", "id"],
        unique=False,
    )

    op.add_column("products", sa.Column("subcategory_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_products_subcategory_id_subcategories",
        "products",
        "subcategories",
        ["subcategory_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_products_subcategory_id", "products", ["subcategory_id"], unique=False)

    op.drop_column("business_settings", "menu_availability_policy")
