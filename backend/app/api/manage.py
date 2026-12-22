"""Running the platform: policies, approvals, audit, dashboards, administration."""
from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select, update

from ..audit import service as audit
from ..core import security
from ..core.config import get_settings
from ..core.permissions import ASSIGNABLE, Principal
from ..database.bootstrap import set_roles
from ..database.models import AIRequest, ApiKey, Approval, Artifact, Assessment, AuditEvent, DataSource, DictionaryTerm, Policy, User, UserRole
from ..discovery import ner
from ..discovery.entities import ENTITIES
from ..discovery.sources import REF
from ..ml_runtime import sensitivity
from ..pipeline import evaluate
from ..policies.model import PolicyDoc, starter_policy
from ..vault.client import get_vault
from ..vault.service import VaultError
from .deps import Db, Who, fail, need
from .work import iso, provider, providers

router = APIRouter()


# -- policies ------------------------------------------------------------------
def policy_view(p: Policy, full: bool = False) -> dict:
    d = {"id": str(p.id), "name": p.name, "version": p.version, "status": p.status, "created_at": iso(p.created_at),
         "created_by": str(p.created_by) if p.created_by else None, "rules": len(p.policy_json.get("rules", []))}
    return d | {"document": p.policy_json} if full else d


def _doc(raw: dict) -> PolicyDoc:
    try:
        return PolicyDoc.model_validate(raw)
    except ValidationError as exc:
        e = exc.errors()[0]
        where = ".".join(str(x) for x in e["loc"])
        fail(422, f"{where + ': ' if where else ''}{e['msg'].removeprefix('Value error, ')}")


def _policy(s, who, pid) -> Policy:
    p = s.get(Policy, pid)
    return p if p and p.tenant_id == who.tenant_id else fail(404, "Policy not found.")


@router.get("/policies", tags=["policies"])
def list_policies(s: Db, who: Principal = need("policy.read")):
    return [policy_view(p) for p in s.scalars(select(Policy).where(Policy.tenant_id == who.tenant_id).order_by(Policy.name, Policy.version.desc()))]


@router.get("/policies/active", tags=["policies"])
def current_policy(s: Db, who: Principal = need("policy.read")):
    from ..pipeline import active_policy
    p = active_policy(s, who.tenant_id)
    return policy_view(p, True) if p else fail(404, "There is no active policy.")


@router.get("/policies/{policy_id}", tags=["policies"])
def get_policy(policy_id: uuid.UUID, s: Db, who: Principal = need("policy.read")):
    return policy_view(_policy(s, who, policy_id), True)


class PolicyBody(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    document: dict


@router.post("/policies", tags=["policies"])
def save_draft(body: PolicyBody, s: Db, who: Principal = need("policy.write")):
    """Always creates a new version. Published versions are never edited."""
    doc = _doc(body.document)
    v = (s.scalar(select(func.max(Policy.version)).where(Policy.tenant_id == who.tenant_id, Policy.name == body.name)) or 0) + 1
    p = Policy(id=uuid.uuid4(), tenant_id=who.tenant_id, name=body.name, version=v, policy_json=doc.model_dump(), created_by=who.id)
    s.add(p)
    s.flush()
    audit.record(s, who.tenant_id, "policy.drafted", who, target=p.id, policy_version=v, name=body.name, rules=len(doc.rules))
    return policy_view(p, True)


@router.post("/policies/{policy_id}/submit", tags=["policies"])
def submit(policy_id: uuid.UUID, s: Db, who: Principal = need("policy.write")):
    p = _policy(s, who, policy_id)
    if p.status != "DRAFT":
        fail(409, "Only a draft can be sent for approval.")
    p.status = "PENDING"
    audit.record(s, who.tenant_id, "policy.submitted", who, target=p.id, policy_version=p.version)
    return policy_view(p)


class Decision(BaseModel):
    approve: bool
    note: str = Field("", max_length=500)


@router.post("/policies/{policy_id}/decide", tags=["policies"])
def decide_policy(policy_id: uuid.UUID, body: Decision, s: Db, who: Principal = need("policy.approve")):
    p = _policy(s, who, policy_id)
    if p.status != "PENDING":
        fail(409, "This version is not waiting for approval.")
    if get_settings().sod and p.created_by == who.id:
        fail(403, "Someone other than the author must approve this policy.")
    if body.approve:
        s.execute(update(Policy).where(Policy.tenant_id == who.tenant_id, Policy.name == p.name, Policy.status == "ACTIVE").values(status="ARCHIVED"))
        p.status, p.approved_by = "ACTIVE", who.id
    else:
        p.status = "REJECTED"
    audit.record(s, who.tenant_id, "policy.published" if body.approve else "policy.rejected", who, target=p.id, policy_version=p.version,
                 decision="APPROVE" if body.approve else "REJECT", note=body.note)
    return policy_view(p)


class SimulateBody(BaseModel):
    source: Any
    document: dict | None = None
    policy_id: uuid.UUID | None = None
    purpose: str = Field("MONTHLY_REPORT", max_length=100)
    provider: str = Field("builtin", max_length=100)


@router.post("/policies/simulate", tags=["policies"])
def simulate(body: SimulateBody, s: Db, who: Principal = need("policy.write", "policy.approve")):
    """Try rules on sample data. Nothing is stored and no real token is created."""
    doc = _doc(body.document) if body.document else _doc(_policy(s, who, body.policy_id).policy_json if body.policy_id else starter_policy().model_dump())
    out = evaluate(s, who, body.source, doc, purpose=body.purpose, provider=provider(body.provider), dry_run=True)
    audit.record(s, who.tenant_id, "policy.simulated", who, decision=out.decision)
    return {**out.public(), "result": out.data if not out.blocked else None}


# -- approvals --------------------------------------------------------------------
def approval_view(a: Approval) -> dict:
    d = {k: v for k, v in a.details.items() if k != "tokens"}
    return {"id": str(a.id), "kind": a.kind, "target_id": str(a.target_id), "department": a.department, "requested_by": a.requested_by_label,
            "summary": a.summary, "details": d | ({"count": len(a.details["tokens"])} if "tokens" in a.details else {}), "status": a.status,
            "created_at": iso(a.created_at), "decided_at": iso(a.decided_at), "note": a.decision_note}


@router.get("/approvals", tags=["approvals"])
def list_approvals(s: Db, who: Who, status: Literal["PENDING", "ALL"] = "PENDING"):
    q = select(Approval).where(Approval.tenant_id == who.tenant_id).order_by(Approval.created_at.desc()).limit(200)
    if status == "PENDING":
        q = q.where(Approval.status == "PENDING")
    if not who.can("approve"):
        q = q.where(Approval.requested_by == who.id)
    return [approval_view(a) | {"mine": a.requested_by == who.id} for a in s.scalars(q)]


@router.post("/approvals/{approval_id}/decide", tags=["approvals"])
def decide(approval_id: uuid.UUID, body: Decision, s: Db, who: Principal = need("approve")):
    a = s.scalar(select(Approval).where(Approval.id == approval_id, Approval.tenant_id == who.tenant_id).with_for_update())
    if a is None:
        fail(404, "Approval not found.")
    if a.status != "PENDING":
        fail(409, "Someone has already decided this.")
    if a.expires_at and (a.expires_at if a.expires_at.tzinfo else a.expires_at.replace(tzinfo=timezone.utc)) < datetime.now(timezone.utc):
        fail(409, "This request has expired.")
    if get_settings().sod and a.requested_by == who.id:
        audit.record(s, who.tenant_id, "approval.denied", who, target=a.id, decision="DENY", why="self-approval")
        fail(403, "You cannot approve your own request.")
    a.status, a.decided_by, a.decided_at = "APPROVED" if body.approve else "REJECTED", who.id, datetime.now(timezone.utc)
    a.decision_note = audit._clean(body.note)
    if a.kind == "assessment":
        t = s.get(Assessment, a.target_id)
        if t.status == "REVIEW":
            t.status = a.status
    elif a.kind == "artifact":
        x = s.get(Artifact, a.target_id)
        if x.release_status == "HELD":
            x.release_status = "AVAILABLE" if body.approve else "REJECTED"
    audit.record(s, who.tenant_id, "approval.decided", who, target=a.target_id, decision=a.status, kind=a.kind, approval=a.id, note=body.note)
    return approval_view(a)


# -- audit ---------------------------------------------------------------------------
@router.get("/audit/events", tags=["audit"])
def events(s: Db, before: int | None = None, limit: int = 100, event: str = "", who: Principal = need("audit.read")):
    q = select(AuditEvent).where(AuditEvent.tenant_id == who.tenant_id).order_by(AuditEvent.seq.desc()).limit(min(limit, 500))
    if before:
        q = q.where(AuditEvent.seq < before)
    if event:
        q = q.where(AuditEvent.event_type.startswith(event, autoescape=True))
    return [audit.as_dict(e) for e in s.scalars(q)]


@router.get("/audit/verify", tags=["audit"])
def verify_chain(s: Db, who: Principal = need("audit.read")):
    return audit.verify(s, who.tenant_id)


# -- dashboards -----------------------------------------------------------------------
@router.get("/dashboards", tags=["dashboards"])
def dashboards(s: Db, days: int = 30, who: Principal = need("dashboard.read")):
    days = max(1, min(days, 365))
    since, tid = datetime.now(timezone.utc) - timedelta(days=days), who.tenant_id
    tasks = s.scalars(select(Assessment).where(Assessment.tenant_id == tid, Assessment.created_at >= since)).all()
    reqs = s.scalars(select(AIRequest).where(AIRequest.tenant_id == tid, AIRequest.created_at >= since)).all()
    arts = s.scalars(select(Artifact).where(Artifact.tenant_id == tid, Artifact.created_at >= since, Artifact.parent_id.is_(None))).all()
    ev = dict(s.execute(select(AuditEvent.event_type, func.count()).where(AuditEvent.tenant_id == tid, AuditEvent.created_at >= since)
                        .group_by(AuditEvent.event_type)).all())
    ents, actions, by_day, bands = Counter(), Counter(), defaultdict(Counter), [0] * 5
    for a in tasks:
        for f in a.explanation.get("findings", []):
            ents[f["entity_type"]] += f["count"]
        for t in a.explanation.get("transformations", []):
            actions[t["action"]] += t["count"]
        by_day[iso(a.created_at)[:10]][a.status if a.status != "EXPIRED" else "APPROVED"] += 1
        bands[min(int(a.residual_score // 20), 4)] += 1
    timeline = []
    for i in range(min(days, 30) - 1, -1, -1):
        day = (datetime.now(timezone.utc) - timedelta(days=i)).date().isoformat()
        c = by_day.get(day, {})
        timeline.append({"day": day, "approved": c.get("APPROVED", 0), "review": c.get("REVIEW", 0) + c.get("REJECTED", 0), "blocked": c.get("BLOCKED", 0)})
    red = [a.risk_reduction for a in tasks if a.risk_reduction is not None and a.status != "BLOCKED"]
    lat = sorted(r.latency_ms for r in reqs if r.latency_ms is not None)
    try:
        vault, vault_ok = get_vault().stats(str(tid)), True
    except VaultError:
        vault, vault_ok = {}, False
    try:
        prov = providers()
    except Exception:
        prov = []
    reg = sensitivity.REGISTRY / "registry.json"
    import json
    registry = json.loads(reg.read_text()) if reg.exists() else {"models": []}
    return {
        "days": days,
        "security": {"tasks": len(tasks), "blocked": sum(a.status == "BLOCKED" for a in tasks), "waiting": s.scalar(
            select(func.count()).select_from(Approval).where(Approval.tenant_id == tid, Approval.status == "PENDING")),
            "average_reduction": round(sum(red) / len(red), 1) if red else None, "timeline": timeline,
            "residual_bands": [{"band": b, "count": n} for b, n in zip(["0-19", "20-39", "40-59", "60-79", "80-100"], bands)],
            "denied_restores": ev.get("detokenize.denied", 0), "granted_restores": ev.get("detokenize.granted", 0),
            "failed_logins": ev.get("login.failed", 0), "access_denied": ev.get("access.denied", 0)},
        "governance": {"entities": [{"type": k, "label": ENTITIES[k].label if k in ENTITIES else k, "count": n} for k, n in ents.most_common(12)],
                       "actions": [{"action": k, "count": n} for k, n in actions.most_common()], "vault": vault, "vault_ok": vault_ok,
                       "sources": s.scalar(select(func.count()).select_from(DataSource).where(DataSource.tenant_id == tid))},
        "ai": {"requests": len(reqs), "by_status": dict(Counter(r.status for r in reqs)), "latency_p50_ms": lat[len(lat) // 2] if lat else None,
               "latency_p95_ms": lat[int(len(lat) * .95)] if lat else None, "flagged_outputs": sum(x.output_scan_status == "FLAGGED" for x in arts),
               "outputs": len(arts), "providers": prov, "detector_ready": ner.available(), "classifier_ready": sensitivity.available(), "registry": registry},
        "audit": {"events": sum(ev.values()), "by_type": [{"event": k, "count": n} for k, n in sorted(ev.items(), key=lambda kv: -kv[1])[:12]]},
    }


# -- administration ------------------------------------------------------------------------
def user_view(s, u: User) -> dict:
    return {"id": str(u.id), "email": u.email, "department": u.department, "status": u.status, "sso": u.external_subject.startswith("oidc:"),
            "roles": sorted(s.scalars(select(UserRole.role).where(UserRole.user_id == u.id)))}


@router.get("/admin/users", tags=["admin"])
def users(s: Db, who: Principal = need("admin")):
    return [user_view(s, u) for u in s.scalars(select(User).where(User.tenant_id == who.tenant_id).order_by(User.email))]


class UserBody(BaseModel):
    email: str = Field(max_length=255, pattern=r"^[^@\s]+@[^@\s]+$")
    department: str = Field("", max_length=150)
    roles: list[str]
    password: str | None = Field(None, max_length=200)
    status: Literal["ACTIVE", "DISABLED"] = "ACTIVE"


def _roles(roles: list[str]) -> list[str]:
    bad = [r for r in roles if r not in ASSIGNABLE]
    if bad:
        fail(422, f"Unknown role: {bad[0]}")
    if get_settings().sod and "ANALYST" in roles and "REVIEWER" in roles:
        fail(422, "One person cannot be both analyst and reviewer. That would let them approve their own work.")
    if get_settings().sod and "ADMIN" in roles and len(set(roles)) > 1:
        fail(422, "Administrators cannot hold other roles. Create a second account.")
    return sorted(set(roles))


@router.post("/admin/users", tags=["admin"])
def add_user(body: UserBody, s: Db, who: Principal = need("admin")):
    roles = _roles(body.roles)
    if s.scalar(select(User).where(User.tenant_id == who.tenant_id, func.lower(User.email) == body.email.lower())):
        fail(409, "Someone with this email address already exists.")
    try:
        hashed = security.hash_password(body.password or "")
    except ValueError as exc:
        fail(422, str(exc))
    uid = uuid.uuid4()
    u = User(id=uid, tenant_id=who.tenant_id, external_subject=f"local:{uid}", email=body.email, department=body.department, password_hash=hashed)
    s.add(u)
    s.flush()
    set_roles(s, u, roles)
    audit.record(s, who.tenant_id, "user.created", who, target=uid, roles=roles, department=body.department)
    return user_view(s, u)


@router.put("/admin/users/{user_id}", tags=["admin"])
def edit_user(user_id: uuid.UUID, body: UserBody, s: Db, who: Principal = need("admin")):
    u = s.get(User, user_id)
    if u is None or u.tenant_id != who.tenant_id:
        fail(404, "User not found.")
    if u.id == who.id and (body.status != "ACTIVE" or "ADMIN" not in body.roles):
        fail(409, "You cannot remove your own administrator access.")
    roles = _roles(body.roles)
    if body.password:
        try:
            u.password_hash = security.hash_password(body.password)
        except ValueError as exc:
            fail(422, str(exc))
    u.department, u.status = body.department, body.status
    if u.id != who.id:
        u.session_epoch += 1  # new rights apply at once
    set_roles(s, u, roles)
    audit.record(s, who.tenant_id, "user.updated", who, target=u.id, roles=roles, department=body.department, status=body.status)
    return user_view(s, u)


@router.get("/admin/api-keys", tags=["admin"])
def api_keys(s: Db, who: Principal = need("admin")):
    return [{"id": str(k.id), "name": k.name, "department": k.department, "status": k.status, "last_used_at": iso(k.last_used_at),
             "expires_at": iso(k.expires_at)} for k in s.scalars(select(ApiKey).where(ApiKey.tenant_id == who.tenant_id).order_by(ApiKey.created_at.desc()))]


class KeyBody(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    department: str = Field("", max_length=150)
    days: int = Field(90, ge=1, le=365)


@router.post("/admin/api-keys", tags=["admin"])
def add_key(body: KeyBody, s: Db, who: Principal = need("admin")):
    key, hashed = security.new_api_key(who.tenant_code)
    k = ApiKey(id=uuid.uuid4(), tenant_id=who.tenant_id, name=body.name, key_hash=hashed, department=body.department, created_by=who.id,
               expires_at=datetime.now(timezone.utc) + timedelta(days=body.days))
    s.add(k)
    s.flush()
    audit.record(s, who.tenant_id, "apikey.created", who, target=k.id, name=body.name, department=body.department)
    return {"id": str(k.id), "key": key}


@router.delete("/admin/api-keys/{key_id}", tags=["admin"])
def revoke_key(key_id: uuid.UUID, s: Db, who: Principal = need("admin")):
    k = s.get(ApiKey, key_id)
    if k is None or k.tenant_id != who.tenant_id:
        fail(404, "Key not found.")
    k.status = "REVOKED"
    audit.record(s, who.tenant_id, "apikey.revoked", who, target=k.id)
    return {"ok": True}


@router.post("/admin/vault/rotate", tags=["admin"])
def rotate(s: Db, who: Principal = need("admin")):
    res = get_vault().rotate(str(who.tenant_id), str(who.id))
    audit.record(s, who.tenant_id, "vault.rotated", who, **res)
    return res


# -- data sources and dictionary --------------------------------------------------------------
class SourceBody(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    secret_name: str = Field(max_length=60)
    relation: str = Field(max_length=200, pattern=r"^[A-Za-z_][\w$]*(\.[A-Za-z_][\w$]*)?$")
    departments: list[str] = []


@router.get("/sources", tags=["sources"])
def sources(s: Db, who: Who):
    return [{"id": str(x.id), "name": x.name, "type": x.source_type, "relation": x.relation, "departments": x.departments,
             **({"secret_name": x.configuration_ref} if who.can("sources.manage") else {})}
            for x in s.scalars(select(DataSource).where(DataSource.tenant_id == who.tenant_id).order_by(DataSource.name))
            if who.can("sources.manage") or not x.departments or who.department in x.departments]


@router.post("/sources", tags=["sources"])
def add_source(body: SourceBody, s: Db, who: Principal = need("sources.manage")):
    if not REF.fullmatch(body.secret_name):
        fail(422, "The secret name may contain only lowercase letters, digits and underscores.")
    if s.scalar(select(DataSource).where(DataSource.tenant_id == who.tenant_id, DataSource.name == body.name)):
        fail(409, "A data source with this name already exists.")
    x = DataSource(id=uuid.uuid4(), tenant_id=who.tenant_id, name=body.name, source_type="SQL", configuration_ref=body.secret_name,
                   relation=body.relation, departments=body.departments)
    s.add(x)
    s.flush()
    audit.record(s, who.tenant_id, "source.created", who, target=x.id, name=body.name)
    return {"id": str(x.id)}


@router.delete("/sources/{source_id}", tags=["sources"])
def drop_source(source_id: uuid.UUID, s: Db, who: Principal = need("sources.manage")):
    x = s.get(DataSource, source_id)
    if x is None or x.tenant_id != who.tenant_id:
        fail(404, "Data source not found.")
    if s.scalar(select(func.count()).select_from(Assessment).where(Assessment.source_id == x.id)):
        fail(409, "Tasks refer to this source, so it is kept for the audit trail. Remove its secret on the server to disable it.")
    s.delete(x)
    audit.record(s, who.tenant_id, "source.deleted", who, target=x.id)
    return {"ok": True}


class TermBody(BaseModel):
    term: str = Field(min_length=2, max_length=200)
    entity_type: str = "INSTITUTIONAL_TERM"
    match: Literal["value", "field"] = "value"


@router.get("/dictionary", tags=["discovery"])
def terms(s: Db, who: Principal = need("policy.read")):
    return [{"id": str(t.id), "term": t.term, "entity_type": t.entity_type, "match": t.match}
            for t in s.scalars(select(DictionaryTerm).where(DictionaryTerm.tenant_id == who.tenant_id).order_by(DictionaryTerm.term))]


@router.post("/dictionary", tags=["discovery"])
def add_term(body: TermBody, s: Db, who: Principal = need("policy.write")):
    if body.entity_type not in ENTITIES:
        fail(422, "Unknown data type.")
    if s.scalar(select(DictionaryTerm).where(DictionaryTerm.tenant_id == who.tenant_id, DictionaryTerm.term == body.term)):
        fail(409, "This term is already in the dictionary.")
    t = DictionaryTerm(id=uuid.uuid4(), tenant_id=who.tenant_id, **body.model_dump())
    s.add(t)
    s.flush()
    audit.record(s, who.tenant_id, "dictionary.added", who, target=t.id, entity_type=body.entity_type, match=body.match)
    return {"id": str(t.id)}


@router.delete("/dictionary/{term_id}", tags=["discovery"])
def drop_term(term_id: uuid.UUID, s: Db, who: Principal = need("policy.write")):
    t = s.get(DictionaryTerm, term_id)
    if t is None or t.tenant_id != who.tenant_id:
        fail(404, "Term not found.")
    s.delete(t)
    audit.record(s, who.tenant_id, "dictionary.removed", who, target=term_id)
    return {"ok": True}
