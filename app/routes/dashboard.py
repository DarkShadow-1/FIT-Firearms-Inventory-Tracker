from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..db import get_db
from ..lookups import ordered
from ..models import Ammo, Style
from ..services import backup, inventory
from ..web import render

router = APIRouter()


@router.get("/")
def dashboard(request: Request, db: Session = Depends(get_db)):
    active = inventory.all_firearms(db, status="active")
    sold = inventory.all_firearms(db, status="sold")

    by_style = []
    for st in ordered(db, Style):
        n = sum(1 for f in active if f.style_id == st.id)
        if n or st.active:
            by_style.append((st.name, n, st.id))
    # Fixed order on the dashboard: PCC, Pistol, Revolver, Rifle, Shotgun, then any others
    first = ["pcc", "pistol", "revolver", "rifle", "shotgun"]
    by_style.sort(key=lambda t: (first.index(t[0].strip().lower()) if t[0].strip().lower() in first
                                 else len(first)))
    no_style = sum(1 for f in active if not f.style_id)
    if no_style:
        by_style.append(("(no style)", no_style, -1))     # -1: the list's "no style" filter

    by_caliber: dict[str, int] = {}
    for f in active:
        k = f.caliber.name if f.caliber else "(none)"
        by_caliber[k] = by_caliber.get(k, 0) + 1

    ammo: dict[str, int] = {}
    for a in db.query(Ammo).all():
        k = a.caliber.name if a.caliber else "(no caliber)"
        ammo[k] = ammo.get(k, 0) + (a.quantity or 0)

    zero = Decimal("0")
    ctx = {
        "count": len(active),
        "by_style": by_style,
        "by_caliber": sorted(by_caliber.items(), key=lambda kv: (-kv[1], kv[0].lower())),
        "total_cost": sum((f.total_cost or zero) for f in active),
        "gun_cost": sum((f.price_paid or zero) for f in active),
        "optic_cost": sum((f.optic_cost or zero) for f in active),
        "light_cost": sum((f.light_cost or zero) for f in active),
        "acc_cost": sum((f.accessories_cost or zero) for f in active),
        "work_cost": sum((f.work_cost or zero) for f in active),
        "has_firearms": bool(active),
        "sold_count": len(sold),
        "sold_cost": sum((f.total_cost or zero) for f in sold),
        "sold_price": sum((f.sold_price or zero) for f in sold),
        "ammo": sorted(ammo.items(), key=lambda kv: kv[0].lower()),
        "ammo_total": sum(ammo.values()),
        "recent": sorted(active, key=lambda f: f.created_at, reverse=True)[:5],
        "jump": inventory.jump_list(db),
        "backup": backup.status(db),
        "update": __import__("app.services.updates", fromlist=["x"]).status(db),
    }
    return render(request, "dashboard.html", ctx)
