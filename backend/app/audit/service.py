"""Append-only, hash-chained audit trail. Never pass original values in here."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import socket
import threading
import uuid
import zlib
from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.permissions import Principal
from ..database.models import AuditEvent
from ..discovery.recognizers import scrub

log = logging.getLogger("privai.audit")
GENESIS = "0" * 64
_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}|[0-9a-f]{64}")
_local_lock = threading.RLock()


def _clean(v):
    """Defence in depth: free text such as a stated reason may contain identifiers."""
    if isinstance(v, str):
        return v if _ID.fullmatch(v) else scrub(v)[:2000]
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [_clean(x) for x in v]
    return v


def _iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")


def digest(e: AuditEvent) -> str:
    body = json.dumps({
        "tenant": str(e.tenant_id), "seq": e.seq, "actor": str(e.actor_id) if e.actor_id else None,
        "label": e.actor_label, "type": e.event_type, "target": str(e.target_id) if e.target_id else None,
        "decision": e.decision, "policy_version": e.policy_version, "meta": e.event_metadata,
        "at": _iso(e.created_at), "prev": e.previous_hash}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()


def record(s: Session, tenant_id: uuid.UUID, event_type: str, actor: Principal | None = None, *,
           target: uuid.UUID | None = None, decision: str | None = None, policy_version: int | None = None,
           label: str = "", **meta) -> AuditEvent:
    """Adds the event and commits together with whatever else is in the session,
    so an action and its audit record stand or fall together."""
    with _local_lock:
        if s.get_bind().dialect.name == "postgresql":
            s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": zlib.crc32(b"audit" + tenant_id.bytes)})
        last = s.execute(select(AuditEvent.seq, AuditEvent.event_hash).where(AuditEvent.tenant_id == tenant_id)
                         .order_by(AuditEvent.seq.desc()).limit(1)).first()
        e = AuditEvent(
            id=uuid.uuid4(), tenant_id=tenant_id, seq=(last.seq + 1) if last else 1,
            actor_id=actor.id if actor else None, actor_label=actor.label if actor else label or "system",
            event_type=event_type, target_id=target, decision=decision, policy_version=policy_version,
            event_metadata=_clean(json.loads(json.dumps(meta, default=str))),
            previous_hash=last.event_hash if last else GENESIS, created_at=datetime.now(timezone.utc))
        e.event_hash = digest(e)
        s.add(e)
        s.commit()
    _export(e)
    return e


def verify(s: Session, tenant_id: uuid.UUID) -> dict:
    prev, expected, count = GENESIS, 1, 0
    for e in s.scalars(select(AuditEvent).where(AuditEvent.tenant_id == tenant_id)
                       .order_by(AuditEvent.seq).execution_options(yield_per=500)):
        if e.seq != expected or e.previous_hash != prev or digest(e) != e.event_hash:
            return {"intact": False, "events": count, "first_bad_sequence": e.seq}
        prev, expected, count = e.event_hash, expected + 1, count + 1
    return {"intact": True, "events": count, "head": prev}


def as_dict(e: AuditEvent) -> dict:
    return {"id": str(e.id), "sequence": e.seq, "at": _iso(e.created_at), "actor": e.actor_label,
            "event": e.event_type, "target": str(e.target_id) if e.target_id else None, "decision": e.decision,
            "policy_version": e.policy_version, "metadata": e.event_metadata, "hash": e.event_hash}


def _export(e: AuditEvent) -> None:
    """Best-effort copy for a SIEM. The database record is authoritative."""
    cfg = get_settings()
    if not (cfg.audit_log_file or cfg.syslog_address):
        return
    line = json.dumps({"product": "privai-guard", "tenant": str(e.tenant_id), **as_dict(e)}, ensure_ascii=False)
    try:
        if cfg.audit_log_file:
            with _local_lock, open(cfg.audit_log_file, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        if cfg.syslog_address:
            host, _, port = cfg.syslog_address.partition(":")
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.sendto(f"<134>1 {_iso(e.created_at)} privai guard - - - {line}".encode()[:8000], (host, int(port or 514)))
    except OSError:
        log.exception("audit export failed")
