"""Detect a changed FIT_ENCRYPTION_KEY instead of silently showing unreadable serials."""
import logging

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from ..crypto import can_decrypt, key_fingerprint
from ..models import AppMeta, Firearm

log = logging.getLogger("fit.keycheck")
STATUS = {"ok": True, "message": ""}
ENCRYPTED = ("serial_number", "optic_serial", "light_serial")


def _raw_tokens(db: Session, limit: int = 50) -> list[str]:
    cols = ", ".join(ENCRYPTED)
    rows = db.execute(text(f"SELECT {cols} FROM firearms LIMIT {int(limit)}")).all()
    rows += db.execute(text(f"SELECT serial_number FROM accessories LIMIT {int(limit)}")).all()
    return [v for r in rows for v in r if v]


def check(db: Session) -> dict:
    fp = key_fingerprint()
    meta = db.get(AppMeta, "encryption_key_check")
    tokens = _raw_tokens(db)
    readable = sum(1 for t in tokens if can_decrypt(t))
    if meta and meta.value != fp and not tokens:
        meta.value = fp  # empty database: start fresh with the current key
        db.commit()
        ok = True
    elif meta and meta.value != fp:
        ok = False
    elif tokens and readable == 0:
        ok = False
    else:
        ok = True
        if not meta:
            db.add(AppMeta(key="encryption_key_check", value=fp))
            db.commit()
    STATUS["ok"] = ok
    STATUS["message"] = "" if ok else (
        "FIT can't read the serial numbers saved in this database: the encryption key is "
        "different from the one they were saved with. Nothing has been changed. "
        + ("Restore the original key (see README → Docker secrets)."
           if not _desktop() else
           "Contact support / see README → Windows app → Encryption key (the Mac and Linux apps work the same way)."))
    if not ok:
        log.error("Encryption key mismatch: %d of %d sampled values readable", readable, len(tokens))
    elif tokens and readable < len(tokens):
        log.warning("%d of %d sampled encrypted values are unreadable", len(tokens) - readable,
                    len(tokens))
    return STATUS


def _desktop() -> bool:
    from ..config import settings
    return settings.is_desktop


def report(db: Session) -> dict:
    """Per-field counts for Admin: readable, unreadable (wrong key), and the message saved as a serial."""
    from ..crypto import UNREADABLE, decrypt
    cols = ", ".join(ENCRYPTED)
    out = {"readable": 0, "unreadable": 0, "message_saved": 0, "records": []}
    for row in db.execute(text(f"SELECT id, record_number, {cols} FROM firearms ORDER BY record_number")):
        bad = []
        for name, tok in zip(ENCRYPTED, row[2:]):
            if not tok:
                continue
            if not can_decrypt(tok):
                out["unreadable"] += 1
                bad.append(name)
            elif decrypt(tok).startswith("[unreadable"):
                out["message_saved"] += 1
                bad.append(name + " (message saved)")
            else:
                out["readable"] += 1
        if bad:
            out["records"].append({"id": row[0], "record_number": row[1], "fields": bad})
    for aid, name, tok in db.execute(text("SELECT id, name, serial_number FROM accessories "
                                          "WHERE serial_number IS NOT NULL ORDER BY name")):
        if not can_decrypt(tok):
            out["unreadable"] += 1
            out["records"].append({"id": None, "record_number": f"Accessory: {name}",
                                   "fields": ["serial_number"]})
        elif decrypt(tok).startswith("[unreadable"):
            out["message_saved"] += 1
        else:
            out["readable"] += 1
    return out
