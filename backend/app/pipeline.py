"""Scan -> policy -> transform -> rescan -> score -> decide.

ML informs the score. The decision itself is deterministic, and every failure
path ends in BLOCK."""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .ai_gateway.gateway import canonical
from .artifacts import storage
from .audit import service as audit
from .core.config import get_settings
from .core.permissions import Principal
from .database.models import Approval, Assessment, DictionaryTerm, Policy
from .discovery import scanner
from .discovery.entities import LEVELS, info
from .discovery.scanner import column, summarize
from .ml_runtime import sensitivity
from .policies.model import Context, Evaluator, PolicyDoc
from .risk import anomaly, engine as risk
from .tokenization.engine import DryRunVault, Scopes, Transformed, transform
from .vault.client import get_vault

log = logging.getLogger("privai.pipeline")
SEVERITY = {"ALLOW": 0, "ALLOW_WITH_CONTROLS": 1, "REVIEW": 2, "BLOCK": 3, "CRITICAL_BLOCK": 4}
STATUS = {"ALLOW": "APPROVED", "ALLOW_WITH_CONTROLS": "APPROVED", "REVIEW": "REVIEW", "BLOCK": "BLOCKED", "CRITICAL_BLOCK": "BLOCKED"}


@dataclass
class Outcome:
    decision: str
    status: str
    original: float
    residual: float
    reduction: float | None
    classification: int
    residual_classification: int
    findings: list[dict]
    applied: list[dict]
    before: list[dict]
    after: list[dict]
    reasons: list[dict]
    data: Any
    instructions: str
    tokens: dict[str, list[str]] = field(default_factory=dict)
    permitted: list[str] = field(default_factory=list)
    records: int = 1

    @property
    def blocked(self) -> bool:
        return self.status == "BLOCKED"

    def explanation(self) -> dict:
        return {"findings": self.findings, "transformations": self.applied, "before": self.before, "after": self.after,
                "reasons": self.reasons, "permitted": self.permitted}

    def public(self) -> dict:
        return {"decision": self.decision, "status": self.status, "original_score": self.original, "residual_score": self.residual,
                "risk_reduction": self.reduction, "classification": LEVELS[self.classification],
                "residual_classification": LEVELS[self.residual_classification], "records": self.records, **self.explanation()}


def dictionary(s: Session, tenant_id) -> list[dict]:
    return [{"term": t.term, "entity_type": t.entity_type, "match": t.match}
            for t in s.scalars(select(DictionaryTerm).where(DictionaryTerm.tenant_id == tenant_id))]


def _wording(data: Any) -> tuple[int, float]:
    texts = [l.value for l in scanner.walk(data) if isinstance(l.value, str) and len(l.value) > 40]
    return sensitivity.predict("\n".join(texts)[:20000]) if texts else (0, 0.0)


def evaluate(s: Session, who: Principal, data: Any, doc: PolicyDoc, *, purpose: str, provider: dict, instructions: str = "",
             scope: str = "", dry_run: bool = False) -> Outcome:
    cfg, tenant = get_settings(), str(who.tenant_id)
    words = dictionary(s, who.tenant_id)
    bundle = {"§data": scanner.lift_keys(scanner.clean(data)), "§instructions": scanner.clean(instructions)}
    policy = Evaluator(doc, Context(who.department, who.roles, purpose, provider["id"]))
    vault = DryRunVault() if dry_run else get_vault()
    scopes = Scopes(scope or uuid.uuid4().hex, who.department)
    calls: list[tuple[str, str]] = []  # (decision, reason)

    first = scanner.scan(bundle, words)
    findings = summarize(first)
    ml_ok, ml_note = first.ml_ok, first.ml_note
    t = transform(bundle, first, policy, vault, tenant, scopes)

    # Check our own work. Anything still readable that the policy protects goes round again.
    final, leaks = first, []
    if not t.blocks:
        for attempt in range(3):
            final = scanner.scan(t.data, words, skip=t.handled, known_tokens=set(t.tokens))
            ml_ok, ml_note = ml_ok and final.ml_ok, ml_note or final.ml_note
            leaks = [(l, sp) for l, sp in final.entities()
                     if policy.decide(l.field, sp.entity_type, embedded=l.whole is not sp).action != "RETAIN"]
            if not leaks or attempt == 2:
                break
            _merge(t, transform(t.data, final, policy, vault, tenant, scopes, skip=t.handled))
            if t.blocks:
                break

    try:
        lvl0, conf0 = _wording(bundle)
        lvl1, conf1 = _wording(t.data)
    except sensitivity.ModelUnavailable as exc:
        ml_ok, ml_note, lvl0, conf0, lvl1, conf1 = False, str(exc), 3, 1.0, 3, 1.0

    # Score before and after
    env = risk.Environment(external=provider["external"],
                           provider_trust=90 if provider["external"] else 15 if provider["uses_ai_model"] else 0,
                           purpose_registered=purpose in doc.purposes, control_gaps=_gaps(cfg))
    x0 = risk.exposure(bundle["§data"], first, 0, lvl0, conf0)
    env.anomaly = "" if dry_run else anomaly.check(s, who.tenant_id, who.id, x0.records, len(t.tokens))
    original, before = risk.score(x0, env)
    gen = {a["location"] for a in t.applied if a["action"] == "GENERALIZE" and info(a["entity_type"]).role == "quasi"}
    x1 = x0 if t.blocks else risk.exposure(t.data["§data"], final, len(t.tokens), lvl1, conf1, gen)
    residual, after = risk.score(x1, env)

    # Decide
    calls.append((risk.matrix(residual, doc.thresholds, provider["external"])[0], f"Remaining risk is {residual:g} out of 100"))
    for b in t.blocks:
        calls.append(("BLOCK", f"{b['label']} found in {b['location']}: {b['reason']}"))
    if not ml_ok:
        calls.append(("BLOCK", f"Detection is incomplete, so nothing can be released: {ml_note}"))
    for l, sp in leaks:
        calls.append(("BLOCK" if info(sp.entity_type).level >= 3 else "REVIEW",
                      f"{info(sp.entity_type).label} still readable in {column(l.path)} after protection"))
    if first.injection:
        calls.append(("REVIEW", "Text that tries to give the AI instructions was found in " + ", ".join(sorted(set(first.injection))[:5])))
    if provider["id"] not in doc.allowed_providers:
        calls.append(("BLOCK", f"The policy does not allow sending data to {provider['label']}"))
    elif provider["external"]:
        calls.append(("REVIEW", f"{provider['label']} is outside the institution and needs an approved exception"))
    if purpose not in doc.purposes:
        calls.append(("REVIEW", f"The purpose {purpose} is not registered in the policy"))
    if env.anomaly:
        calls.append(("REVIEW", f"Unusual activity: {env.anomaly}"))
    decision = max((c[0] for c in calls), key=SEVERITY.__getitem__)
    seen, reasons = set(), []
    for d, why in sorted(calls, key=lambda c: -SEVERITY[c[0]]):
        if why not in seen:
            seen.add(why)
            reasons.append({"decision": d, "reason": why})

    return Outcome(
        decision, STATUS[decision], original, residual, risk.reduction(original, residual),
        max([info(f["entity_type"]).level for f in findings] + [lvl0 if conf0 >= .6 else 0]),
        max([info(sp.entity_type).level for _, sp in final.entities()] + [1 if t.tokens else 0, lvl1 if conf1 >= .6 else 0]),
        findings, t.applied, before, after, reasons[:30], t.data["§data"], t.data["§instructions"], t.tokens,
        sorted({e for e, _ in t.retained}), x0.records)


def _merge(t: Transformed, more: Transformed) -> None:
    t.data = more.data
    t.tokens |= more.tokens
    t.handled |= more.handled
    t.blocks += more.blocks
    t.retained = more.retained
    index = {(a["location"], a["entity_type"], a["action"]): a for a in t.applied}
    for a in more.applied:
        k = (a["location"], a["entity_type"], a["action"])
        if k in index:
            index[k]["count"] += a["count"]
        else:
            t.applied.append(a)


def _gaps(cfg) -> list[tuple[str, int]]:
    gaps = []
    if cfg.vault_mode == "embedded":
        gaps.append(("Vault keys are kept on this computer", 15))
    if not cfg.oidc_issuer:
        gaps.append(("Sign-in is local, without single sign-on", 10))
    if not cfg.sod:
        gaps.append(("One person can approve their own requests", 10))
    return gaps


def active_policy(s: Session, tenant_id, policy_id: uuid.UUID | None = None) -> Policy | None:
    q = select(Policy).where(Policy.tenant_id == tenant_id, Policy.status == "ACTIVE")
    return s.scalar(q.where(Policy.id == policy_id) if policy_id else q.order_by(Policy.created_at.desc()))


def create_assessment(s: Session, who: Principal, data: Any, label: str, policy: Policy, *, purpose: str, provider: dict,
                      instructions: str = "", source_id: uuid.UUID | None = None) -> tuple[Assessment, Outcome]:
    """Persist a protected task. Raw input is dropped when this returns."""
    doc = PolicyDoc.model_validate(policy.policy_json)
    aid, tenant = uuid.uuid4(), str(who.tenant_id)
    out = evaluate(s, who, data, doc, purpose=purpose, provider=provider, instructions=instructions, scope=aid.hex)
    ref = digest = None
    if not out.blocked:
        payload = canonical({"data": out.data, "instructions": out.instructions})
        digest, ref = hashlib.sha256(payload).hexdigest(), storage.save(tenant, payload)
    a = Assessment(
        id=aid, tenant_id=who.tenant_id, source_id=source_id, policy_id=policy.id, policy_version=policy.version,
        created_by=who.id, created_by_kind=who.kind, department=who.department, source_label=label, purpose=audit._clean(purpose),
        scope=f"task:{aid.hex}", provider=provider["id"], records=out.records, original_score=out.original,
        residual_score=out.residual, risk_reduction=out.reduction, classification=out.classification,
        residual_classification=out.residual_classification, decision=out.decision, status=out.status,
        explanation=out.explanation(), tokens={} if out.blocked else out.tokens, payload_ref=ref, payload_sha256=digest,
        expires_at=datetime.now(timezone.utc) + timedelta(days=doc.retention_days))
    s.add(a)
    s.flush()
    if out.status == "REVIEW":
        s.add(Approval(tenant_id=who.tenant_id, kind="assessment", target_id=a.id, department=who.department, requested_by=who.id,
                       requested_by_label=who.label, summary=f"{label} for {a.purpose} to {provider['label']}",
                       details={"reasons": [r["reason"] for r in out.reasons if r["decision"] == "REVIEW"], "residual_score": out.residual},
                       expires_at=datetime.now(timezone.utc) + timedelta(days=7)))
    audit.record(s, who.tenant_id, "task.assessed", who, target=a.id, decision=out.decision, policy_version=policy.version,
                 source=label, source_id=source_id, purpose=purpose, provider=provider["id"], records=out.records,
                 original_score=out.original, residual_score=out.residual,
                 transformations=[{k: r[k] for k in ("location", "entity_type", "action", "count")} for r in out.applied[:60]],
                 reasons=[r["reason"] for r in out.reasons[:10]])
    return a, out


def load_payload(a: Assessment) -> dict:
    raw = storage.load(str(a.tenant_id), a.payload_ref)
    if hashlib.sha256(raw).hexdigest() != a.payload_sha256:
        raise storage.StorageError("the stored payload is not the one that was assessed")
    return json.loads(raw)


class NotCurrent(Exception):
    pass


def ensure_current(s: Session, a: Assessment) -> Policy:
    """An approval is only good for the policy it was given under, and not forever."""
    if a.status != "APPROVED":
        raise NotCurrent({"REVIEW": "This task is waiting for approval.", "BLOCKED": "This task was blocked.",
                          "REJECTED": "This task was rejected by a reviewer."}.get(a.status, "This task has expired. Start it again."))
    policy = s.get(Policy, a.policy_id, populate_existing=True)
    if policy is None or policy.status != "ACTIVE":
        raise NotCurrent("The policy changed after this task was assessed. Start the task again under the current policy.")
    created = a.created_at if a.created_at.tzinfo else a.created_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - created > timedelta(hours=get_settings().assessment_max_age_hours):
        raise NotCurrent("This assessment is too old to use. Start the task again.")
    return policy
