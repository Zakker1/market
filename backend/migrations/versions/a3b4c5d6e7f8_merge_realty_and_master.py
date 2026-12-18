"""merge heads: realty/cars (e7a1c4d2b9f0) and video+orders (f2a3b4c5d6e7)

Revision ID: a3b4c5d6e7f8
Revises: e7a1c4d2b9f0, f2a3b4c5d6e7
Create Date: 2026-12-18 15:40:00

"""
from typing import Sequence, Union


revision: str = 'a3b4c5d6e7f8'
down_revision: Union[str, Sequence[str], None] = ('e7a1c4d2b9f0', 'f2a3b4c5d6e7')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
