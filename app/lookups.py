"""Drop-down list helpers: registry, options, get-or-create, usage counts, merge."""
from dataclasses import dataclass
from typing import Optional, Type

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .models import (
    AccessoryCategory, Action, AmmoBrand, AmmoLoad, AppMeta, Base, Caliber, Finish, GripMaterial, LightManufacturer, LightModel, Location,
    Manufacturer, OpticManufacturer, OpticModel, Seller, SightType, Style, ThreadSize,
)


@dataclass(frozen=True)
class LookupKind:
    slug: str
    model: Type
    label: str
    workbook: str  # Index_Lists header in the workbook (for reference)


KINDS: dict[str, LookupKind] = {k.slug: k for k in [
    LookupKind("styles", Style, "Style (Type)", "Type"),
    LookupKind("manufacturers", Manufacturer, "Manufacturer", "Manufacturer"),
    LookupKind("finishes", Finish, "Finish", "Finish"),
    LookupKind("calibers", Caliber, "Caliber / Gauge", "Caliber/Gauge"),
    LookupKind("actions", Action, "Action", "Action"),
    LookupKind("grip-materials", GripMaterial, "Grip / Stock Material", "Grip/Stock Material"),
    LookupKind("locations", Location, "Storage Location", "Location"),
    LookupKind("sellers", Seller, "Purchased From", "Purchased From"),
    LookupKind("sight-types", SightType, "Sights", "Sights"),
    LookupKind("optic-manufacturers", OpticManufacturer, "Sight / Scope Manufacturer",
               "Sight/Scope Manufacturer"),
    LookupKind("optic-models", OpticModel, "Sight / Scope Model", "Sight/Scope Model Number"),
    LookupKind("thread-sizes", ThreadSize, "Threaded Barrel Size and Thread",
               "Threaded Barrel Size and Thread"),
    LookupKind("light-manufacturers", LightManufacturer, "Light / Laser Manufacturer",
               "Light/Laser Manufacturer"),
    LookupKind("light-models", LightModel, "Light / Laser Model", "Light/Laser Model"),
    LookupKind("accessory-categories", AccessoryCategory, "Accessory Category",
               "Accessory Category"),
    LookupKind("ammo-brands", AmmoBrand, "Ammo Brand", "Ammo Brand"),
    LookupKind("ammo-loads", AmmoLoad, "Ammo Load (grain / type)", "Ammo Load"),
]}

# Child list -> (parent id column, parent model, parent slug)
PARENTS = {
    OpticModel: ("optic_manufacturer_id", OpticManufacturer, "optic-manufacturers"),
    LightModel: ("light_manufacturer_id", LightManufacturer, "light-manufacturers"),
}
CHILDREN = {parent: child for child, (_, parent, _) in PARENTS.items()}
# Lists with one extra text column: model -> (attribute, label)
EXTRA_FIELDS = {
    Seller: ("city_state", "City / State"),
    ThreadSize: ("description", "Common Calibers / Platforms"),
}

# Lists with yes/no boxes (4.8): model -> [(attribute, label)]
FLAG_FIELDS = {
    AccessoryCategory: [("is_sight", "Is this a Sight / Scope"), ("is_light", "Is this a Light / Laser")],
}


def guess_flags(name: str) -> dict:
    """For a new accessory category: tick Sight / Scope or Light / Laser when the name says so."""
    n = (name or "").lower()
    light = any(w in n for w in ("light", "laser"))
    sight = not light and any(w in n for w in ("optic", "sight", "scope", "red dot", "reddot"))
    return {"is_sight": sight, "is_light": light}


DEFAULT_STYLES = ["Pistol", "Revolver", "Rifle", "Shotgun", "PCC"]
DEFAULT_ACCESSORY_CATEGORIES = ["Case", "Holster", "Laser", "Light", "Magazine", "Optic", "Sling"]

# From Thread_Barrel.xlsx
DEFAULT_THREAD_SIZES = [
    (".578x28", ".45 ACP, 10mm Auto"),
    ("1/2x28", "9mm Luger, 5.7x28mm, .22 LR, .17 HMR, .223 Rem / 5.56 NATO"),
    ("1/2x36", "9mm Pistol Caliber Carbines (PCCs)"),
    ("11/16x24", ".350 Legend, .400 Legend, .450 Bushmaster, .375 cal"),
    ("3/4x24", ".338 Lapua, .375 cal, .45-70, and heavy magnum rifles"),
    ("5/8x24", ".300 BLK, .308 Win / 7.62 NATO, 6.5 Creedmoor, 6mm ARC, .243 Win"),
    ("9/16x24", ".40 S&W, some 10mm Auto"),
    ("M13.5x1 LH", "9mm Luger (European factory barrels)"),
    ("M14x1 LH", "AK-47, AKM (7.62x39mm)"),
    ("M16x1 LH", ".45 ACP (European factory barrels)"),
    ("M24x1.5", "AK-74, AK-100 series"),
]


def clean(name: Optional[str]) -> str:
    return " ".join(str(name or "").split()) if name is not None else ""


def ordered(db: Session, model, *, active_only=False, include_id: Optional[int] = None):
    stmt = select(model)
    rows = db.scalars(stmt).unique().all()
    if active_only:
        rows = [r for r in rows if r.active or r.id == include_id]
    return sorted(rows, key=lambda r: (r.sort_order or 0, r.name.lower()))


def find_by_name(db: Session, model, name: str, **scope):
    stmt = select(model).where(func.lower(model.name) == clean(name).lower())
    for k, v in scope.items():
        stmt = stmt.where(getattr(model, k) == v)
    return db.scalars(stmt).unique().first()


def get_or_create(db: Session, model, name: str, **extra):
    name = clean(name)
    if not name:
        return None
    scope = {}
    if model in PARENTS:
        col = PARENTS[model][0]
        scope[col] = extra[col]
    obj = find_by_name(db, model, name, **scope)
    if obj:
        if not obj.active:
            obj.active = True
        return obj
    obj = model(name=name, active=True, sort_order=0, **extra)
    db.add(obj)
    db.flush()
    return obj


def seed_defaults(db: Session) -> None:
    if db.scalar(select(func.count()).select_from(Style)) == 0:
        for i, n in enumerate(DEFAULT_STYLES, start=1):
            db.add(Style(name=n, active=True, sort_order=i))
        db.commit()
    # Accessory categories and thread sizes are filled in once (so deleting entries later sticks).
    if not db.get(AppMeta, "accessory_categories_seeded"):
        for n in DEFAULT_ACCESSORY_CATEGORIES:
            if not find_by_name(db, AccessoryCategory, n):
                db.add(AccessoryCategory(name=n, active=True, sort_order=0, **guess_flags(n)))
        db.add(AppMeta(key="accessory_categories_seeded", value="1"))
        db.commit()
    if not db.get(AppMeta, "thread_sizes_seeded"):
        if db.scalar(select(func.count()).select_from(ThreadSize)) == 0:
            for n, d in DEFAULT_THREAD_SIZES:
                db.add(ThreadSize(name=n, description=d, active=True, sort_order=0))
        db.add(AppMeta(key="thread_sizes_seeded", value="1"))
        db.commit()


def _referencing_columns(model) -> list:
    """Every (table, column) whose foreign key points at this lookup table."""
    out = []
    for table in Base.metadata.sorted_tables:
        for fk in table.foreign_keys:
            if fk.column.table is model.__table__:
                out.append((table, fk.parent))
    return out


def usage_counts(db: Session, model) -> dict[int, int]:
    counts: dict[int, int] = {}
    for table, col in _referencing_columns(model):
        for value, n in db.execute(select(col, func.count()).group_by(col)).all():
            if value is not None:
                counts[value] = counts.get(value, 0) + n
    return counts


def merge(db: Session, model, source_id: int, target_id: int) -> None:
    """Point every record using `source` at `target`, then delete `source`."""
    if source_id == target_id:
        return
    source = db.get(model, source_id)
    target = db.get(model, target_id)
    if not source or not target:
        raise ValueError("Entry not found")
    if model in CHILDREN:
        # Move the manufacturer's models; merge model names that already exist under the target.
        child = CHILDREN[model]
        col = PARENTS[child][0]
        for om in list(db.scalars(select(child).where(getattr(child, col) == source_id)).unique()):
            twin = find_by_name(db, child, om.name, **{col: target_id})
            if twin:
                merge(db, child, om.id, twin.id)
            else:
                setattr(om, col, target_id)
        db.flush()
    for table, col in _referencing_columns(model):
        db.execute(update(table).where(col == source_id).values({col.name: target_id}))
    if model in EXTRA_FIELDS:
        attr = EXTRA_FIELDS[model][0]
        if not getattr(target, attr) and getattr(source, attr):
            setattr(target, attr, getattr(source, attr))
    db.delete(source)
    db.flush()
