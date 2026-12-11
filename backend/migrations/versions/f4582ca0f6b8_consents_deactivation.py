"""consents deactivation

Revision ID: f4582ca0f6b8
Revises: 8b0f84460d0c
Create Date: 2026-12-12 02:02:07.877217

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.core.db


# revision identifiers, used by Alembic.
revision: str = 'f4582ca0f6b8'
down_revision: Union[str, Sequence[str], None] = '8b0f84460d0c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """ТЗ 16: history of consents to legal documents, account deactivation and delayed deletion."""
    op.create_table(
        "consents",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("doc", sa.String(20), nullable=False),
        sa.Column("version", sa.String(20), nullable=False),
        sa.Column("at", app.core.db.UtcDateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_consents_account_id", "consents", ["account_id"])
    with op.batch_alter_table("accounts") as b:
        b.add_column(sa.Column("deactivated", sa.Boolean(), nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("delete_after", app.core.db.UtcDateTime(timezone=True), nullable=True))
        b.create_index("ix_accounts_delete_after", ["delete_after"])


def downgrade() -> None:
    with op.batch_alter_table("accounts") as b:
        b.drop_index("ix_accounts_delete_after")
        b.drop_column("delete_after")
        b.drop_column("deactivated")
    op.drop_index("ix_consents_account_id", "consents")
    op.drop_table("consents")
