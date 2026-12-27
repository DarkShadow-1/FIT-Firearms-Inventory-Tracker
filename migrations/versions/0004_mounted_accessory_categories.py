"""firearms: accessory categories for the sight/scope and light/laser

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("firearms") as b:
        b.add_column(sa.Column("optic_category_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("light_category_id", sa.Integer(), nullable=True))
        b.create_foreign_key("firearms_optic_category_id_fkey", "accessory_categories",
                             ["optic_category_id"], ["id"])
        b.create_foreign_key("firearms_light_category_id_fkey", "accessory_categories",
                             ["light_category_id"], ["id"])


def downgrade() -> None:
    with op.batch_alter_table("firearms") as b:
        b.drop_constraint("firearms_light_category_id_fkey", type_="foreignkey")
        b.drop_constraint("firearms_optic_category_id_fkey", type_="foreignkey")
        b.drop_column("light_category_id")
        b.drop_column("optic_category_id")
