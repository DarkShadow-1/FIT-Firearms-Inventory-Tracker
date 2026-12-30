"""ammo: brand and load (grain / type) become drop-down lists

Revision ID: 0011
Revises: 0010
"""
import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

LISTS = (("ammo_brands", "brand", "brand_id"), ("ammo_loads", "load", "load_id"))


def upgrade() -> None:
    for table, _, _ in LISTS:
        op.create_table(
            table,
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("active", sa.Boolean(), nullable=False),
            sa.Column("sort_order", sa.Integer(), nullable=False),
            sa.UniqueConstraint("name", name=f"uq_{table}_name"),
        )
    with op.batch_alter_table("ammo") as b:
        b.add_column(sa.Column("brand_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("load_id", sa.Integer(), nullable=True))
        b.create_foreign_key("ammo_brand_id_fkey", "ammo_brands", ["brand_id"], ["id"])
        b.create_foreign_key("ammo_load_id_fkey", "ammo_loads", ["load_id"], ["id"])

    # Move the brands and loads already typed in into the new lists (same name in any case = one entry).
    conn = op.get_bind()
    for table, text_col, id_col in LISTS:
        names = {}
        for (v,) in conn.execute(sa.text(f"SELECT DISTINCT {text_col} FROM ammo WHERE {text_col} IS NOT NULL")):
            clean = " ".join(str(v).split())
            if clean and clean.lower() not in names:
                names[clean.lower()] = clean
        for clean in sorted(names.values(), key=str.lower):
            conn.execute(sa.text(f"INSERT INTO {table} (name, active, sort_order) VALUES (:n, :a, 0)"),
                         {"n": clean, "a": True})
        ids = {n.lower(): i for i, n in conn.execute(sa.text(f"SELECT id, name FROM {table}")).all()}
        for aid, v in conn.execute(sa.text(f"SELECT id, {text_col} FROM ammo WHERE {text_col} IS NOT NULL")).all():
            key = " ".join(str(v).split()).lower()
            if key in ids:
                conn.execute(sa.text(f"UPDATE ammo SET {id_col} = :i WHERE id = :a"), {"i": ids[key], "a": aid})

    with op.batch_alter_table("ammo") as b:
        b.drop_column("brand")
        b.drop_column("load")


def downgrade() -> None:
    with op.batch_alter_table("ammo") as b:
        b.add_column(sa.Column("brand", sa.String(200), nullable=True))
        b.add_column(sa.Column("load", sa.String(200), nullable=True))
    op.execute("UPDATE ammo SET brand = (SELECT name FROM ammo_brands WHERE ammo_brands.id = ammo.brand_id)")
    op.execute("UPDATE ammo SET load = (SELECT name FROM ammo_loads WHERE ammo_loads.id = ammo.load_id)")
    with op.batch_alter_table("ammo") as b:
        b.drop_constraint("ammo_brand_id_fkey", type_="foreignkey")
        b.drop_constraint("ammo_load_id_fkey", type_="foreignkey")
        b.drop_column("brand_id")
        b.drop_column("load_id")
    op.drop_table("ammo_brands")
    op.drop_table("ammo_loads")
