from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..db import get_db
from ..lookups import ordered
from ..models import Ammo, AmmoBrand, AmmoLoad, Caliber, Location
from ..web import flash, redirect, render, s, to_int

router = APIRouter(prefix="/ammo")


def _apply(a: Ammo, form) -> None:
    a.caliber_id = to_int(form.get("caliber_id"))
    a.brand_id = to_int(form.get("brand_id"))
    a.load_id = to_int(form.get("load_id"))
    a.quantity = max(0, to_int(form.get("quantity")) or 0)
    a.location_id = to_int(form.get("location_id"))
    a.notes = s(form.get("notes"))


@router.get("")
def list_view(request: Request, edit: int = 0, db: Session = Depends(get_db)):
    items = db.query(Ammo).all()
    items.sort(key=lambda a: ((a.caliber.name if a.caliber else "").lower(),
                              (a.brand or "").lower(), (a.load or "").lower()))
    ids = lambda attr: {getattr(a, attr) for a in items}  # noqa: E731 – keep inactive entries in use
    totals: dict[str, int] = {}
    for a in items:
        key = a.caliber.name if a.caliber else "(no caliber)"
        totals[key] = totals.get(key, 0) + (a.quantity or 0)
    return render(request, "ammo/list.html", {
        "items": items, "totals": totals, "edit": edit,
        "calibers": ordered(db, Caliber, active_only=True),
        "brands": [b for b in ordered(db, AmmoBrand) if b.active or b.id in ids("brand_id")],
        "loads": [x for x in ordered(db, AmmoLoad) if x.active or x.id in ids("load_id")],
        "locations": ordered(db, Location, active_only=True)})


@router.post("")
async def create(request: Request, db: Session = Depends(get_db)):
    form = await request.form(max_files=20000, max_fields=20000)
    a = Ammo()
    _apply(a, form)
    db.add(a)
    db.commit()
    flash(request, "Ammo added.")
    return redirect("/ammo")


@router.post("/{aid}")
async def update(request: Request, aid: int, db: Session = Depends(get_db)):
    a = db.get(Ammo, aid)
    if not a:
        raise HTTPException(404)
    form = await request.form(max_files=20000, max_fields=20000)
    if "adjust" in form:
        # Quick adjust only ever changes the count. An empty box or a word does nothing (it used to fall
        # through to a full Save of a form that had no other fields, which blanked the whole entry).
        n = to_int(form.get("adjust"))
        if not n:
            flash(request, "Type a number to add (or a negative number to subtract), then click Apply.", "error")
            return redirect(f"/ammo#ammo-{aid}")
        before = a.quantity or 0
        a.quantity = max(0, before + n)
        db.commit()
        flash(request, f"{_label(a)}: {before:,} → {a.quantity:,} rounds.")
        return redirect(f"/ammo#ammo-{aid}")
    if "quantity" not in form or "brand_id" not in form:          # never save a form that doesn't carry the row's fields
        flash(request, "Nothing was changed.", "error")
        return redirect("/ammo")
    _apply(a, form)
    db.commit()
    flash(request, f"{_label(a)} saved.")
    return redirect(f"/ammo#ammo-{aid}")


def _label(a: Ammo) -> str:
    parts = [a.caliber.name if a.caliber else None, a.brand, a.load]
    return " ".join(p for p in parts if p) or "Ammo entry"


@router.post("/{aid}/delete")
def delete(request: Request, aid: int, db: Session = Depends(get_db)):
    a = db.get(Ammo, aid)
    if a:
        db.delete(a)
        db.commit()
        flash(request, "Ammo entry deleted.")
    return redirect("/ammo")
