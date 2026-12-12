"""appeals business verification

Revision ID: 76a0d6930663
Revises: f4582ca0f6b8
Create Date: 2026-12-12 13:02:00.199190

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.core.db


# revision identifiers, used by Alembic.
revision: str = '76a0d6930663'
down_revision: Union[str, Sequence[str], None] = 'f4582ca0f6b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _ts():
    return app.core.db.UtcDateTime(timezone=True)


def upgrade() -> None:
    """P1 of the ТЗ review: account appeals, business checks, listing relevance, view history, daily activity."""
    with op.batch_alter_table("accounts") as b:
        b.add_column(sa.Column("blocked_at", _ts(), nullable=True))
        b.add_column(sa.Column("blocked_by", sa.String(36), nullable=True))
        b.add_column(sa.Column("business_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("listings") as b:
        b.add_column(sa.Column("confirmed_at", _ts(), nullable=True))
        b.add_column(sa.Column("stale_stage", sa.Integer(), nullable=False, server_default="0"))
    for name, extra in (("account_appeals", []), ("business_requests", [
            sa.Column("company", sa.String(200), nullable=False), sa.Column("bin", sa.String(12), nullable=False)])):
        op.create_table(
            name,
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("account_id", sa.String(36), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
            *extra,
            sa.Column("text", sa.Text(), nullable=False),
            sa.Column("status", sa.String(10), nullable=False),
            sa.Column("decision", sa.String(10), nullable=True),
            sa.Column("note", sa.Text(), nullable=False),
            sa.Column("resolver_id", sa.String(36), nullable=True),
            sa.Column("created_at", _ts(), nullable=False),
            sa.Column("resolved_at", _ts(), nullable=True),
        )
        op.create_index(f"ix_{name}_account_id", name, ["account_id"])
        op.create_index(f"ix_{name}_status", name, ["status"])
    op.create_table(
        "view_history",
        sa.Column("account_id", sa.String(36), sa.ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("listing_id", sa.String(16), sa.ForeignKey("listings.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("viewed_at", _ts(), nullable=False),
    )
    op.create_index("ix_view_history_viewed_at", "view_history", ["viewed_at"])
    op.create_table(
        "daily_active",
        sa.Column("day", sa.String(10), primary_key=True),
        sa.Column("account_id", sa.String(36), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("daily_active")
    op.drop_index("ix_view_history_viewed_at", "view_history")
    op.drop_table("view_history")
    for name in ("business_requests", "account_appeals"):
        op.drop_index(f"ix_{name}_status", name)
        op.drop_index(f"ix_{name}_account_id", name)
        op.drop_table(name)
    with op.batch_alter_table("listings") as b:
        b.drop_column("stale_stage")
        b.drop_column("confirmed_at")
    with op.batch_alter_table("accounts") as b:
        b.drop_column("business_verified")
        b.drop_column("blocked_by")
        b.drop_column("blocked_at")
