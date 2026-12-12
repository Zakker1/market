"""shops and shop follows

Revision ID: e0f4a5b6c7d8
Revises: d9e3f4a5b6c7
Create Date: 2026-12-13 13:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.core.db


revision: str = 'e0f4a5b6c7d8'
down_revision: Union[str, Sequence[str], None] = 'd9e3f4a5b6c7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Shop pages, their subscription and followers (modules/shops.py). The search reads none of it."""
    op.create_table(
        "shops",
        sa.Column("account_id", sa.String(36), sa.ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("about", sa.Text(), nullable=False),
        sa.Column("hours", sa.String(80), nullable=False),
        sa.Column("until", app.core.db.UtcDateTime(timezone=True), nullable=True),
        sa.Column("updated_at", app.core.db.UtcDateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "shop_follows",
        sa.Column("account_id", sa.String(36), primary_key=True),
        sa.Column("shop_id", sa.String(36), primary_key=True),
        sa.Column("created_at", app.core.db.UtcDateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_shop_follows_shop_id", "shop_follows", ["shop_id"])


def downgrade() -> None:
    op.drop_index("ix_shop_follows_shop_id", "shop_follows")
    op.drop_table("shop_follows")
    op.drop_table("shops")
