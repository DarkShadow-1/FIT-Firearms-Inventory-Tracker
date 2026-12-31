"""accessory photos can belong to a firearm's sight/scope or light/laser (firearm_id + slot)

Revision ID: 0012
Revises: 0011
"""
import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


COLS = ("id, accessory_id, photo_id, original_name, path, display_path, thumb_path, caption, "
        "datasheet_slot, uploaded_at")


def upgrade() -> None:
    # Rebuilt by hand rather than with batch_alter_table: the batch copy loses the ON DELETE CASCADE
    # rules, which FIT needs (deleting a firearm's photo takes it off the accessories using it).
    op.create_table(
        "accessory_photos_new",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("accessory_id", sa.Integer(), sa.ForeignKey("accessories.id", ondelete="CASCADE"), nullable=True),
        sa.Column("firearm_id", sa.Integer(), sa.ForeignKey("firearms.id", ondelete="CASCADE"), nullable=True),
        sa.Column("slot", sa.String(10), nullable=True),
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
    op.execute(f"INSERT INTO accessory_photos_new ({COLS}) SELECT {COLS} FROM accessory_photos")
    op.drop_table("accessory_photos")
    op.rename_table("accessory_photos_new", "accessory_photos")
    op.create_index("ix_accessory_photos_accessory_id", "accessory_photos", ["accessory_id"])
    op.create_index("ix_accessory_photos_firearm_id", "accessory_photos", ["firearm_id"])


def downgrade() -> None:
    op.execute("DELETE FROM accessory_photos WHERE accessory_id IS NULL")
    insp = sa.inspect(op.get_bind())
    if any(i["name"] == "ix_accessory_photos_firearm_id" for i in insp.get_indexes("accessory_photos")):
        op.drop_index("ix_accessory_photos_firearm_id", table_name="accessory_photos")
    with op.batch_alter_table("accessory_photos") as b:
        b.drop_column("slot")
        b.drop_column("firearm_id")
        b.alter_column("accessory_id", existing_type=sa.Integer(), nullable=False)
