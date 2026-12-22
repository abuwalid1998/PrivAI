"""Doing the work: scan, assess, protect, run AI, collect reports."""
from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, Header, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import metrics
from ..ai_gateway.client import get_gateway
from ..ai_gateway.providers.base import ProviderError
from ..artifacts import render, storage
from ..artifacts.service import Denied, finalize, inspect_output, request_restore, restore
from ..audit import service as audit
from ..core.config import get_settings
from ..core.permissions import Principal
from ..database.models import AIRequest, Artifact, Assessment, DataSource, Policy
from ..discovery import scanner
from ..discovery.entities import LEVELS, info
from ..discovery.parsers import ParseError, Parsed, parse
from ..discovery.sources import read_table
from ..pipeline import NotCurrent, active_policy, create_assessment, dictionary, ensure_current, evaluate, load_payload
from ..policies.model import PolicyDoc
from ..workers import jobs
from .deps import Db, Who, fail, need

router = APIRouter()
_cache: dict = {"at": 0.0, "list": []}
_cache_lock = threading.Lock()


def providers() -> list[dict]:
    with _cache_lock:
        if time.monotonic() - _cache["at"] > 10 or not _cache["list"]:
            _cache["list"], _cache["at"] = get_gateway().list_providers(), time.monotonic()
        return _cache["list"]


def forget_providers() -> None:
    with _cache_lock:
        _cache["at"] = 0.0


def provider(pid: str) -> dict:
    p = next((p for p in providers() if p["id"] == pid), None)
    return p or fail(422, f"There is no AI provider called '{pid}'.")


def policy_or_fail(s, who: Principal, policy_id: uuid.UUID | None) -> Policy:
    return active_policy(s, who.tenant_id, policy_id) or fail(409, "There is no active policy. Publish one before protecting data.")


def assessment_or_404(s, who: Principal, aid: uuid.UUID) -> Assessment:
    a = s.get(Assessment, aid)
    # Same answer for 'does not exist' and 'not yours', so ids cannot be probed
    if a is None or a.tenant_id != who.tenant_id or not who.can("task.read") or not who.sees_department(a.department):
        fail(404, "Task not found.")
    return a


def artifact_or_404(s, who: Principal, aid: uuid.UUID) -> tuple[Artifact, Assessment]:
    art = s.get(Artifact, aid)
    if art is None or art.tenant_id != who.tenant_id:
        fail(404, "Report not found.")
    return art, assessment_or_404(s, who, art.assessment_id)


def iso(dt: datetime | None) -> str | None:
    return None if dt is None else (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


async def upload(file: UploadFile) -> Parsed:
    cfg = get_settings()
    raw = await file.read(cfg.max_upload_mb * 1024 * 1024 + 1)
    if len(raw) > cfg.max_upload_mb * 1024 * 1024:
        fail(413, f"The file is larger than {cfg.max_upload_mb} MB.")
    from starlette.concurrency import run_in_threadpool
    try:
        return await run_in_threadpool(parse, file.filename or "", raw, cfg.max_records)
    except ParseError as exc:
        fail(422, str(exc))


# -- discovery and risk ---------------------------------------------------------
class ScanBody(BaseModel):
    data: Any


@router.post("/discovery/scan", tags=["discovery"])
def scan_data(body: ScanBody, s: Db, who: Principal = need("task.create")):
    """Find sensitive data. Returns masked examples, never the values."""
    r = scanner.scan(scanner.lift_keys(scanner.clean(body.data)), dictionary(s, who.tenant_id))
    found = scanner.summarize(r)
    audit.record(s, who.tenant_id, "discovery.scan", who, entities=sum(f["count"] for f in found))
    top = max([f["level"] for f in found], default=0)
    return {"findings": found, "classification": LEVELS[top], "complete": r.ml_ok, "note": r.ml_note, "instruction_like_text": r.injection}


class AssessBody(BaseModel):
    source: Any
    purpose: str = Field("MONTHLY_REPORT", max_length=100)
    provider: str = Field("builtin", max_length=100)
    policy_id: uuid.UUID | None = None
    instructions: str = Field("", max_length=4000)


@router.post("/risk/assess", tags=["risk"])
def assess(body: AssessBody, s: Db, who: Principal = need("task.create")):
    """Dry run: what would happen to this data. Nothing is stored."""
    p = policy_or_fail(s, who, body.policy_id)
    out = evaluate(s, who, body.source, PolicyDoc.model_validate(p.policy_json), purpose=body.purpose, provider=provider(body.provider),
                   instructions=body.instructions, dry_run=True)
    audit.record(s, who.tenant_id, "risk.assessed", who, decision=out.decision, policy_version=p.version, residual_score=out.residual)
    return {**out.public(), "policy_version": p.version, "preview": None if out.blocked else _head(out.data)}


# -- tasks ------------------------------------------------------------------------
def _protect(s, who, parsed: Parsed, purpose, provider_id, policy_id, instructions, source_id=None):
    p, prov = policy_or_fail(s, who, policy_id), provider(provider_id)
    t0 = time.perf_counter()
    a, out = create_assessment(s, who, parsed.data, parsed.label, p, purpose=purpose, provider=prov, instructions=instructions, source_id=source_id)
    metrics.pipeline.observe(time.perf_counter() - t0)
    metrics.decisions.labels(out.decision).inc()
    return a, out


@router.post("/tokenization/transform", tags=["tokenization"])
def transform(body: AssessBody, s: Db, who: Principal = need("task.create")):
    a, out = _protect(s, who, Parsed(body.source, "json", "API request"), body.purpose, body.provider, body.policy_id, body.instructions)
    return {"job_id": str(a.id), "status": "COMPLETED" if not out.blocked else "BLOCKED", "transformed_data": None if out.blocked else out.data,
            "assessment": {"original_score": out.original, "residual_score": out.residual, "risk_reduction": out.reduction,
                           "decision": out.decision, "status": out.status, "reasons": out.reasons},
            "vault_reference": None if out.blocked else f"task-{a.id.hex[:12]}", "policy_version": a.policy_version}


@router.post("/tasks", tags=["tasks"])
async def create_task(s: Db, file: Annotated[UploadFile | None, File()] = None, text: Annotated[str, Form(max_length=200000)] = "",
                      source_id: Annotated[uuid.UUID | None, Form()] = None, purpose: Annotated[str, Form(max_length=100)] = "MONTHLY_REPORT",
                      provider_id: Annotated[str, Form(alias="provider", max_length=100)] = "builtin", policy_id: Annotated[uuid.UUID | None, Form()] = None,
                      instructions: Annotated[str, Form(max_length=4000)] = "", who: Principal = need("task.create")):
    from starlette.concurrency import run_in_threadpool
    if file is not None:
        parsed = await upload(file)
    elif source_id:
        src = s.get(DataSource, source_id)
        if src is None or (src.departments and who.department not in src.departments):
            fail(404, "Data source not found.")
        try:
            parsed = await run_in_threadpool(read_table, src.configuration_ref, src.relation, get_settings().max_records)
        except ParseError as exc:
            fail(422, str(exc))
    elif text.strip():
        parsed = Parsed(text, "text", "Pasted text")
    else:
        fail(422, "Choose a file, pick a data source or paste some text.")
    a, _ = await run_in_threadpool(_protect, s, who, parsed, purpose, provider_id, policy_id, instructions, source_id)
    return await run_in_threadpool(task_view, s, a)


def _head(data: Any, n: int = 8) -> Any:
    if isinstance(data, str):
        return data[:3000]
    if isinstance(data, list):
        return [_head(v, n) for v in data[:n]]
    return {k: _head(v, n) for k, v in data.items()} if isinstance(data, dict) else data


def task_view(s, a: Assessment, detail: bool = True) -> dict:
    d = {"id": str(a.id), "created_at": iso(a.created_at), "source": a.source_label, "purpose": a.purpose, "provider": a.provider,
         "department": a.department, "records": a.records, "original_score": a.original_score, "residual_score": a.residual_score,
         "risk_reduction": a.risk_reduction, "classification": LEVELS[a.classification], "decision": a.decision, "status": a.status,
         "policy_version": a.policy_version}
    if not detail:
        return d
    d |= a.explanation | {"residual_classification": LEVELS[a.residual_classification], "token_count": len(a.tokens or {}),
                          "token_types": sorted({v[0] for v in (a.tokens or {}).values()}), "preview": None, "instructions": "", "stale": None}
    if a.payload_ref:
        try:
            payload = load_payload(a)
            d["preview"], d["instructions"] = _head(payload["data"]), payload["instructions"]
        except Exception:
            d["preview"] = None
    if a.status == "APPROVED":
        try:
            ensure_current(s, a)
        except NotCurrent as exc:
            d["stale"] = str(exc)
    reqs = s.scalars(select(AIRequest).where(AIRequest.assessment_id == a.id).order_by(AIRequest.created_at.desc())).all()
    d["jobs"] = [job_view(s, r) for r in reqs]
    return d


@router.get("/tasks", tags=["tasks"])
def list_tasks(s: Db, limit: int = 50, who: Principal = need("task.read")):
    q = select(Assessment).where(Assessment.tenant_id == who.tenant_id).order_by(Assessment.created_at.desc()).limit(min(limit, 200))
    if not who.sees_department("\x00"):
        q = q.where(Assessment.department == who.department)
    return [task_view(s, a, False) for a in s.scalars(q)]


@router.get("/tasks/{task_id}", tags=["tasks"])
def get_task(task_id: uuid.UUID, s: Db, who: Who):
    return task_view(s, assessment_or_404(s, who, task_id))


@router.get("/tasks/{task_id}/tokens", tags=["tasks"])
def task_tokens(task_id: uuid.UUID, s: Db, who: Who, types: Annotated[list[str] | None, Query()] = None):
    """The tokens of a task, to build a restoration request. Tokens are not sensitive."""
    a = assessment_or_404(s, who, task_id)
    return {"tokens": sorted(t for t, v in (a.tokens or {}).items() if not types or v[0] in types)}


# -- restoration --------------------------------------------------------------------
class DetokBody(BaseModel):
    task_id: uuid.UUID
    tokens: list[str] = Field(min_length=1, max_length=5000)
    reason: str = Field(max_length=500)
    approval_id: uuid.UUID | None = None


@router.post("/tokenization/detokenize", tags=["tokenization"])
def detokenize(body: DetokBody, s: Db, who: Who):
    a = s.get(Assessment, body.task_id)
    if a is None or a.tenant_id != who.tenant_id:
        audit.record(s, who.tenant_id, "detokenize.denied", who, decision="DENY", why="unknown task")
        fail(404, "Task not found.")
    try:
        values = restore(s, who, a, body.tokens, body.reason, body.approval_id)
    except Denied as exc:
        metrics.detok.labels("denied").inc()
        fail(403, str(exc), needs_approval=exc.needs_approval)
    metrics.detok.labels("granted").inc()
    return {"values": values, "unresolved": sorted(set(body.tokens) - values.keys())}


@router.post("/tokenization/detokenize/request", tags=["tokenization"])
def ask_restore(body: DetokBody, s: Db, who: Who):
    a = assessment_or_404(s, who, body.task_id)
    try:
        ap = request_restore(s, who, a, body.tokens, body.reason)
    except Denied as exc:
        fail(403, str(exc))
    return {"approval_id": str(ap.id), "status": ap.status}


# -- AI ---------------------------------------------------------------------------------
@router.get("/ai/providers", tags=["ai"])
def list_providers(who: Who):
    return providers()


class ExecuteBody(BaseModel):
    """Takes a task that was already protected and approved. There is deliberately no field for raw data."""
    model_config = {"extra": "forbid"}
    task_id: uuid.UUID
    model: str = Field("", max_length=150)
    task_type: str = Field("report", max_length=100)


@router.post("/ai/execute", tags=["ai"], status_code=202)
def execute(body: ExecuteBody, s: Db, idempotency_key: Annotated[str | None, Header(max_length=100)] = None, who: Principal = need("ai.execute")):
    a = assessment_or_404(s, who, body.task_id)
    if who.department != a.department:
        fail(403, "This task belongs to another department.")
    key = f"{who.id}:{idempotency_key}" if idempotency_key else None
    if key and (old := s.scalar(select(AIRequest).where(AIRequest.tenant_id == who.tenant_id, AIRequest.idempotency_key == key))):
        if old.assessment_id != a.id:
            fail(409, "This idempotency key was already used for a different task.")
        return job_view(s, old)
    try:
        policy = ensure_current(s, a)
    except NotCurrent as exc:
        audit.record(s, who.tenant_id, "ai.refused", who, target=a.id, decision="DENY", policy_version=a.policy_version, why=str(exc))
        fail(409, str(exc))
    prov = provider(a.provider)
    if a.provider not in PolicyDoc.model_validate(policy.policy_json).allowed_providers:
        fail(409, "The policy does not allow this AI provider.")
    if body.model and body.model not in prov["models"]:
        fail(422, "That model is not installed.")
    r = AIRequest(id=uuid.uuid4(), tenant_id=who.tenant_id, assessment_id=a.id, requested_by=who.id, provider=a.provider,
                  model=body.model, task_type=body.task_type, idempotency_key=key)
    s.add(r)
    s.flush()
    audit.record(s, who.tenant_id, "ai.requested", who, target=r.id, policy_version=a.policy_version, task=a.id, provider=a.provider, model=body.model)
    try:
        # An external destination always needed a reviewer to reach APPROVED
        jobs.submit(who.tenant_id, r.id, approved_external=prov["external"])
    except Exception:
        r.status, r.error = "FAILED", "The job queue is unavailable. Try again shortly."
        s.commit()
        fail(503, r.error)
    return job_view(s, r)


def job_view(s, r: AIRequest) -> dict:
    arts = s.scalars(select(Artifact).where(Artifact.request_id == r.id).order_by(Artifact.created_at)).all()
    return {"id": str(r.id), "task_id": str(r.assessment_id), "status": r.status, "provider": r.provider, "model": r.model, "error": r.error,
            "latency_ms": r.latency_ms, "created_at": iso(r.created_at), "artifacts": [artifact_view(x) for x in arts]}


def job_or_404(s, who, jid) -> AIRequest:
    r = s.get(AIRequest, jid)
    if r is None or r.tenant_id != who.tenant_id:
        fail(404, "Job not found.")
    assessment_or_404(s, who, r.assessment_id)
    return r


@router.get("/ai/jobs/{job_id}", tags=["ai"])
def get_job(job_id: uuid.UUID, s: Db, who: Who):
    return job_view(s, job_or_404(s, who, job_id))


@router.post("/ai/jobs/{job_id}/cancel", tags=["ai"])
def cancel_job(job_id: uuid.UUID, s: Db, who: Principal = need("ai.execute")):
    r = job_or_404(s, who, job_id)
    if r.status in ("QUEUED", "RUNNING"):
        r.status, r.finished_at = "CANCELLED", datetime.now(timezone.utc)
        audit.record(s, who.tenant_id, "ai.cancelled", who, target=r.id)
    return job_view(s, r)


# -- artifacts ------------------------------------------------------------------------------
def artifact_view(x: Artifact) -> dict:
    return {"id": str(x.id), "parent_id": str(x.parent_id) if x.parent_id else None, "mode": x.mode, "format": x.format,
            "classification": LEVELS[x.classification], "scan": x.output_scan_status, "scan_findings": x.scan_findings,
            "release": x.release_status, "created_at": iso(x.created_at), "expires_at": iso(x.expires_at)}


@router.get("/artifacts/{artifact_id}", tags=["artifacts"])
def view_artifact(artifact_id: uuid.UUID, s: Db, who: Who):
    art, a = artifact_or_404(s, who, artifact_id)
    d = artifact_view(art) | {"task_id": str(a.id)}
    # A held report is shown only to the people who decide on it
    if art.parent_id is None and (art.release_status == "AVAILABLE" or (art.release_status == "HELD" and who.can("approve"))):
        body = json.loads(storage.load(str(a.tenant_id), art.storage_ref))
        d |= {"title": body["title"], "report": body["report"]}
        if art.release_status == "HELD":
            audit.record(s, who.tenant_id, "artifact.reviewed", who, target=art.id)
    return d


class InspectBody(BaseModel):
    text: str = Field(max_length=200000)
    task_id: uuid.UUID


@router.post("/artifacts/inspect", tags=["artifacts"])
def inspect_artifact(body: InspectBody, s: Db, who: Who):
    """Check text written elsewhere against the task it came from."""
    a = assessment_or_404(s, who, body.task_id)
    if not a.payload_ref:
        fail(409, "This task has no approved data to compare with.")
    doc = PolicyDoc.model_validate(s.get(Policy, a.policy_id).policy_json)
    status, findings = inspect_output(body.text, a, doc, load_payload(a), dictionary(s, who.tenant_id), str(who.id))
    audit.record(s, who.tenant_id, "artifact.inspected", who, target=a.id, decision="ALLOW" if status == "PASSED" else "HOLD", findings=len(findings))
    return {"status": status, "findings": findings}


class FinalizeBody(BaseModel):
    mode: Literal["tokenized", "masked", "reidentified"] = "tokenized"
    format: Literal["html", "pdf", "docx", "xlsx", "csv", "json", "md"] = "pdf"
    entity_types: list[str] = Field([], description="Limit restoration to these types. Empty means every type the policy allows.")
    reason: str = Field("", max_length=500)
    approval_id: uuid.UUID | None = None


@router.post("/artifacts/{artifact_id}/finalize", tags=["artifacts"])
def finalize_artifact(artifact_id: uuid.UUID, body: FinalizeBody, s: Db, who: Who):
    art, a = artifact_or_404(s, who, artifact_id)
    try:
        new = finalize(s, who, art, mode=body.mode, fmt=body.format, entity_types=body.entity_types, reason=body.reason, approval_id=body.approval_id)
    except Denied as exc:
        if body.mode != "tokenized":
            metrics.detok.labels("denied").inc()
        s.rollback()
        fail(403, str(exc), needs_approval=exc.needs_approval)
    except ValueError as exc:
        fail(422, str(exc))
    if body.mode != "tokenized":
        metrics.detok.labels("granted").inc()
    return artifact_view(new)


@router.get("/artifacts/{artifact_id}/download", tags=["artifacts"])
def download(artifact_id: uuid.UUID, s: Db, who: Who):
    art, a = artifact_or_404(s, who, artifact_id)
    exp = art.expires_at if not art.expires_at or art.expires_at.tzinfo else art.expires_at.replace(tzinfo=timezone.utc)
    if art.parent_id is None or art.release_status != "AVAILABLE" or (exp and exp < datetime.now(timezone.utc)):
        fail(404, "This file is not available for download.")
    if art.mode != "tokenized" and art.owner_id != who.id:
        audit.record(s, who.tenant_id, "artifact.download_denied", who, target=art.id, decision="DENY")
        fail(403, "Only the person who created this file can download it.")
    blob = storage.load(str(a.tenant_id), art.storage_ref)
    audit.record(s, who.tenant_id, "artifact.downloaded", who, target=art.id, mode=art.mode, format=art.format, classification=LEVELS[art.classification])
    return Response(blob, media_type=render.FORMATS[art.format], headers={
        "content-disposition": f'attachment; filename="privai-report-{str(art.id)[:8]}.{art.format}"', "cache-control": "no-store"})


@router.get("/catalog", tags=["discovery"])
def catalog(who: Who):
    from ..discovery.entities import ENTITIES
    return {"entities": [{"id": k, "label": v.label, "category": v.category, "level": v.level} for k, v in ENTITIES.items()], "levels": LEVELS}
