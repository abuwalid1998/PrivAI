"""The vault's own database: separate from the application database, with
separate credentials. Nothing outside this package reads these tables."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Index, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class VaultBase(DeclarativeBase):
    pass


def now() -> datetime:
    return datetime.now(timezone.utc)


class TokenMapping(VaultBase):
    __tablename__ = "token_mappings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "token", "scope_id"),
        # NULL fingerprints (random tokens) are distinct, so this only constrains linkable ones.
        Index("ux_token_fp", "tenant_id", "scope_id", "entity_type", "fingerprint", unique=True),
        Index("ix_token_expiry", "expires_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(64))
    token: Mapped[str] = mapped_column(String(200))
    entity_type: Mapped[str] = mapped_column(String(100))
    scope_id: Mapped[str] = mapped_column(String(200))
    # Keyed HMAC of the value; NULL for random tokens, which stay unlinkable.
    fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    auth_tag: Mapped[bytes] = mapped_column(LargeBinary)
    wrapped_dek: Mapped[bytes] = mapped_column(LargeBinary)
    key_version: Mapped[str] = mapped_column(String(100))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class VaultAccess(VaultBase):
    """The vault's independent record of every decrypt, kept apart from the
    application audit trail so the two can be reconciled."""
    __tablename__ = "vault_access_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    operation: Mapped[str] = mapped_column(String(40))
    actor: Mapped[str] = mapped_column(String(100))
    scope_id: Mapped[str] = mapped_column(Text)
    count: Mapped[int] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
