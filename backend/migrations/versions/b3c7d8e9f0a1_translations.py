"""listing translations cache

Revision ID: b3c7d8e9f0a1
Revises: a2b6c7d8e9f0
Create Date: 2026-12-13 16:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.core.db


revision: str = 'b3c7d8e9f0a1'
down_revision: Union[str, Sequence[str], None] = 'a2b6c7d8e9f0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Cached automatic translations of listings (core/translate.py)."""
    op.create_table(
        "translations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("listing_id", sa.String(16), sa.ForeignKey("listings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lang", sa.String(2), nullable=False),
        sa.Column("digest", sa.String(32), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_at", app.core.db.UtcDateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_translations_listing_id", "translations", ["listing_id"])


def downgrade() -> None:
    op.drop_index("ix_translations_listing_id", "translations")
    op.drop_table("translations")
