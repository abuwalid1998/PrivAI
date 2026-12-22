"""First use: is the system ready, and what has this person not tried yet.
Everything is worked out from what is really there, so there is no progress to store or to fake."""
from __future__ import annotations

import shutil

from fastapi import APIRouter
from sqlalchemy import exists, func, select

from ..core.config import get_settings
from ..database.models import AIRequest, Artifact, Assessment, AuditEvent, DictionaryTerm, User
from ..discovery import ner
from ..pipeline import active_policy
from ..vault.client import get_vault
from . import work
from .deps import Db, Who

router = APIRouter(prefix="/start", tags=["start"])


def _has(s, model, *where) -> bool:
    return bool(s.scalar(select(exists().where(*where)).select_from(model)))


def _ai_ready() -> bool:
    try:
        return any(p["uses_ai_model"] and p["available"] for p in work.providers())
    except Exception:
        return False


@router.get("")
def start(s: Db, who: Who):
    steps = []
    if who.can("task.create"):
        steps.append({"id": "protect", "done": _has(s, Assessment, Assessment.tenant_id == who.tenant_id, Assessment.created_by == who.id)})
    if who.can("ai.execute"):
        steps += [{"id": "report", "done": _has(s, AIRequest, AIRequest.tenant_id == who.tenant_id, AIRequest.requested_by == who.id, AIRequest.status == "COMPLETED")},
                  {"id": "download", "done": _has(s, Artifact, Artifact.tenant_id == who.tenant_id, Artifact.owner_id == who.id, Artifact.parent_id.is_not(None))}]
    if who.can("policy.write"):
        steps.append({"id": "terms", "done": _has(s, DictionaryTerm, DictionaryTerm.tenant_id == who.tenant_id)})
    if who.can("admin"):
        steps.append({"id": "people", "done": (s.scalar(select(func.count()).select_from(User).where(User.tenant_id == who.tenant_id)) or 0) > 1})
        steps.append({"id": "model", "done": _ai_ready()})
    logins = s.scalar(select(func.count()).select_from(AuditEvent).where(
        AuditEvent.tenant_id == who.tenant_id, AuditEvent.event_type == "login", AuditEvent.target_id == who.id)) or 0
    tried = next((x["done"] for x in steps if x["id"] == "protect"), False)
    return {"first_use": who.kind == "user" and logins <= 1 and not tried, "steps": steps}


@router.get("/check")
def check(s: Db, who: Who):
    """Readiness of each part. 'optional' means PrivAI works without it."""
    work.forget_providers()  # someone pressing 'Check again' has just changed something
    try:
        get_vault().stats(str(who.tenant_id))
        vault = True
    except Exception:
        vault = False
    try:
        models = [m for p in work.providers() if p["uses_ai_model"] and p["available"] for m in p["models"]]
    except Exception:
        models = []
    langs: list[str] = []
    if shutil.which("tesseract"):
        try:
            import pytesseract
            langs = [x for x in pytesseract.get_languages() if x in ("eng", "ara")]
        except Exception:
            langs = []

    def item(id: str, ok: bool, needed: bool, detail: list[str] | None = None) -> dict:
        return {"id": id, "state": "ready" if ok else "problem" if needed else "optional", "detail": detail or []}
    return {"edition": get_settings().edition, "checks": [
        item("detector", ner.available(), True), item("vault", vault, True), item("policy", active_policy(s, who.tenant_id, None) is not None, True),
        item("model", bool(models), False, models[:5]), item("scans", bool(langs), False, langs)]}
