"""tariffs and admin-edited characteristics (ADM-002)

Revision ID: a7b8c9d0e1f2
Revises: c4d8e9f0a1b2
Create Date: 2026-12-17 19:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a7b8c9d0e1f2'
down_revision: Union[str, Sequence[str], None] = 'c4d8e9f0a1b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Prices editable in the admin panel; categories whose characteristics an admin changed."""
    op.create_table(
        "tariffs",
        sa.Column("plan", sa.String(16), primary_key=True),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.String(36), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    with op.batch_alter_table("categories") as b:
        b.add_column(sa.Column("attrs_custom", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("categories") as b:
        b.drop_column("attrs_custom")
    op.drop_table("tariffs")
