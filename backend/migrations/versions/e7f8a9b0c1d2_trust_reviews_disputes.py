"""verified seller (eGov), reviews by receipt code, order disputes

Revision ID: e7f8a9b0c1d2
Revises: f2a3b4c5d6e7
Create Date: 2026-12-18 13:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.core.db


revision: str = 'e7f8a9b0c1d2'
down_revision: Union[str, Sequence[str], None] = 'f2a3b4c5d6e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("deals") as b:
        b.add_column(sa.Column("by_code", sa.Boolean(), nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("order_id", sa.String(12), nullable=True))
    with op.batch_alter_table("identity_checks") as b:
        b.add_column(sa.Column("subject_hash", sa.String(64), nullable=False, server_default=""))
        b.create_index("ix_identity_checks_subject_hash", ["subject_hash"])
    op.create_table(
        "disputes",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("order_id", sa.String(12), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False,
                  unique=True),
        sa.Column("buyer_id", sa.String(36), nullable=False),
        sa.Column("seller_id", sa.String(36), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False),
        sa.Column("text", sa.String(1000), nullable=False, server_default=""),
        sa.Column("prev_status", sa.String(12), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("decision", sa.String(10), nullable=False, server_default=""),
        sa.Column("refund_amount", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("decision_note", sa.String(1000), nullable=False, server_default=""),
        sa.Column("decided_by", sa.String(36), nullable=True),
        sa.Column("created_at", app.core.db.UtcDateTime(timezone=True), nullable=False),
        sa.Column("decided_at", app.core.db.UtcDateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_disputes_buyer_id", "disputes", ["buyer_id"])
    op.create_index("ix_disputes_seller_id", "disputes", ["seller_id"])
    op.create_index("ix_disputes_status", "disputes", ["status"])
    op.create_index("ix_disputes_created_at", "disputes", ["created_at"])
    op.create_table(
        "dispute_messages",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("dispute_id", sa.Integer(), sa.ForeignKey("disputes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", sa.String(36), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("text", sa.String(1000), nullable=False),
        sa.Column("at", app.core.db.UtcDateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_dispute_messages_dispute_id", "dispute_messages", ["dispute_id"])


def downgrade() -> None:
    op.drop_index("ix_dispute_messages_dispute_id", "dispute_messages")
    op.drop_table("dispute_messages")
    for name in ("created_at", "status", "seller_id", "buyer_id"):
        op.drop_index(f"ix_disputes_{name}", "disputes")
    op.drop_table("disputes")
    with op.batch_alter_table("identity_checks") as b:
        b.drop_index("ix_identity_checks_subject_hash")
        b.drop_column("subject_hash")
    with op.batch_alter_table("deals") as b:
        b.drop_column("order_id")
        b.drop_column("by_code")
