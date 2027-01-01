"""Duplicate serial number checks.

Serials are stored encrypted (with a random part), so the database can't compare them; they are
decrypted and compared here. "ABC-123" and "abc 123" count as the same serial. Two serials only
match when their manufacturers are the same, or when either manufacturer is unknown – different
makers can legitimately use the same number.
"""
import re
from dataclasses import dataclass
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from ..crypto import is_unreadable
from ..models import Accessory, Firearm


def no_serial(serial: Optional[str]) -> bool:
    """ "N/A" (any capitals or spaces) means the item has no serial number (4.6.2)."""
    return re.sub(r"\s", "", serial or "").upper() == "N/A"


def normalize(serial: Optional[str]) -> str:
    """The serial as compared for duplicates: letters and digits only. "" = no serial (blank or N/A),
    which the duplicate checks skip."""
    if no_serial(serial):
        return ""
    return re.sub(r"[^0-9A-Z]", "", (serial or "").upper())


def _mfr(name: Optional[str]) -> str:
    return re.sub(r"[^0-9a-z]", "", (name or "").lower())


@dataclass
class SerialEntry:
    key: tuple            # (table, id, field) – identifies the stored value
    kind: str             # "Firearm serial", "Sight/scope serial", …
    serial: str
    manufacturer: str
    owner: str            # what it belongs to, for messages
    url: str

    @property
    def norm(self) -> str:
        return normalize(self.serial)


def all_entries(db: Session) -> list[SerialEntry]:
    out = []
    from .inventory import all_accessories, firearms_once
    for f in firearms_once(db):
        label = f"{f.title} (record {f.record_number})" + (" – sold" if f.is_sold else "")
        url = f"/firearms/{f.id}"
        if f.serial_number:
            out.append(SerialEntry(("firearms", f.id, "serial_number"), "Firearm serial",
                                   f.serial_number, f.manufacturer_name, label, url))
        if f.optic_serial:
            out.append(SerialEntry(("firearms", f.id, "optic_serial"), "Sight/scope serial",
                                   f.optic_serial, f.optic_manufacturer_name, label, url))
        if f.light_serial:
            out.append(SerialEntry(("firearms", f.id, "light_serial"), "Light/laser serial",
                                   f.light_serial, f.light_manufacturer_name, label, url))
    for a in all_accessories(db):
        if a.serial_number:
            out.append(SerialEntry(("accessories", a.id, "serial_number"), "Accessory serial",
                                   a.serial_number, a.manufacturer or "", f"Accessory “{a.name}”",
                                   "/accessories"))
    return [e for e in out if e.norm and not is_unreadable(e.serial)]


def _same_maker(a: str, b: str) -> bool:
    a, b = _mfr(a), _mfr(b)
    return not a or not b or a == b


def conflicts(db: Session, candidates: Iterable[SerialEntry]) -> list[tuple[SerialEntry, SerialEntry]]:
    """(new value, existing value) pairs that look like the same serial."""
    candidates = [c for c in candidates if c.norm and not is_unreadable(c.serial)]
    if not candidates:
        return []
    mine = {c.key for c in candidates}
    existing = [e for e in all_entries(db) if e.key not in mine]
    found = []
    for i, c in enumerate(candidates):
        for e in existing + candidates[i + 1:]:
            if e.norm == c.norm and _same_maker(c.manufacturer, e.manufacturer):
                found.append((c, e))
    return found


def duplicate_groups(db: Session) -> list[list[SerialEntry]]:
    """Existing duplicates, for the Admin page."""
    by_norm: dict[str, list[SerialEntry]] = {}
    for e in all_entries(db):
        by_norm.setdefault(e.norm, []).append(e)
    groups = []
    for entries in by_norm.values():
        if len(entries) < 2:
            continue
        # keep the entries that match at least one other by manufacturer rule
        group = [e for e in entries
                 if any(o is not e and _same_maker(e.manufacturer, o.manufacturer) for o in entries)]
        if len(group) > 1:
            groups.append(group)
    groups.sort(key=lambda g: g[0].norm)
    return groups
