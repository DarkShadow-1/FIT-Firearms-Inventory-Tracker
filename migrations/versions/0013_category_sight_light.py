"""accessory categories: "Is this a Sight / Scope" and "Is this a Light / Laser" (used by the valuation)

Revision ID: 0013
Revises: 0012
"""
import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

# Categories already in FIT get the box ticked when the name says so; it can be changed in Lists.
SIGHT_WORDS = ("optic", "sight", "scope", "red dot", "reddot")
LIGHT_WORDS = ("light", "laser")


def guess(name: str) -> tuple[bool, bool]:
    n = (name or "").lower()
    light = any(w in n for w in LIGHT_WORDS)
    sight = not light and any(w in n for w in SIGHT_WORDS)
    return sight, light


def upgrade() -> None:
    # plain ADD COLUMN: no table rebuild, so the table's other rules stay as they are
    conn = op.get_bind()
    have = {c["name"] for c in sa.inspect(conn).get_columns("accessory_categories")}
    for col in ("is_sight", "is_light"):
        if col not in have:
            op.add_column("accessory_categories", sa.Column(col, sa.Boolean(), nullable=False,
                                                            server_default=sa.false()))
    for cid, name in conn.execute(sa.text("SELECT id, name FROM accessory_categories")).all():
        sight, light = guess(name)
        if sight or light:
            conn.execute(sa.text("UPDATE accessory_categories SET is_sight = :s, is_light = :l WHERE id = :i"),
                         {"s": sight, "l": light, "i": cid})


def downgrade() -> None:
    with op.batch_alter_table("accessory_categories") as b:
        b.drop_column("is_light")
        b.drop_column("is_sight")
