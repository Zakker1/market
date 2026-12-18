"""nights a daily rental is taken

Revision ID: e7a1c4d2b9f0
Revises: c9d0e1f2a3b4
Create Date: 2026-12-18 15:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e7a1c4d2b9f0'
down_revision: Union[str, Sequence[str], None] = 'c9d0e1f2a3b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "rental_busy",
        sa.Column("listing_id", sa.String(16), sa.ForeignKey("listings.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
    )
    op.create_index("ix_rental_busy_day", "rental_busy", ["day"])


def downgrade() -> None:
    op.drop_index("ix_rental_busy_day", table_name="rental_busy")
    op.drop_table("rental_busy")
