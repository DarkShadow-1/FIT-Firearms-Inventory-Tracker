from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..lookups import (
    EXTRA_FIELDS, FLAG_FIELDS, KINDS, PARENTS, guess_flags, clean, find_by_name, get_or_create, merge, ordered, usage_counts,
)
from ..web import flash, redirect, render, s, to_int

router = APIRouter(prefix="/lists")


def _kind(slug: str):
    k = KINDS.get(slug)
    if not k:
        raise HTTPException(404)
    return k


def _parent_name(obj) -> str:
    col = PARENTS[type(obj)][0]
    return getattr(obj, col[:-3]).name  # optic_manufacturer_id -> optic_manufacturer


@router.get("")
def index(request: Request, db: Session = Depends(get_db)):
    rows = []
    for k in KINDS.values():
        items = ordered(db, k.model)
        rows.append((k, len(items), sum(1 for i in items if i.active)))
    rows.sort(key=lambda r: r[0].label.lower())   # A–Z
    return render(request, "lists/index.html", {"rows": rows})


@router.get("/{slug}")
def kind_view(request: Request, slug: str, db: Session = Depends(get_db)):
    k = _kind(slug)
    items = ordered(db, k.model)
    ctx = {"k": k, "items": items, "usage": usage_counts(db, k.model),
           "parents": [], "parent_label": "", "parent_name": None,
           "extra_attr": None, "extra_label": None}
    if k.model in PARENTS:
        items.sort(key=lambda m: (_parent_name(m).lower(), m.sort_order or 0, m.name.lower()))
        ctx.update(parents=ordered(db, PARENTS[k.model][1]),
                   parent_label=KINDS[PARENTS[k.model][2]].label, parent_name=_parent_name)
    if k.model in EXTRA_FIELDS:
        ctx.update(extra_attr=EXTRA_FIELDS[k.model][0], extra_label=EXTRA_FIELDS[k.model][1])
    ctx["flags"] = FLAG_FIELDS.get(k.model, [])
    return render(request, "lists/kind.html", ctx)


def _flags(k, form, name: str) -> dict:
    """The yes/no boxes of a list entry (4.8). A form that shows them sends flags=1; without it
    (older callers) the name decides."""
    if k.model not in FLAG_FIELDS:
        return {}
    if form.get("flags"):
        return {attr: form.get(attr) in ("on", "1", "true") for attr, _ in FLAG_FIELDS[k.model]}
    return guess_flags(name)


class ListInputError(ValueError):
    """Something missing in a list form, worded for the person (4.1)."""
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _extra(k, form) -> dict:
    out = {}
    if k.model in EXTRA_FIELDS:
        attr = EXTRA_FIELDS[k.model][0]
        out[attr] = s(form.get(attr)) or s(form.get("extra"))
    if k.model in PARENTS:
        col, _, pslug = PARENTS[k.model]
        pid = to_int(form.get("parent_id")) or to_int(form.get(col))
        if not pid:
            raise ListInputError(f"Pick the {KINDS[pslug].label} first.")
        out[col] = pid
    return out


def _payload(k, obj) -> dict:
    out = {"id": obj.id, "name": obj.name}
    if k.model in EXTRA_FIELDS:
        out["extra"] = getattr(obj, EXTRA_FIELDS[k.model][0]) or ""
        out["city_state"] = out["extra"]
    if k.model in PARENTS:
        out["parent_id"] = obj.parent_id
        out["optic_manufacturer_id"] = obj.parent_id  # kept for older scripts
    for attr, _ in FLAG_FIELDS.get(k.model, []):
        out[attr] = bool(getattr(obj, attr))
    return out


def _set_extra(k, obj, extra: dict, only_if_empty: bool) -> None:
    if k.model in EXTRA_FIELDS:
        attr = EXTRA_FIELDS[k.model][0]
        if extra.get(attr) and (not only_if_empty or not getattr(obj, attr)):
            setattr(obj, attr, extra[attr])


@router.post("/{slug}/add")
async def add(request: Request, slug: str, db: Session = Depends(get_db)):
    k = _kind(slug)
    form = await request.form(max_files=20000, max_fields=20000)
    name = clean(form.get("name"))
    try:
        extra = _extra(k, form)
    except ValueError as e:
        flash(request, str(e), "error")
        return redirect(f"/lists/{slug}")
    if name:
        obj = get_or_create(db, k.model, name, **extra)
        _set_extra(k, obj, extra, only_if_empty=False)
        for attr, v in _flags(k, form, name).items():
            setattr(obj, attr, v)
        db.commit()
        flash(request, f"Added “{name}”.")
    return redirect(f"/lists/{slug}")


@router.post("/{slug}/quick-add")
async def quick_add(request: Request, slug: str, db: Session = Depends(get_db)):
    """Used by “+ Add new…” on the firearm form. Returns the new (or existing) entry."""
    k = _kind(slug)
    form = await request.form(max_files=20000, max_fields=20000)
    name = clean(form.get("name"))
    if not name:
        return JSONResponse({"error": "Enter a name."}, status_code=400)
    try:
        extra = _extra(k, form)
    except ListInputError as e:
        return JSONResponse({"error": e.message}, status_code=400)
    scope = {PARENTS[k.model][0]: extra[PARENTS[k.model][0]]} if k.model in PARENTS else {}
    existed = find_by_name(db, k.model, name, **scope)
    obj = get_or_create(db, k.model, name, **extra)
    _set_extra(k, obj, extra, only_if_empty=True)
    if not existed:                      # a new entry takes the boxes ticked in the dialog
        for attr, v in _flags(k, form, name).items():
            setattr(obj, attr, v)
    db.commit()
    return JSONResponse(_payload(k, obj))


@router.post("/{slug}/merge")
async def merge_entries(request: Request, slug: str, db: Session = Depends(get_db)):
    k = _kind(slug)
    form = await request.form(max_files=20000, max_fields=20000)
    src, dst = to_int(form.get("source_id")), to_int(form.get("target_id"))
    if not src or not dst or src == dst:
        flash(request, "Pick two different entries to merge.", "error")
        return redirect(f"/lists/{slug}")
    a, b = db.get(k.model, src), db.get(k.model, dst)
    if k.model in PARENTS and a and b and a.parent_id != b.parent_id:
        flash(request, "Models can only be merged within the same manufacturer.", "error")
        return redirect(f"/lists/{slug}")
    try:
        merge(db, k.model, src, dst)
        db.commit()
    except ValueError as e:
        db.rollback()
        flash(request, str(e), "error")
        return redirect(f"/lists/{slug}")
    flash(request, f"Merged “{a.name}” into “{b.name}”. Every record now uses “{b.name}”.")
    return redirect(f"/lists/{slug}")


@router.post("/{slug}/{item_id}")
async def update(request: Request, slug: str, item_id: int, db: Session = Depends(get_db)):
    k = _kind(slug)
    obj = db.get(k.model, item_id)
    if not obj:
        raise HTTPException(404)
    form = await request.form(max_files=20000, max_fields=20000)
    name = clean(form.get("name"))
    if name and name != obj.name:
        scope = {PARENTS[k.model][0]: obj.parent_id} if k.model in PARENTS else {}
        twin = find_by_name(db, k.model, name, **scope)
        if twin and twin.id != obj.id:
            flash(request, f"“{name}” already exists. Use Merge to combine the two entries.", "error")
            return redirect(f"/lists/{slug}")
        obj.name = name
    obj.sort_order = to_int(form.get("sort_order")) or 0
    obj.active = form.get("active") == "on"
    if k.model in EXTRA_FIELDS:
        attr = EXTRA_FIELDS[k.model][0]
        setattr(obj, attr, s(form.get(attr)))
    for attr, v in _flags(k, form, obj.name).items() if form.get("flags") else ():
        setattr(obj, attr, v)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        flash(request, "Could not save – that name is already used.", "error")
    return redirect(f"/lists/{slug}#item-{item_id}")


@router.post("/{slug}/{item_id}/delete")
def delete(request: Request, slug: str, item_id: int, db: Session = Depends(get_db)):
    k = _kind(slug)
    obj = db.get(k.model, item_id)
    if not obj:
        raise HTTPException(404)
    if usage_counts(db, k.model).get(item_id):
        flash(request, f"“{obj.name}” is in use. Merge it into another entry or mark it inactive.",
              "error")
        return redirect(f"/lists/{slug}")
    db.delete(obj)
    db.commit()
    flash(request, f"Deleted “{obj.name}”.")
    return redirect(f"/lists/{slug}")
