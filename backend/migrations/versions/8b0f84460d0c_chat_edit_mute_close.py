"""chat edit mute close

Revision ID: 8b0f84460d0c
Revises: a8f8f093156b
Create Date: 2026-12-12 01:56:58.413290

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.core.db


# revision identifiers, used by Alembic.
revision: str = '8b0f84460d0c'
down_revision: Union[str, Sequence[str], None] = 'a8f8f093156b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """CHAT-002/003: edited and deleted messages, per-side mute, closed dialogs."""
    with op.batch_alter_table("messages") as b:
        b.add_column(sa.Column("edited_at", app.core.db.UtcDateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("deleted", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("conversations") as b:
        b.add_column(sa.Column("owner_muted_until", app.core.db.UtcDateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("peer_muted_until", app.core.db.UtcDateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("closed_by", sa.String(36), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("conversations") as b:
        b.drop_column("closed_by")
        b.drop_column("peer_muted_until")
        b.drop_column("owner_muted_until")
    with op.batch_alter_table("messages") as b:
        b.drop_column("deleted")
        b.drop_column("edited_at")
