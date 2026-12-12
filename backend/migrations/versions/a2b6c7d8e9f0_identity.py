"""identity checks (ID-001)

Revision ID: a2b6c7d8e9f0
Revises: f1a5b6c7d8e9
Create Date: 2026-12-13 15:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.core.db


revision: str = 'a2b6c7d8e9f0'
down_revision: Union[str, Sequence[str], None] = 'f1a5b6c7d8e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Identity checks: method, result and dates only (ТЗ ID-001, ID-002)."""
    with op.batch_alter_table("accounts") as batch:
        batch.add_column(sa.Column("identity_verified_at", app.core.db.UtcDateTime(timezone=True), nullable=True))
    op.create_table(
        "identity_checks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("started_at", app.core.db.UtcDateTime(timezone=True), nullable=False),
        sa.Column("decided_at", app.core.db.UtcDateTime(timezone=True), nullable=True),
        sa.Column("decided_by", sa.String(36), nullable=True),
        sa.Column("note", sa.String(300), nullable=False),
    )
    op.create_index("ix_identity_checks_account_id", "identity_checks", ["account_id"])


def downgrade() -> None:
    op.drop_index("ix_identity_checks_account_id", "identity_checks")
    op.drop_table("identity_checks")
    with op.batch_alter_table("accounts") as batch:
        batch.drop_column("identity_verified_at")
