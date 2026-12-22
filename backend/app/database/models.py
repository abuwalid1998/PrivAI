from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

Json = JSON().with_variant(JSONB(), "postgresql")
Seq = BigInteger().with_variant(Integer(), "sqlite")


class Base(DeclarativeBase):
    pass


def now() -> datetime:
    return datetime.now(timezone.utc)


def pk():
    return mapped_column(primary_key=True, default=uuid.uuid4)


def tenant_fk():
    return mapped_column(ForeignKey("tenants.id"), index=True)


def ts(default=now, nullable=False):
    return mapped_column(DateTime(timezone=True), default=default, nullable=nullable)


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str] = mapped_column(String(50), unique=True)
    deployment_mode: Mapped[str] = mapped_column(String(30), default="ON_PREM")
    status: Mapped[str] = mapped_column(String(30), default="ACTIVE")
    settings: Mapped[dict] = mapped_column(Json, default=dict)
    created_at: Mapped[datetime] = ts()


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("tenant_id", "external_subject"), UniqueConstraint("tenant_id", "email"))
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    external_subject: Mapped[str] = mapped_column(String(255))
    email: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(200), default="")
    department: Mapped[str] = mapped_column(String(150), default="")
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="ACTIVE")
    session_epoch: Mapped[int] = mapped_column(Integer, default=0)  # bump to end all sessions
    created_at: Mapped[datetime] = ts()


class UserRole(Base):
    __tablename__ = "user_roles"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(40), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = tenant_fk()


class ApiKey(Base):
    __tablename__ = "api_keys"
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    name: Mapped[str] = mapped_column(String(120))
    key_hash: Mapped[str] = mapped_column(String(64))
    department: Mapped[str] = mapped_column(String(150), default="")
    status: Mapped[str] = mapped_column(String(30), default="ACTIVE")
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime | None] = ts(None, True)
    last_used_at: Mapped[datetime | None] = ts(None, True)
    created_at: Mapped[datetime] = ts()


class DataSource(Base):
    __tablename__ = "data_sources"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    name: Mapped[str] = mapped_column(String(200))
    source_type: Mapped[str] = mapped_column(String(50))
    classification: Mapped[int] = mapped_column(Integer, default=2)
    # Name of a secret that holds the connection URL. Never the URL itself.
    configuration_ref: Mapped[str] = mapped_column(Text, default="")
    relation: Mapped[str] = mapped_column(String(200), default="")
    departments: Mapped[list] = mapped_column(Json, default=list)
    created_at: Mapped[datetime] = ts()


class DictionaryTerm(Base):
    __tablename__ = "dictionary_terms"
    __table_args__ = (UniqueConstraint("tenant_id", "term"),)
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    term: Mapped[str] = mapped_column(String(200))
    entity_type: Mapped[str] = mapped_column(String(60), default="INSTITUTIONAL_TERM")
    match: Mapped[str] = mapped_column(String(10), default="value")  # value | field


class Policy(Base):
    __tablename__ = "policies"
    __table_args__ = (UniqueConstraint("tenant_id", "name", "version"), Index("ix_policy_status", "tenant_id", "status"))
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    name: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default="DRAFT")  # DRAFT PENDING ACTIVE ARCHIVED REJECTED
    policy_json: Mapped[dict] = mapped_column(Json)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = ts()


class Assessment(Base):
    """One protected task: what came in, what was done to it, and the decision."""
    __tablename__ = "assessments"
    __table_args__ = (Index("ix_assess_time", "tenant_id", "created_at"),)
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("data_sources.id"), nullable=True)
    policy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("policies.id"))
    policy_version: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = mapped_column()
    created_by_kind: Mapped[str] = mapped_column(String(10), default="user")
    department: Mapped[str] = mapped_column(String(150), default="")
    source_label: Mapped[str] = mapped_column(String(80), default="")
    purpose: Mapped[str] = mapped_column(String(100))
    scope: Mapped[str] = mapped_column(String(200))
    provider: Mapped[str] = mapped_column(String(100))
    records: Mapped[int] = mapped_column(Integer, default=0)
    original_score: Mapped[float] = mapped_column(Float)
    residual_score: Mapped[float] = mapped_column(Float)
    risk_reduction: Mapped[float | None] = mapped_column(Float, nullable=True)
    classification: Mapped[int] = mapped_column(Integer, default=0)
    residual_classification: Mapped[int] = mapped_column(Integer, default=0)
    decision: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30))  # APPROVED REVIEW BLOCKED REJECTED EXPIRED
    explanation: Mapped[dict] = mapped_column(Json)
    tokens: Mapped[dict] = mapped_column(Json, default=dict)  # token -> [entity type, scope]; no values
    payload_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime | None] = ts(None, True)
    created_at: Mapped[datetime] = ts()


class AIRequest(Base):
    __tablename__ = "ai_requests"
    __table_args__ = (UniqueConstraint("tenant_id", "idempotency_key"),)
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    assessment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("assessments.id"), index=True)
    requested_by: Mapped[uuid.UUID] = mapped_column()
    provider: Mapped[str] = mapped_column(String(100))
    model: Mapped[str] = mapped_column(String(150), default="")
    task_type: Mapped[str] = mapped_column(String(100), default="report")
    status: Mapped[str] = mapped_column(String(40), default="QUEUED")  # QUEUED RUNNING COMPLETED FAILED CANCELLED BLOCKED
    error: Mapped[str] = mapped_column(Text, default="")
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    usage: Mapped[dict] = mapped_column(Json, default=dict)
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = ts()
    finished_at: Mapped[datetime | None] = ts(None, True)


class Artifact(Base):
    __tablename__ = "artifacts"
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    request_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_requests.id"), nullable=True)
    assessment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("assessments.id"), index=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("artifacts.id"), nullable=True)
    owner_id: Mapped[uuid.UUID] = mapped_column()
    mode: Mapped[str] = mapped_column(String(20), default="tokenized")  # tokenized masked reidentified
    format: Mapped[str] = mapped_column(String(10), default="md")
    classification: Mapped[int] = mapped_column(Integer, default=2)
    storage_ref: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    output_scan_status: Mapped[str] = mapped_column(String(40))  # PASSED FLAGGED
    scan_findings: Mapped[list] = mapped_column(Json, default=list)
    release_status: Mapped[str] = mapped_column(String(40))  # AVAILABLE HELD REJECTED DELETED
    expires_at: Mapped[datetime | None] = ts(None, True)
    created_at: Mapped[datetime] = ts()


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    kind: Mapped[str] = mapped_column(String(30))  # assessment artifact detokenize
    target_id: Mapped[uuid.UUID] = mapped_column()
    department: Mapped[str] = mapped_column(String(150), default="")
    requested_by: Mapped[uuid.UUID] = mapped_column()
    requested_by_label: Mapped[str] = mapped_column(String(255), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    details: Mapped[dict] = mapped_column(Json, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="PENDING")  # PENDING APPROVED REJECTED USED
    decided_by: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    decision_note: Mapped[str] = mapped_column(Text, default="")
    expires_at: Mapped[datetime | None] = ts(None, True)
    decided_at: Mapped[datetime | None] = ts(None, True)
    created_at: Mapped[datetime] = ts()


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (UniqueConstraint("tenant_id", "seq"), Index("ix_audit_time", "tenant_id", "created_at"))
    id: Mapped[uuid.UUID] = pk()
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    seq: Mapped[int] = mapped_column(Seq)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    actor_label: Mapped[str] = mapped_column(String(255), default="")
    event_type: Mapped[str] = mapped_column(String(100), index=True)
    target_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    decision: Mapped[str | None] = mapped_column(String(40), nullable=True)
    policy_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    event_metadata: Mapped[dict] = mapped_column(Json, default=dict)
    previous_hash: Mapped[str] = mapped_column(String(128))
    event_hash: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = ts()


TENANT_TABLES = [t.name for t in Base.metadata.sorted_tables if "tenant_id" in t.columns]
