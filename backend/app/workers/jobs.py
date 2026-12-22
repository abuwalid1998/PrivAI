"""Background work: AI jobs and retention. Same code in both editions; only the
queue differs (thread pool on localhost, Celery with Redis in the enterprise)."""
from __future__ import annotations

import json
import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from .. import metrics
from ..ai_gateway.client import get_gateway
from ..ai_gateway.gateway import EgressRefused
from ..ai_gateway.providers.base import ProviderError
from ..artifacts import storage
from ..artifacts.service import inspect_output
from ..audit import service as audit
from ..core.config import get_settings
from ..database.models import AIRequest, Approval, Artifact, Assessment, Tenant
from ..database.session import open_session
from ..pipeline import NotCurrent, dictionary, ensure_current, load_payload
from ..policies.model import PolicyDoc
from ..vault.client import get_vault
from ..vault.service import VaultError

log = logging.getLogger("privai.jobs")
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ai-job")


def submit(tenant_id: uuid.UUID, request_id: uuid.UUID, approved_external: bool) -> None:
    if get_settings().jobs == "celery":
        from .celery_app import ai_job
        ai_job.delay(str(tenant_id), str(request_id), approved_external)
    else:
        _pool.submit(run, tenant_id, request_id, approved_external)


def run(tenant_id: uuid.UUID, request_id: uuid.UUID, approved_external: bool = False) -> None:
    with open_session(tenant_id) as s:
        r = s.get(AIRequest, request_id)
        if r is None or r.status != "QUEUED":
            return
        a = s.get(Assessment, r.assessment_id)
        r.status = "RUNNING"
        s.commit()

        def stop(status: str, message: str) -> None:
            s.rollback()
            r.status, r.error, r.finished_at = status, message[:500], datetime.now(timezone.utc)
            metrics.ai_jobs.labels(status).inc()
            audit.record(s, tenant_id, "ai.job", label="system", target=r.id, decision="BLOCK" if status == "BLOCKED" else None,
                         policy_version=a.policy_version, status=status, provider=r.provider, error=message)

        try:
            policy = ensure_current(s, a)
            doc = PolicyDoc.model_validate(policy.policy_json)
            payload = load_payload(a)
            s.commit()  # do not hold a transaction open while the model works
            title = a.purpose.replace("_", " ").strip().capitalize() or "Report"
            res = get_gateway().generate(provider=r.provider, payload=payload, payload_sha256=a.payload_sha256,
                                         permitted=a.explanation.get("permitted", []), allow_external=approved_external,
                                         model=r.model, title=title)
            s.refresh(r)
            if r.status == "CANCELLED":
                return
            status, findings = inspect_output(res["text"], a, doc, payload, dictionary(s, tenant_id), str(r.requested_by))
            try:
                s.expire_all()
                ensure_current(s, a)
            except NotCurrent as exc:  # the rules changed while the model was working
                status = "FLAGGED"
                findings.append({"severity": "HOLD", "entity_type": "", "issue": str(exc)})
            ref = storage.save(str(tenant_id), json.dumps({"title": title, "report": res["text"]}, ensure_ascii=False).encode())
            held = status == "FLAGGED"
            art = Artifact(id=uuid.uuid4(), tenant_id=tenant_id, request_id=r.id, assessment_id=a.id, owner_id=r.requested_by,
                           classification=a.residual_classification, storage_ref=ref, output_scan_status=status, scan_findings=findings,
                           release_status="HELD" if held else "AVAILABLE",
                           expires_at=datetime.now(timezone.utc) + timedelta(days=doc.retention_days))
            s.add(art)
            s.flush()
            if held:
                s.add(Approval(tenant_id=tenant_id, kind="artifact", target_id=art.id, department=a.department, requested_by=r.requested_by,
                               requested_by_label="Output inspection", summary=f"Report for {a.purpose} was held",
                               details={"reasons": [f["issue"] for f in findings if f["severity"] == "HOLD"][:20]}))
            r.status, r.model, r.usage, r.latency_ms = "COMPLETED", res["model"], res["usage"], res["latency_ms"]
            r.finished_at = datetime.now(timezone.utc)
            metrics.ai_jobs.labels("COMPLETED").inc()
            metrics.ai_latency.observe(res["latency_ms"] / 1000)
            audit.record(s, tenant_id, "ai.job", label="system", target=r.id, policy_version=a.policy_version, status="COMPLETED",
                         provider=r.provider, model=res["model"], latency_ms=res["latency_ms"], artifact=art.id, output_scan=status)
        except (NotCurrent, EgressRefused) as exc:
            stop("BLOCKED", str(exc))
        except (ProviderError, VaultError, storage.StorageError) as exc:
            stop("FAILED", str(exc))
        except Exception:
            log.exception("AI job crashed")
            stop("FAILED", "Something went wrong while writing the report. Nothing was released.")


def purge() -> dict:
    """Retention: delete expired payloads, reports and token mappings."""
    now, done = datetime.now(timezone.utc), {"payloads": 0, "artifacts": 0, "tokens": 0}
    with open_session(None) as s:
        tenants = list(s.scalars(select(Tenant.id)))
    for tid in tenants:
        with open_session(tid) as s:
            n = {"payloads": 0, "artifacts": 0, "tokens": 0}
            for art in s.scalars(select(Artifact).where(Artifact.tenant_id == tid, Artifact.expires_at < now, Artifact.release_status != "DELETED")):
                storage.delete(art.storage_ref)
                art.release_status = "DELETED"
                n["artifacts"] += 1
            for a in s.scalars(select(Assessment).where(Assessment.tenant_id == tid, Assessment.expires_at < now, Assessment.payload_ref.is_not(None))):
                storage.delete(a.payload_ref)
                a.payload_ref, a.status = None, "EXPIRED"
                n["payloads"] += 1
            try:
                n["tokens"] = get_vault().purge(str(tid))
            except VaultError:
                log.warning("vault unavailable, token purge will be retried")
            if any(n.values()):
                audit.record(s, tid, "retention.purge", **n)
            done = {k: done[k] + n[k] for k in done}
    return done


def recover_interrupted() -> None:
    """Local edition: jobs do not survive a restart, so say so instead of spinning."""
    with open_session(None) as s:
        tenants = list(s.scalars(select(Tenant.id)))
    for tid in tenants:
        with open_session(tid) as s:
            for r in s.scalars(select(AIRequest).where(AIRequest.tenant_id == tid, AIRequest.status.in_(["QUEUED", "RUNNING"]))):
                r.status, r.error = "FAILED", "PrivAI was restarted while this was running. Run it again."
            s.commit()


def start_retention_timer(stop: threading.Event) -> None:
    def loop():
        while not stop.wait(3600):
            try:
                purge()
            except Exception:
                log.exception("retention run failed")
    threading.Thread(target=loop, daemon=True, name="retention").start()
