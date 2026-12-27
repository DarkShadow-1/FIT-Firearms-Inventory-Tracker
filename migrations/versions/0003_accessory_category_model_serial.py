"""accessories: category list, model, serial number

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "accessory_categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.UniqueConstraint("name", name="uq_accessory_categories_name"),
    )
    with op.batch_alter_table("accessories") as b:
        b.add_column(sa.Column("category_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("model", sa.String(200), nullable=True))
        b.add_column(sa.Column("serial_number", sa.Text(), nullable=True))
        b.create_foreign_key("accessories_category_id_fkey", "accessory_categories",
                             ["category_id"], ["id"])

    # Move the old free-text categories into the new list.
    conn = op.get_bind()
    names = {}
    for (cat,) in conn.execute(sa.text("SELECT DISTINCT category FROM accessories "
                                       "WHERE category IS NOT NULL")):
        clean = " ".join(str(cat).split())
        if clean and clean.lower() not in names:
            names[clean.lower()] = clean
    for clean in names.values():
        conn.execute(sa.text("INSERT INTO accessory_categories (name, active, sort_order) "
                             "VALUES (:n, :a, 0)"), {"n": clean, "a": True})
    for (cid, cname) in conn.execute(sa.text("SELECT id, name FROM accessory_categories")).all():
        conn.execute(sa.text("UPDATE accessories SET category_id = :i "
                             "WHERE lower(trim(category)) = :n"), {"i": cid, "n": cname.lower()})

    with op.batch_alter_table("accessories") as b:
        b.drop_column("category")


def downgrade() -> None:
    with op.batch_alter_table("accessories") as b:
        b.add_column(sa.Column("category", sa.String(100), nullable=True))
    op.execute("UPDATE accessories SET category = (SELECT name FROM accessory_categories "
               "WHERE accessory_categories.id = accessories.category_id)")
    with op.batch_alter_table("accessories") as b:
        b.drop_constraint("accessories_category_id_fkey", type_="foreignkey")
        b.drop_column("serial_number")
        b.drop_column("model")
        b.drop_column("category_id")
    op.drop_table("accessory_categories")
