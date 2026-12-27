"""work_records: work performed on a firearm (company, work, date, cost)

Revision ID: 0007
Revises: 0006
"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "work_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("firearm_id", sa.Integer(), sa.ForeignKey("firearms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("company", sa.String(200)),
        sa.Column("work", sa.Text()),
        sa.Column("date_done", sa.Date()),
        sa.Column("cost", sa.Numeric(10, 2)),
    )
    op.create_index("ix_work_records_firearm_id", "work_records", ["firearm_id"])


def downgrade() -> None:
    op.drop_index("ix_work_records_firearm_id", "work_records")
    op.drop_table("work_records")
