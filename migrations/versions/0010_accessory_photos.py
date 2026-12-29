"""accessory_photos: photos of accessories – their own, or a firearm's photo they use too (FIT 4.1)

Revision ID: 0010
Revises: 0009
"""
import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "accessory_photos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("accessory_id", sa.Integer(), sa.ForeignKey("accessories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("photo_id", sa.Integer(), sa.ForeignKey("photos.id", ondelete="CASCADE"), nullable=True),
        sa.Column("original_name", sa.String(300), nullable=True),
        sa.Column("path", sa.String(300), nullable=True),
        sa.Column("display_path", sa.String(300), nullable=True),
        sa.Column("thumb_path", sa.String(300), nullable=True),
        sa.Column("caption", sa.String(300), nullable=True),
        sa.Column("datasheet_slot", sa.Integer(), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("accessory_id", "datasheet_slot"),
    )
    op.create_index("ix_accessory_photos_accessory_id", "accessory_photos", ["accessory_id"])


def downgrade() -> None:
    op.drop_table("accessory_photos")
