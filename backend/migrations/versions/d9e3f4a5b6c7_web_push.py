"""web push subscriptions

Revision ID: d9e3f4a5b6c7
Revises: c8d2e3f4a5b6
Create Date: 2026-12-13 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.core.db


revision: str = 'd9e3f4a5b6c7'
down_revision: Union[str, Sequence[str], None] = 'c8d2e3f4a5b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Browsers subscribed to Web Push (core/webpush.py)."""
    op.create_table(
        "web_push",
        sa.Column("endpoint", sa.String(500), primary_key=True),
        sa.Column("p256dh", sa.String(120), nullable=False),
        sa.Column("auth", sa.String(40), nullable=False),
        sa.Column("account_id", sa.String(36), nullable=False),
        sa.Column("created_at", app.core.db.UtcDateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_web_push_account_id", "web_push", ["account_id"])


def downgrade() -> None:
    op.drop_index("ix_web_push_account_id", "web_push")
    op.drop_table("web_push")
