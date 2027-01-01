"""orders: the pickup point, the delivery company's request and its last step

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2027-01-02 00:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e5f6a7b8c9d0'
down_revision: Union[str, Sequence[str], None] = 'd4e5f6a7b8c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TEXTS = {"point_code": 20, "point_city": 60, "point_address": 200, "recipient_name": 80, "delivery_uid": 60,
         "delivery_status": 40}


def upgrade() -> None:
    with op.batch_alter_table("orders") as b:
        for name, size in TEXTS.items():
            b.add_column(sa.Column(name, sa.String(size), nullable=False, server_default=""))
        b.add_column(sa.Column("delivery_cost", sa.Integer(), nullable=False, server_default="0"))
        b.create_index("ix_orders_delivery_uid", ["delivery_uid"])


def downgrade() -> None:
    with op.batch_alter_table("orders") as b:
        b.drop_index("ix_orders_delivery_uid")
        b.drop_column("delivery_cost")
        for name in reversed(TEXTS):
            b.drop_column(name)
