"""listing items (ADV-008)

Revision ID: f1a5b6c7d8e9
Revises: e0f4a5b6c7d8
Create Date: 2026-12-13 14:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f1a5b6c7d8e9'
down_revision: Union[str, Sequence[str], None] = 'e0f4a5b6c7d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Positions of a multi-listing, each with its own status (ТЗ ADV-008)."""
    op.create_table(
        "listing_items",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("listing_id", sa.String(16), sa.ForeignKey("listings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("price", sa.Numeric(14, 2), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
    )
    op.create_index("ix_listing_items_listing_id", "listing_items", ["listing_id"])


def downgrade() -> None:
    op.drop_index("ix_listing_items_listing_id", "listing_items")
    op.drop_table("listing_items")
