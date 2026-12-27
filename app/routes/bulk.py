"""Bulk edit (FIT 2.4): change one or more fields on many firearms or accessories at once.

Firearms list / Accessories list: tick the rows (or the box in the heading for all shown), then
Edit selected. Every field starts at "Leave as it is"; only the fields you change are changed.
Each change is recorded in the audit log like an ordinary edit.
"""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..audit import log_event
from ..db import get_db
from ..lookups import KINDS, ordered
from ..models import Accessory, AccessoryCategory, Firearm, Location
from ..web import flash, redirect, render

router = APIRouter(prefix="/bulk")

KEEP, CLEAR = "", "__none__"
MAX_ITEMS = 2000

# (field, label, options slug or kind)  – kind "lookup" uses the drop-down list
FIREARM_FIELDS = [
    ("location_id", "Storage location", "locations"),
    ("style_id", "Style", "styles"),
    ("caliber_id", "Caliber / gauge", "calibers"),
    ("finish_id", "Finish", "finishes"),
    ("action_id", "Action", "actions"),
    ("grip_material_id", "Grip / stock material", "grip-materials"),
]
ACCESSORY_FIELDS = [("location_id", "Location", Location), ("category_id", "Category", AccessoryCategory)]


def _ids(raw) -> list[int]:
    out = []
    for v in raw:
        for part in str(v).split(","):
            if part.strip().isdigit():
                out.append(int(part))
    return list(dict.fromkeys(out))[:MAX_ITEMS]


def _items(db, kind: str, ids):
    model = Firearm if kind == "firearms" else Accessory
    rows = db.query(model).filter(model.id.in_(ids)).all() if ids else []
    order = {i: n for n, i in enumerate(ids)}
    return sorted(rows, key=lambda r: order.get(r.id, 0))


def _ctx(db, kind, items, back):
    if kind == "firearms":
        fields = [(f, label, ordered(db, KINDS[slug].model, active_only=True)) for f, label, slug in FIREARM_FIELDS]
    else:
        fields = [(f, label, ordered(db, model, active_only=True)) for f, label, model in ACCESSORY_FIELDS]
    return {"kind": kind, "items": items, "fields": fields, "back": back, "KEEP": KEEP, "CLEAR": CLEAR,
            "title": "firearms" if kind == "firearms" else "accessories"}


def _back(kind, raw: str) -> str:
    base = "/firearms" if kind == "firearms" else "/accessories"
    return raw if raw.startswith(base) and not raw.startswith("//") else base


@router.get("/{kind}")
def bulk_form(request: Request, kind: str, back: str = "", db: Session = Depends(get_db)):
    if kind not in ("firearms", "accessories"):
        return redirect("/")
    ids = _ids(request.query_params.getlist("ids"))
    items = _items(db, kind, ids)
    if not items:
        flash(request, "Tick the items to change first.", "warn")
        return redirect(_back(kind, back))
    return render(request, "bulk.html", _ctx(db, kind, items, _back(kind, back)))


@router.post("/{kind}")
async def bulk_apply(request: Request, kind: str, db: Session = Depends(get_db)):
    if kind not in ("firearms", "accessories"):
        return redirect("/")
    form = await request.form()
    back = _back(kind, form.get("back") or "")
    items = _items(db, kind, _ids(form.getlist("ids")))
    fields = [f for f, *_ in (FIREARM_FIELDS if kind == "firearms" else ACCESSORY_FIELDS)]
    changes, labels = {}, []
    for f in fields:
        v = form.get(f, KEEP)
        if v == CLEAR:
            changes[f] = None
        elif v and v.isdigit():
            changes[f] = int(v)
    if kind == "firearms":
        cg = form.get("condition_grade_mode")
        if cg == "set":
            changes["condition_grade"] = (form.get("condition_grade") or "").strip()[:100] or None
        if form.get("cr_eligible") in ("yes", "no"):
            changes["cr_eligible"] = form.get("cr_eligible") == "yes"
    note = (form.get("add_note") or "").strip()
    if not items or (not changes and not note):
        flash(request, "Nothing was changed – choose at least one new value.", "warn")
        return redirect(back)
    for it in items:
        for f, v in changes.items():
            setattr(it, f, v)
        if note:
            it.notes = (it.notes + "\n" if it.notes else "") + note
    labels = [f.replace("_id", "").replace("_", " ") for f in changes] + (["notes (added)"] if note else [])
    what = ", ".join(labels)
    log_event(db, "bulk-edit", f"{len(items)} {kind}: changed {what}")
    db.commit()
    flash(request, f"Changed {what} on {len(items)} {kind if len(items) != 1 else kind[:-1]}.")
    return redirect(back)
