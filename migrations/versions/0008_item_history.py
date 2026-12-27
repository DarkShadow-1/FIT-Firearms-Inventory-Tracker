"""item_history: where accessories and sights/lights have been

Revision ID: 0008
Revises: 0007
"""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "item_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accessory_id", sa.Integer(), sa.ForeignKey("accessories.id", ondelete="SET NULL")),
        sa.Column("firearm_id", sa.Integer(), sa.ForeignKey("firearms.id", ondelete="SET NULL")),
        sa.Column("slot", sa.String(10)),
        sa.Column("text", sa.String(400), nullable=False),
    )
    op.create_index("ix_item_history_at", "item_history", ["at"])
    op.create_index("ix_item_history_accessory_id", "item_history", ["accessory_id"])
    op.create_index("ix_item_history_firearm_id", "item_history", ["firearm_id"])


def downgrade() -> None:
    op.drop_table("item_history")
