"""Automatic audit log: every insert/update/delete is recorded after flush."""
from datetime import date, datetime, timezone
from decimal import Decimal
from contextvars import ContextVar
from typing import Any, Optional

from sqlalchemy import event, insert, inspect
from sqlalchemy.orm import Session

from .models import AppMeta, AuditLog, ItemHistory, User

SKIP_TYPES = (AuditLog, AppMeta, User, ItemHistory)
NO_SIGNIN: ContextVar[bool] = ContextVar("fit_no_signin", default=False)   # set per request


def _tag(summary: str) -> str:
    return f"{summary} (no sign-in)" if NO_SIGNIN.get() else summary
MASKED = {"serial_number", "optic_serial", "light_serial", "password_hash"}


def _plain(key: str, v: Any) -> Any:
    if v is None:
        return None
    if key in MASKED:
        return "••••"
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    return v


def _label(obj) -> str:
    for attr in ("record_number", "name", "original_name", "brand"):
        v = getattr(obj, attr, None)
        if v:
            title = getattr(obj, "title", None) if attr == "record_number" else None
            return f"{v} {title}" if title else str(v)
    return ""


def _row(action, obj, before, after) -> dict:
    return {
        "timestamp": datetime.now(timezone.utc),
        "action": action,
        "table_name": obj.__table__.name,
        "record_id": getattr(obj, "id", None),
        "summary": _tag(_label(obj))[:300],
        "before": before,
        "after": after,
    }


@event.listens_for(Session, "after_flush")
def _after_flush(session: Session, flush_context) -> None:
    rows = []
    for obj in session.new:
        if isinstance(obj, SKIP_TYPES) or not hasattr(obj, "__table__"):
            continue
        state = inspect(obj)
        after = {a.key: _plain(a.key, getattr(obj, a.key)) for a in state.mapper.column_attrs}
        rows.append(_row("create", obj, None, after))
    for obj in session.dirty:
        if isinstance(obj, SKIP_TYPES) or not session.is_modified(obj, include_collections=False):
            continue
        state = inspect(obj)
        before, after = {}, {}
        for a in state.mapper.column_attrs:
            hist = state.attrs[a.key].history
            if hist.has_changes() and a.key not in ("updated_at",):
                old = hist.deleted[0] if hist.deleted else None
                new = hist.added[0] if hist.added else None
                if old != new:
                    before[a.key] = _plain(a.key, old)
                    after[a.key] = _plain(a.key, new)
        if after:
            rows.append(_row("update", obj, before, after))
    for obj in session.deleted:
        if isinstance(obj, SKIP_TYPES):
            continue
        state = inspect(obj)
        before = {a.key: _plain(a.key, getattr(obj, a.key, None)) for a in state.mapper.column_attrs}
        rows.append(_row("delete", obj, before, None))
    if rows:
        session.connection().execute(insert(AuditLog), rows)


def log_event(db: Session, action: str, summary: str = "",
              table_name: Optional[str] = None, record_id: Optional[int] = None) -> None:
    """Record a non-data event (login, export, backup, reset, import)."""
    db.add(AuditLog(action=action, summary=_tag(summary)[:300], table_name=table_name,
                    record_id=record_id))
