"""telegram links

Revision ID: ead705a3c39d
Revises: 76a0d6930663
Create Date: 2026-12-12 13:45:11.360092

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.core.db


# revision identifiers, used by Alembic.
revision: str = 'ead705a3c39d'
down_revision: Union[str, Sequence[str], None] = '76a0d6930663'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Phone numbers confirmed in the Telegram bot, for sign-in codes (ADR-0005)."""
    op.create_table(
        "telegram_links",
        sa.Column("phone", sa.String(16), primary_key=True),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("linked_at", app.core.db.UtcDateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_telegram_links_chat_id", "telegram_links", ["chat_id"])


def downgrade() -> None:
    op.drop_index("ix_telegram_links_chat_id", "telegram_links")
    op.drop_table("telegram_links")
