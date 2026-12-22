from __future__ import annotations

import uuid

from celery import Celery
from celery.signals import worker_ready
from prometheus_client import start_http_server

from ..core.config import get_settings

cfg = get_settings()
celery = Celery("privai", broker=cfg.redis_url)
celery.conf.update(task_ignore_result=True, task_acks_late=True, worker_prefetch_multiplier=1, task_time_limit=900,
                   broker_connection_retry_on_startup=True, task_serializer="json", accept_content=["json"],
                   beat_schedule={"retention": {"task": "privai.retention", "schedule": 3600}})


@worker_ready.connect
def _metrics(**_) -> None:
    start_http_server(9100)


# Queue messages carry identifiers only, never data.
@celery.task(name="privai.ai_job")
def ai_job(tenant_id: str, request_id: str, approved_external: bool) -> None:
    from .jobs import run
    run(uuid.UUID(tenant_id), uuid.UUID(request_id), approved_external)


@celery.task(name="privai.retention")
def retention() -> dict:
    from .jobs import purge
    return purge()
