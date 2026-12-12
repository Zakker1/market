"""listing district and search log

Revision ID: c8d2e3f4a5b6
Revises: b7c1d2e3f4a5
Create Date: 2026-12-13 11:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.core.db


revision: str = 'c8d2e3f4a5b6'
down_revision: Union[str, Sequence[str], None] = 'b7c1d2e3f4a5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """District of a listing («Ближе ко мне») and anonymous search log (search quality metrics)."""
    with op.batch_alter_table("listings") as batch:
        batch.add_column(sa.Column("district", sa.String(40), nullable=True))
    op.create_table(
        "search_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("at", app.core.db.UtcDateTime(timezone=True), nullable=False),
        sa.Column("q", sa.String(80), nullable=False),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("results", sa.Integer(), nullable=False),
        sa.Column("clicked_at", app.core.db.UtcDateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_search_log_at", "search_log", ["at"])


def downgrade() -> None:
    op.drop_index("ix_search_log_at", "search_log")
    op.drop_table("search_log")
    with op.batch_alter_table("listings") as batch:
        batch.drop_column("district")
