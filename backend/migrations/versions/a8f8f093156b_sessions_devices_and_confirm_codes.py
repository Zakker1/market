"""sessions devices and confirm codes

Revision ID: a8f8f093156b
Revises: dc39424eb9e3
Create Date: 2026-12-12 01:52:01.987560

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.core.db


# revision identifiers, used by Alembic.
revision: str = 'a8f8f093156b'
down_revision: Union[str, Sequence[str], None] = 'dc39424eb9e3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Devices and last activity of sessions (AUTH-005), confirmed email flag and change codes (AUTH-003/004)."""
    with op.batch_alter_table("sessions") as b:
        b.add_column(sa.Column("device", sa.String(120), nullable=False, server_default=""))
        b.add_column(sa.Column("last_seen", app.core.db.UtcDateTime(timezone=True), nullable=False,
                               server_default=sa.func.now()))
    with op.batch_alter_table("accounts") as b:
        b.add_column(sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "confirm_codes",
        sa.Column("key", sa.String(80), primary_key=True),
        sa.Column("target", sa.String(120), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("expires_at", app.core.db.UtcDateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("confirm_codes")
    with op.batch_alter_table("accounts") as b:
        b.drop_column("email_verified")
    with op.batch_alter_table("sessions") as b:
        b.drop_column("last_seen")
        b.drop_column("device")
