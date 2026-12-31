"""Item history: where an accessory, or a firearm's sight/scope or light/laser, has been.

Entries are written when an item is added, moved (location or firearm), split, taken off a firearm
(Move to storage) or put on one (Install on firearm). They follow the item across those moves, and
travel with Transfer files. History from before this feature is rebuilt once from the audit log.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..models import (Accessory, AccessoryPhoto, AppMeta, AuditLog, Firearm, ItemHistory, LightManufacturer, LightModel,
                      Location, OpticManufacturer, OpticModel)

SLOT_NAMES = {"optic": "sight/scope", "light": "light/laser"}


def firearm_label(f: Optional[Firearm]) -> str:
    return f"{f.title} ({f.record_number})" if f else ""


def where_accessory(a: Accessory) -> str:
    """'Gun Safe', 'Glock 19 (004)', 'Glock 19 (004) – Gun Safe' or 'no location'."""
    loc = a.effective_location
    if a.firearm:
        own = a.location and (not a.firearm.location or a.location.id != a.firearm.location.id)
        return firearm_label(a.firearm) + (f" – {a.location.name}" if own else "")
    return loc.name if loc else "no location"


def where_mounted(f: Firearm, slot: str) -> str:
    loc = getattr(f, f"{slot}_location")
    return firearm_label(f) + (f" – {loc.name}" if loc and (not f.location or loc.id != f.location.id) else "")


def note(db: Session, text: str, *, accessory: Optional[Accessory] = None, firearm: Optional[Firearm] = None,
         slot: Optional[str] = None, at: Optional[datetime] = None) -> None:
    db.add(ItemHistory(text=text[:400], at=at or datetime.now(timezone.utc),
                       accessory_id=accessory.id if accessory else None,
                       firearm_id=firearm.id if firearm and slot else None, slot=slot if firearm else None))


def for_accessory(db: Session, aid: int) -> list[ItemHistory]:
    return db.query(ItemHistory).filter(ItemHistory.accessory_id == aid).order_by(ItemHistory.at, ItemHistory.id).all()


def for_mounted(db: Session, fid: int, slot: str) -> list[ItemHistory]:
    return (db.query(ItemHistory).filter(ItemHistory.firearm_id == fid, ItemHistory.slot == slot,
                                         ItemHistory.accessory_id.is_(None))
            .order_by(ItemHistory.at, ItemHistory.id).all())


def copy_history(db: Session, from_aid: int, to: Accessory) -> None:
    """A split-off row starts with the same past as the row it came from."""
    for h in for_accessory(db, from_aid):
        db.add(ItemHistory(at=h.at, accessory_id=to.id, text=h.text))


# ---------------------------------------------------------------- swap: firearm <-> storage
def _find_or_make_model(db: Session, slot: str, manufacturer: str, model: str):
    """The sight/light model for these names, adding the manufacturer/model to the lists if needed."""
    manufacturer, model = (manufacturer or "").strip(), (model or "").strip()
    if not model and not manufacturer:
        return None
    MfrCls, ModelCls, fk = ((OpticManufacturer, OpticModel, "optic_manufacturer_id") if slot == "optic"
                            else (LightManufacturer, LightModel, "light_manufacturer_id"))
    mname = manufacturer or "Unknown"
    mfr = next((m for m in db.query(MfrCls).all() if m.name.lower() == mname.lower()), None)
    if not mfr:
        mfr = MfrCls(name=mname)
        db.add(mfr)
        db.flush()
    mdl_name = model or "(model not recorded)"
    mdl = next((m for m in db.query(ModelCls).filter(getattr(ModelCls, fk) == mfr.id).all()
                if m.name.lower() == mdl_name.lower()), None)
    if not mdl:
        mdl = ModelCls(name=mdl_name, **{fk: mfr.id})
        db.add(mdl)
        db.flush()
    return mdl


def _clear_slot(f: Firearm, slot: str) -> None:
    for col in ("model_id", "serial", "cost", "name", "location_id", "notes", "category_id"):
        setattr(f, f"{slot}_{col}", None)
    if slot == "optic":
        f.sight_type_id = None


def move_to_storage(db: Session, f: Firearm, slot: str, location_id: Optional[int],
                    note_text: str = "") -> Accessory:
    """Take a firearm's sight/scope or light/laser off and keep it as an accessory in storage."""
    kind = "Sight / Scope" if slot == "optic" else "Light / Laser"
    model = getattr(f, f"{slot}_model")
    detail = f.sight_type.name if slot == "optic" and f.sight_type else ""
    notes = " · ".join(x for x in (getattr(f, f"{slot}_notes") or "", f"Sight type: {detail}" if detail else "") if x)
    a = Accessory(name=getattr(f, f"{slot}_name") or kind,
                  category_id=getattr(f, f"{slot}_category_id"),
                  manufacturer=(model.optic_manufacturer.name if slot == "optic" else model.light_manufacturer.name)
                  if model else None,
                  model=model.name if model else None,
                  serial_number=getattr(f, f"{slot}_serial"), cost=getattr(f, f"{slot}_cost"), quantity=1,
                  location_id=location_id, firearm_id=None, notes=notes or None)
    db.add(a)
    db.flush()
    # its history and its photos come along
    db.query(ItemHistory).filter(ItemHistory.firearm_id == f.id, ItemHistory.slot == slot,
                                 ItemHistory.accessory_id.is_(None)).update(
        {"accessory_id": a.id, "firearm_id": None, "slot": None}, synchronize_session=False)
    for p in f.mounted_photos(slot):
        p.firearm_id, p.slot, p.accessory_id = None, None, a.id
    db.flush()
    db.expire(f, ["slot_photos"])
    loc = db.get(Location, location_id) if location_id else None
    note(db, f"Taken off {firearm_label(f)} (was its {SLOT_NAMES[slot]}) – moved to "
             f"{loc.name if loc else 'storage (no location)'}" + (f". {note_text}" if note_text else ""), accessory=a)
    _clear_slot(f, slot)
    return a


def install(db: Session, a: Accessory, f: Firearm, slot: str, *, sight_type_id: Optional[int] = None,
            manufacturer: Optional[str] = None, model: Optional[str] = None,
            old_to_location_id: Optional[int] = None) -> Optional[Accessory]:
    """Put an accessory on a firearm as its sight/scope or light/laser. If the firearm already has one,
    that one is moved to storage first (returned). One of a quantity is split off."""
    replaced = None
    has_one = (getattr(f, f"{slot}_model_id") or getattr(f, f"{slot}_serial")
               or getattr(f, f"{slot}_cost") is not None or getattr(f, f"{slot}_name"))
    if has_one:
        replaced = move_to_storage(db, f, slot, old_to_location_id,
                                   note_text=f"Replaced by {a.name}" + (f" ({a.serial_number})" if a.serial_number else ""))
    item = a
    if a.qty > 1:                                   # take one off the quantity row
        item = Accessory(name=a.name, category_id=a.category_id, manufacturer=a.manufacturer, model=a.model,
                         cost=a.cost, quantity=1, location_id=a.location_id, notes=a.notes)
        db.add(item)
        db.flush()
        copy_history(db, a.id, item)
        a.quantity = a.qty - 1
    was = where_accessory(item)
    mdl = _find_or_make_model(db, slot, manufacturer if manufacturer is not None else item.manufacturer,
                              model if model is not None else item.model)
    kind = "Sight / Scope" if slot == "optic" else "Light / Laser"
    setattr(f, f"{slot}_model_id", mdl.id if mdl else None)
    setattr(f, f"{slot}_serial", item.serial_number)
    setattr(f, f"{slot}_cost", item.cost)
    setattr(f, f"{slot}_name", item.name if item.name and item.name != kind else None)
    setattr(f, f"{slot}_category_id", item.category_id)
    setattr(f, f"{slot}_notes", item.notes)
    setattr(f, f"{slot}_location_id", None)       # same as the firearm
    if slot == "optic":
        f.sight_type_id = sight_type_id
    note(db, f"Installed on {firearm_label(f)} as its {SLOT_NAMES[slot]} (was at {was})", accessory=item)
    db.flush()
    db.query(ItemHistory).filter(ItemHistory.accessory_id == item.id).update(
        {"accessory_id": None, "firearm_id": f.id, "slot": slot}, synchronize_session=False)
    # its photos come along too (4.6 – they used to be lost here)
    db.query(AccessoryPhoto).filter(AccessoryPhoto.accessory_id == item.id).update(
        {"accessory_id": None, "firearm_id": f.id, "slot": slot}, synchronize_session=False)
    db.flush()
    db.expire(item, ["photos"])
    db.expire(f, ["slot_photos"])
    db.delete(item)
    return replaced


# ---------------------------------------------------------------- history from before this feature
def backfill_once(db: Session) -> int:
    """Build history for existing items from the audit log (once per copy of FIT)."""
    flag = db.get(AppMeta, "history_backfilled")
    if flag and flag.value == "1":
        return 0
    locs = {l.id: l.name for l in db.query(Location).all()}
    fas = {f.id: firearm_label(f) for f in db.query(Firearm).all()}
    acc_ids = {a.id for a in db.query(Accessory).all()}
    fa_ids = set(fas)

    def place(fid, lid):
        bits = [fas.get(fid, "a firearm no longer listed") if fid else "", locs.get(lid, "") if lid else ""]
        txt = " – ".join(b for b in bits if b)
        return txt or "no location"

    n = 0
    rows = (db.query(AuditLog).filter(or_(AuditLog.table_name == "accessories", AuditLog.table_name == "firearms"),
                                      AuditLog.action.in_(("create", "update")))
            .order_by(AuditLog.timestamp, AuditLog.id).all())
    for r in rows:
        before, after = r.before or {}, r.after or {}
        if r.table_name == "accessories" and r.record_id in acc_ids:
            if r.action == "create":
                db.add(ItemHistory(at=r.timestamp, accessory_id=r.record_id,
                                   text=f"Added – at {place(after.get('firearm_id'), after.get('location_id'))}"))
                n += 1
            elif "firearm_id" in after or "location_id" in after:
                old_f = before.get("firearm_id", after.get("firearm_id")) if "firearm_id" in after else None
                db.add(ItemHistory(at=r.timestamp, accessory_id=r.record_id,
                                   text=f"Moved"
                                        + (f" from {place(before.get('firearm_id'), before.get('location_id'))}"
                                           if ("firearm_id" in before or "location_id" in before) else "")
                                        + f" to {place(after.get('firearm_id', old_f), after.get('location_id'))}"))
                n += 1
        elif r.table_name == "firearms" and r.record_id in fa_ids:
            for slot in ("optic", "light"):
                if r.action == "create" and (after.get(f"{slot}_model_id") or after.get(f"{slot}_serial")):
                    db.add(ItemHistory(at=r.timestamp, firearm_id=r.record_id, slot=slot,
                                       text=f"Recorded on {fas[r.record_id]}"))
                    n += 1
                elif r.action == "update" and f"{slot}_model_id" in after and after.get(f"{slot}_model_id") \
                        and before.get(f"{slot}_model_id") != after.get(f"{slot}_model_id"):
                    db.add(ItemHistory(at=r.timestamp, firearm_id=r.record_id, slot=slot,
                                       text=f"{'Changed' if before.get(f'{slot}_model_id') else 'Added'} on the firearm's form"))
                    n += 1
                elif r.action == "update" and f"{slot}_location_id" in after:
                    db.add(ItemHistory(at=r.timestamp, firearm_id=r.record_id, slot=slot,
                                       text=f"Moved to {locs.get(after.get(f'{slot}_location_id'), 'the firearm’s location')}"))
                    n += 1
    if flag:
        flag.value = "1"
    else:
        db.add(AppMeta(key="history_backfilled", value="1"))
    db.commit()
    return n
