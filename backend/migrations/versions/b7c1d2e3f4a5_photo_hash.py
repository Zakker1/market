"""photo hash

Revision ID: b7c1d2e3f4a5
Revises: ead705a3c39d
Create Date: 2026-12-13 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b7c1d2e3f4a5'
down_revision: Union[str, Sequence[str], None] = 'ead705a3c39d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Perceptual hash of each listing photo: copies of others' photos and search by photo."""
    with op.batch_alter_table("listing_photos") as batch:
        batch.add_column(sa.Column("phash", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("listing_photos") as batch:
        batch.drop_column("phash")
