from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..db import get_db
from ..lookups import ordered
from ..models import Ammo, AmmoBrand, AmmoLoad, Caliber, Location
from ..web import flash, redirect, render, s, safe_path, to_int

router = APIRouter(prefix="/ammo")


def _apply(a: Ammo, form) -> None:
    a.caliber_id = to_int(form.get("caliber_id"))
    a.brand_id = to_int(form.get("brand_id"))
    a.load_id = to_int(form.get("load_id"))
    a.quantity = max(0, to_int(form.get("quantity")) or 0)
    a.location_id = to_int(form.get("location_id"))
    a.notes = s(form.get("notes"))


def _pick(value: str, attr: str):
    """A filter value: "" = any, "none" = blank, a number = that list entry."""
    if not value:
        return None
    if value == "none":
        return lambda a: getattr(a, attr) is None
    n = to_int(value)
    return (lambda a: getattr(a, attr) == n) if n else None


def _text(a: Ammo) -> str:
    return " ".join(x for x in (a.caliber.name if a.caliber else "", a.brand or "", a.load or "",
                                a.location.name if a.location else "", a.notes or "", str(a.quantity or 0))
                    if x).lower()


@router.get("")
def list_view(request: Request, edit: int = 0, q: str = "", caliber: str = "", brand: str = "",
              load: str = "", location: str = "", db: Session = Depends(get_db)):
    every = db.query(Ammo).all()
    every.sort(key=lambda a: ((a.caliber.name if a.caliber else "").lower(),
                              (a.brand or "").lower(), (a.load or "").lower()))
    tests = [t for t in (_pick(caliber, "caliber_id"), _pick(brand, "brand_id"), _pick(load, "load_id"),
                         _pick(location, "location_id")) if t]
    terms = [t for t in q.lower().split() if t]
    items = [a for a in every if all(t(a) for t in tests) and all(w in _text(a) for w in terms)]
    ids = lambda attr: {getattr(a, attr) for a in every}  # noqa: E731 – keep inactive entries in use
    totals: dict[str, int] = {}
    for a in items:
        key = a.caliber.name if a.caliber else "(no caliber)"
        totals[key] = totals.get(key, 0) + (a.quantity or 0)
    used = lambda attr, rel: sorted({getattr(a, rel) for a in every if getattr(a, attr)},  # noqa: E731
                                    key=lambda x: (x.sort_order or 0, x.name.lower()))
    filtered = bool(terms or tests)
    return render(request, "ammo/list.html", {
        "items": items, "totals": totals, "edit": edit, "count_all": len(every),
        "q": q, "f_caliber": caliber, "f_brand": brand, "f_load": load, "f_location": location,
        "filtered": filtered,
        "filter_calibers": used("caliber_id", "caliber"), "filter_brands": used("brand_id", "brand_item"),
        "filter_loads": used("load_id", "load_item"), "filter_locations": used("location_id", "location"),
        "back_url": str(request.url.path) + (("?" + request.url.query) if request.url.query else ""),
        "calibers": [x for x in ordered(db, Caliber) if x.active or x.id in ids("caliber_id")],
        "brands": [b for b in ordered(db, AmmoBrand) if b.active or b.id in ids("brand_id")],
        "loads": [x for x in ordered(db, AmmoLoad) if x.active or x.id in ids("load_id")],
        "locations": [x for x in ordered(db, Location) if x.active or x.id in ids("location_id")]})


@router.post("")
async def create(request: Request, db: Session = Depends(get_db)):
    form = await request.form(max_files=20000, max_fields=20000)
    a = Ammo()
    _apply(a, form)
    db.add(a)
    db.commit()
    flash(request, "Ammo added.")
    return redirect(f"/ammo#ammo-{a.id}")


@router.post("/{aid}")
async def update(request: Request, aid: int, db: Session = Depends(get_db)):
    a = db.get(Ammo, aid)
    if not a:
        raise HTTPException(404)
    form = await request.form(max_files=20000, max_fields=20000)
    back = safe_path(str(form.get("back") or ""), "/ammo").split("#")[0]
    if "adjust" in form:
        # Quick adjust only ever changes the count. An empty box or a word does nothing (it used to fall
        # through to a full Save of a form that had no other fields, which blanked the whole entry).
        n = to_int(form.get("adjust"))
        if not n:
            flash(request, "Type a number to add (or a negative number to subtract), then click Apply.", "error")
            return redirect(f"{back}#ammo-{aid}")
        before = a.quantity or 0
        a.quantity = max(0, before + n)
        db.commit()
        flash(request, f"{_label(a)}: {before:,} → {a.quantity:,} rounds.")
        return redirect(f"{back}#ammo-{aid}")
    if "quantity" not in form or "brand_id" not in form:          # never save a form that doesn't carry the row's fields
        flash(request, "Nothing was changed.", "error")
        return redirect(back)
    _apply(a, form)
    db.commit()
    flash(request, f"{_label(a)} saved.")
    return redirect(f"{back}#ammo-{aid}")


def _label(a: Ammo) -> str:
    parts = [a.caliber.name if a.caliber else None, a.brand, a.load]
    return " ".join(p for p in parts if p) or "Ammo entry"


@router.post("/{aid}/delete")
async def delete(request: Request, aid: int, db: Session = Depends(get_db)):
    form = await request.form()
    a = db.get(Ammo, aid)
    if a:
        db.delete(a)
        db.commit()
        flash(request, "Ammo entry deleted.")
    return redirect(safe_path(str(form.get("back") or ""), "/ammo").split("#")[0])
