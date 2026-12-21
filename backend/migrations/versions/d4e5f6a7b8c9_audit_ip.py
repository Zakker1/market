"""journal: address and browser of each entry (sign-ins and deals are logged too)

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-21 14:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd4e5f6a7b8c9'
down_revision: Union[str, Sequence[str], None] = 'c3d4e5f6a7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("audit_log") as b:
        b.add_column(sa.Column("ip", sa.String(64), nullable=False, server_default=""))
        b.add_column(sa.Column("user_agent", sa.String(200), nullable=False, server_default=""))
        b.create_index("ix_audit_log_ip", ["ip"])


def downgrade() -> None:
    with op.batch_alter_table("audit_log") as b:
        b.drop_index("ix_audit_log_ip")
        b.drop_column("user_agent")
        b.drop_column("ip")
