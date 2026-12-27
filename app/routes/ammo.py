from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..db import get_db
from ..lookups import ordered
from ..models import Ammo, Caliber, Location
from ..web import flash, redirect, render, s, to_int

router = APIRouter(prefix="/ammo")


def _apply(a: Ammo, form) -> None:
    a.caliber_id = to_int(form.get("caliber_id"))
    a.brand = s(form.get("brand"))
    a.load = s(form.get("load"))
    a.quantity = max(0, to_int(form.get("quantity")) or 0)
    a.location_id = to_int(form.get("location_id"))
    a.notes = s(form.get("notes"))


@router.get("")
def list_view(request: Request, edit: int = 0, db: Session = Depends(get_db)):
    items = db.query(Ammo).all()
    items.sort(key=lambda a: ((a.caliber.name if a.caliber else "").lower(),
                              (a.brand or "").lower(), (a.load or "").lower()))
    totals: dict[str, int] = {}
    for a in items:
        key = a.caliber.name if a.caliber else "(no caliber)"
        totals[key] = totals.get(key, 0) + (a.quantity or 0)
    return render(request, "ammo/list.html", {
        "items": items, "totals": totals, "edit": edit,
        "calibers": ordered(db, Caliber, active_only=True),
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
    if form.get("adjust"):
        a.quantity = max(0, (a.quantity or 0) + (to_int(form.get("adjust")) or 0))
    else:
        _apply(a, form)
    db.commit()
    return redirect("/ammo")


@router.post("/{aid}/delete")
def delete(request: Request, aid: int, db: Session = Depends(get_db)):
    a = db.get(Ammo, aid)
    if a:
        db.delete(a)
        db.commit()
        flash(request, "Ammo entry deleted.")
    return redirect("/ammo")
