"""Output inspection, controlled restoration and export."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..ai_gateway.providers.builtin import report
from ..audit import service as audit
from ..core.config import get_settings
from ..core.permissions import Principal
from ..database.models import Approval, Artifact, Assessment, Policy
from ..discovery import scanner
from ..discovery.entities import LEVELS, info
from ..discovery.recognizers import normalize
from ..policies.model import Context, Evaluator, PolicyDoc
from ..vault.client import get_vault
from . import render, storage


class Denied(Exception):
    """Not allowed. ``needs_approval`` tells the caller someone else can unlock it."""

    def __init__(self, message: str, needs_approval: bool = False) -> None:
        super().__init__(message)
        self.needs_approval = needs_approval


# -- output inspection --------------------------------------------------------
def inspect_output(text: str, a: Assessment, doc: PolicyDoc, payload: dict, words: list[dict], actor: str) -> tuple[str, list[dict]]:
    """(PASSED | FLAGGED, findings). Findings never quote the sensitive text."""
    tokens = a.tokens or {}
    text = normalize(text)
    policy = Evaluator(doc, Context(a.department, {"ANALYST"}, a.purpose, a.provider))
    # What the AI was given, and exact arithmetic on it, may appear in the answer.
    known = json.dumps(payload["data"], ensure_ascii=False) + "\n" + str(payload.get("instructions", "")) + "\n" + report(payload["data"], "")
    squashed = known.casefold().replace(",", "")
    findings: list[dict] = []
    result = scanner.scan(text, words, known_tokens=set(tokens))
    if not result.ml_ok:
        findings.append({"severity": "HOLD", "entity_type": "", "issue": f"Output could not be fully inspected: {result.ml_note}"})
    seen = set()
    for _, s in result.entities():
        if policy.decide(None, s.entity_type).action == "RETAIN":
            continue
        value = text[s.start:s.end]
        if value.casefold().replace(",", "").strip() in squashed:
            continue
        key = (s.entity_type, value)
        if key not in seen:
            seen.add(key)
            findings.append({"severity": "HOLD", "entity_type": s.entity_type,
                             "issue": f"{info(s.entity_type).label} that was not in the approved data: {scanner.mask(value, s.entity_type)}"})
    for token in get_vault().leaked(str(a.tenant_id), sorted({v[1] for v in tokens.values()}), list(tokens), text, actor) if tokens else []:
        findings.append({"severity": "HOLD", "entity_type": tokens[token][0], "issue": f"The original value behind {token} appears in the output"})
    for m in sorted({m.group() for m in scanner.TOKEN.finditer(text)} - set(tokens)):
        findings.append({"severity": "NOTE", "entity_type": "", "issue": f"{m} is not a token from this task, so it cannot be restored"})
    return ("FLAGGED" if any(f["severity"] == "HOLD" for f in findings) else "PASSED"), findings


# -- detokenisation -----------------------------------------------------------
def _threshold(doc: PolicyDoc) -> int:
    return get_settings().bulk_threshold if doc.bulk_detokenize_threshold is None else doc.bulk_detokenize_threshold


def restore(s: Session, who: Principal, a: Assessment, tokens: list[str], reason: str, approval_id: uuid.UUID | None = None) -> dict[str, str]:
    """The single path from token to original value. Every exit is audited."""
    tokens = sorted(set(tokens))

    def deny(msg: str, needs_approval: bool = False):
        audit.record(s, who.tenant_id, "detokenize.denied", who, target=a.id, decision="DENY", policy_version=a.policy_version,
                     count=len(tokens), why=msg)
        raise Denied(msg, needs_approval)

    if who.kind != "user" or not who.can("detokenize"):
        deny("Your role cannot restore original values.")
    if who.department != a.department:
        deny("This task belongs to another department.")
    if a.status in ("BLOCKED", "REJECTED", "REVIEW"):
        deny("This task has not been approved.")
    owned = a.tokens or {}
    if not tokens or any(t not in owned for t in tokens):
        deny("One or more tokens do not belong to this task.")
    doc = PolicyDoc.model_validate(s.get(Policy, a.policy_id).policy_json)
    rules = {r.id: r for r in doc.rules}
    for t in tokens:
        rule = rules.get(owned[t][2])
        allowed = set(rule.reidentify_roles) if rule else {"ANALYST"}
        if not allowed & who.roles:
            deny(f"The policy does not let your role restore {info(owned[t][0]).label.lower()} values.")
    if len(reason.strip()) < 5:
        deny("Give a reason for restoring these values.")
    approval = None
    if approval_id or len(tokens) > _threshold(doc):
        approval = s.get(Approval, approval_id) if approval_id else None
        if approval is None:
            deny(f"Restoring {len(tokens)} values at once needs approval (the limit is {_threshold(doc)}).", True)
        exp = approval.expires_at
        if exp and exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if (approval.kind != "detokenize" or approval.target_id != a.id or approval.status != "APPROVED"
                or (approval.requested_by != who.id and approval.details.get("requester") != "agent")
                or (exp and exp < datetime.now(timezone.utc)) or not set(tokens) <= set(approval.details.get("tokens", []))):
            deny("That approval does not cover this request.")

    values = get_vault().detokenize(str(a.tenant_id), sorted({owned[t][1] for t in tokens}), tokens, str(who.id))
    if approval:
        approval.status = "USED"
    audit.record(s, who.tenant_id, "detokenize.granted", who, target=a.id, decision="ALLOW", policy_version=a.policy_version,
                 requested=len(tokens), restored=len(values), entity_types=sorted({owned[t][0] for t in tokens}), reason=reason,
                 approval=approval.id if approval else None)
    return values


def request_restore(s: Session, who: Principal, a: Assessment, tokens: list[str], reason: str) -> Approval:
    if not (who.can("detokenize") or who.can("detokenize.request")) or who.department != a.department:
        raise Denied("You cannot request restoration for this task.")
    tokens = sorted(set(tokens))
    if not tokens or any(t not in (a.tokens or {}) for t in tokens):
        raise Denied("One or more tokens do not belong to this task.")
    if len(reason.strip()) < 5:
        raise Denied("Give a reason for restoring these values.")
    ap = Approval(tenant_id=who.tenant_id, kind="detokenize", target_id=a.id, department=a.department, requested_by=who.id,
                  requested_by_label=who.label, summary=f"Restore {len(tokens)} values. Reason: {audit._clean(reason)}",
                  details={"tokens": tokens, "requester": who.kind}, expires_at=datetime.now(timezone.utc) + timedelta(hours=24))
    s.add(ap)
    s.flush()
    audit.record(s, who.tenant_id, "detokenize.requested", who, target=a.id, approval=ap.id, count=len(tokens), reason=reason)
    return ap


def _apply(value: Any, mapping: dict[str, str]) -> Any:
    if isinstance(value, str):
        return scanner.TOKEN.sub(lambda m: mapping.get(m.group(), m.group()), value)
    if isinstance(value, dict):
        return {k: _apply(v, mapping) for k, v in value.items()}
    return [_apply(v, mapping) for v in value] if isinstance(value, list) else value


MODE_LABEL = {"tokenized": "Tokenised, no identities", "masked": "Partly masked", "reidentified": "Contains restored identities"}


def finalize(s: Session, who: Principal, art: Artifact, *, mode: str, fmt: str, entity_types: list[str], reason: str,
             approval_id: uuid.UUID | None = None) -> Artifact:
    if art.release_status != "AVAILABLE":
        raise Denied("This report is held until a reviewer releases it." if art.release_status == "HELD" else "This report is not available.")
    if art.parent_id:
        raise Denied("Export from the original report.")
    a = s.get(Assessment, art.assessment_id)
    if who.department != a.department:
        raise Denied("This report belongs to another department.")
    tenant = str(a.tenant_id)
    body, payload = json.loads(storage.load(tenant, art.storage_ref)), None
    from ..pipeline import load_payload
    payload = load_payload(a)
    md, data, level = body["report"], payload["data"], max(art.classification, 1)
    if mode != "tokenized":
        # Only what this report mentions is restored, never the whole mapping.
        text = md + (json.dumps(data, ensure_ascii=False) if fmt in ("xlsx", "csv", "json") else "")
        wanted = [t for t in {m.group() for m in scanner.TOKEN.finditer(text)} if t in a.tokens
                  and (not entity_types or a.tokens[t][0] in entity_types)]
        if not wanted:
            raise Denied("This report has no tokens of the kinds you chose.")
        values = restore(s, who, a, wanted, reason, approval_id)
        if mode == "masked":
            values = {t: scanner.mask(v, a.tokens[t][0]) for t, v in values.items()}
        else:
            level = max([level] + [info(a.tokens[t][0]).level for t in values])
        md, data = _apply(md, values), _apply(data, values)
    new = Artifact(id=uuid.uuid4(), tenant_id=a.tenant_id, request_id=art.request_id, assessment_id=a.id, parent_id=art.id, owner_id=who.id,
                   mode=mode, format=fmt, classification=level, output_scan_status=art.output_scan_status, release_status="AVAILABLE",
                   # Files with identities in them are kept for a day, not the full retention period
                   expires_at=datetime.now(timezone.utc) + timedelta(hours=24) if mode == "reidentified" else art.expires_at, storage_ref="")
    meta = {"id": str(new.id)[:8], "title": body["title"], "classification": LEVELS[level], "mode": mode, "mode_label": MODE_LABEL[mode],
            "date": datetime.now(timezone.utc).date().isoformat(), "policy_version": a.policy_version}
    blob = render.render(fmt, md, data, meta)
    import hashlib
    new.sha256, new.storage_ref = hashlib.sha256(blob).hexdigest(), storage.save(tenant, blob)
    s.add(new)
    s.flush()
    audit.record(s, who.tenant_id, "artifact.finalized", who, target=new.id, policy_version=a.policy_version, mode=mode, format=fmt,
                 parent=art.id, classification=LEVELS[level])
    return new
