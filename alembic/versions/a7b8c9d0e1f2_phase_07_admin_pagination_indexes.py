"""phase_07_admin_pagination_indexes

Revision ID: a7b8c9d0e1f2
Revises: f1a2b3c4d5e6
Create Date: 2026-12-24 11:20:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'a7b8c9d0e1f2'
down_revision: Union[str, Sequence[str], None] = 'f1a2b3c4d5e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema with composite pagination indexes."""
    op.create_index('ix_categories_active_order_id', 'categories', ['is_active', 'display_order', 'id'], unique=False)
    op.create_index('ix_subcategories_cat_active_order_id', 'subcategories', ['category_id', 'is_active', 'display_order', 'id'], unique=False)
    op.create_index('ix_products_cat_active_order_id', 'products', ['category_id', 'is_active', 'display_order', 'id'], unique=False)
    op.create_index('ix_admin_users_role_active_id', 'admin_users', ['role', 'is_active', 'id'], unique=False)
    op.create_index('ix_order_status_history_created_id', 'order_status_history', ['created_at', 'id'], unique=False)


def downgrade() -> None:
    """Drop composite pagination indexes."""
    op.drop_index('ix_order_status_history_created_id', table_name='order_status_history')
    op.drop_index('ix_admin_users_role_active_id', table_name='admin_users')
    op.drop_index('ix_products_cat_active_order_id', table_name='products')
    op.drop_index('ix_subcategories_cat_active_order_id', table_name='subcategories')
    op.drop_index('ix_categories_active_order_id', table_name='categories')
