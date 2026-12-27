"""firearms: name, location and notes for the sight/scope and light/laser

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("firearms") as b:
        for slot in ("optic", "light"):
            b.add_column(sa.Column(f"{slot}_name", sa.String(200), nullable=True))
            b.add_column(sa.Column(f"{slot}_location_id", sa.Integer(), nullable=True))
            b.add_column(sa.Column(f"{slot}_notes", sa.Text(), nullable=True))
            b.create_foreign_key(f"firearms_{slot}_location_id_fkey", "locations",
                                 [f"{slot}_location_id"], ["id"])


def downgrade() -> None:
    with op.batch_alter_table("firearms") as b:
        for slot in ("light", "optic"):
            b.drop_constraint(f"firearms_{slot}_location_id_fkey", type_="foreignkey")
            b.drop_column(f"{slot}_notes")
            b.drop_column(f"{slot}_location_id")
            b.drop_column(f"{slot}_name")
