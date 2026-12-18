"""merge heads: trust/disputes (e7f8a9b0c1d2) and realty+master (a3b4c5d6e7f8)

Revision ID: b4c5d6e7f8a9
Revises: e7f8a9b0c1d2, a3b4c5d6e7f8
Create Date: 2026-12-18 15:50:00

"""
from typing import Sequence, Union


revision: str = 'b4c5d6e7f8a9'
down_revision: Union[str, Sequence[str], None] = ('e7f8a9b0c1d2', 'a3b4c5d6e7f8')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
