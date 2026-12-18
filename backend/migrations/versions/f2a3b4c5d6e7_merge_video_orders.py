"""merge heads: listing video (c9d0e1f2a3b4) and orders (d1e2f3a4b5c6)

Revision ID: f2a3b4c5d6e7
Revises: c9d0e1f2a3b4, d1e2f3a4b5c6
Create Date: 2026-12-18 15:30:00

"""
from typing import Sequence, Union


revision: str = 'f2a3b4c5d6e7'
down_revision: Union[str, Sequence[str], None] = ('c9d0e1f2a3b4', 'd1e2f3a4b5c6')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
