"""staff second factor: TOTP on accounts, confirmed flag on sessions

Revision ID: c3d4e5f6a7b8
Revises: b4c5d6e7f8a9
Create Date: 2026-12-20 17:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c3d4e5f6a7b8'
down_revision: Union[str, Sequence[str], None] = 'b4c5d6e7f8a9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("accounts") as b:
        b.add_column(sa.Column("totp_secret", sa.String(200), nullable=False, server_default=""))
        b.add_column(sa.Column("totp_on", sa.Boolean(), nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("totp_step", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("totp_backup", sa.JSON(), nullable=True))
    with op.batch_alter_table("sessions") as b:
        b.add_column(sa.Column("staff_ok", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("sessions") as b:
        b.drop_column("staff_ok")
    with op.batch_alter_table("accounts") as b:
        b.drop_column("totp_backup")
        b.drop_column("totp_step")
        b.drop_column("totp_on")
        b.drop_column("totp_secret")
