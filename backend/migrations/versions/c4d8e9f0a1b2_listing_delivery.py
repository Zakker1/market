"""listing delivery flag

Revision ID: c4d8e9f0a1b2
Revises: b3c7d8e9f0a1
Create Date: 2026-12-15 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c4d8e9f0a1b2'
down_revision: Union[str, Sequence[str], None] = 'b3c7d8e9f0a1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """«С доставкой»: the seller can send the item to another city; a catalogue filter."""
    with op.batch_alter_table("listings") as b:
        b.add_column(sa.Column("delivery", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("listings") as b:
        b.drop_column("delivery")
