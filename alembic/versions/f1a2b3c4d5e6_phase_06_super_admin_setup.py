"""phase_06_super_admin_setup

Revision ID: f1a2b3c4d5e6
Revises: ed468bc5abce
Create Date: 2026-12-23 14:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f1a2b3c4d5e6'
down_revision: Union[str, Sequence[str], None] = 'ed468bc5abce'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'system_setup',
        sa.Column('key', sa.String(length=64), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('key'),
    )
    op.add_column(
        'admin_users',
        sa.Column('token_version', sa.Integer(), server_default='1', nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('admin_users', 'token_version')
    op.drop_table('system_setup')
