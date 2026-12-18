"""safe deal orders: QR, SMS invoice, one-button purchase

Revision ID: c9d0e1f2a3b4
Revises: b8c9d0e1f2a3
Create Date: 2026-12-18 14:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c9d0e1f2a3b4'
down_revision: Union[str, Sequence[str], None] = 'b8c9d0e1f2a3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "orders",
        sa.Column("id", sa.String(12), primary_key=True),
        sa.Column("listing_id", sa.String(16), sa.ForeignKey("listings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("seller_id", sa.String(36), nullable=False),
        sa.Column("buyer_id", sa.String(36), nullable=True),
        sa.Column("buyer_phone", sa.String(16), nullable=False, server_default=""),
        sa.Column("title", sa.String(160), nullable=False, server_default=""),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("method", sa.String(8), nullable=False),
        sa.Column("mode", sa.String(8), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="awaiting"),
        sa.Column("payment_id", sa.String(36), nullable=True),
        sa.Column("code_hash", sa.String(64), nullable=False, server_default=""),
        sa.Column("code_tries", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tracking", sa.String(60), nullable=False, server_default=""),
        sa.Column("note", sa.String(300), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("shipped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    for col in ("listing_id", "seller_id", "buyer_id", "status"):
        op.create_index(f"ix_orders_{col}", "orders", [col])


def downgrade() -> None:
    op.drop_table("orders")
