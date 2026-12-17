"""closing fee and seller packages (ТЗ 12)

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-18 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b8c9d0e1f2a3'
down_revision: Union[str, Sequence[str], None] = 'a7b8c9d0e1f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Which listing a closing fee was paid for; a seller package's limit and end."""
    with op.batch_alter_table("payments") as b:
        b.add_column(sa.Column("target_id", sa.String(16), nullable=True))
        b.create_index("ix_payments_target_id", ["target_id"])
    with op.batch_alter_table("accounts") as b:
        b.add_column(sa.Column("package_daily", sa.Integer(), nullable=True))
        b.add_column(sa.Column("package_until", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("accounts") as b:
        b.drop_column("package_until")
        b.drop_column("package_daily")
    with op.batch_alter_table("payments") as b:
        b.drop_index("ix_payments_target_id")
        b.drop_column("target_id")
