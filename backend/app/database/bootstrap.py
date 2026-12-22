from __future__ import annotations

import uuid

from sqlalchemy import delete
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..core.config import get_settings
from ..policies.model import starter_policy
from .models import Policy, Tenant, User, UserRole
from .session import open_session


def set_roles(s: Session, u: User, roles: list[str]) -> None:
    s.execute(delete(UserRole).where(UserRole.user_id == u.id))
    s.add_all([UserRole(user_id=u.id, role=r, tenant_id=u.tenant_id) for r in roles])


def create_tenant(code: str, name: str, email: str, password_hash: str | None, roles: list[str], department: str = "Operations") -> tuple[uuid.UUID, uuid.UUID]:
    tid, uid, cfg = uuid.uuid4(), uuid.uuid4(), get_settings()
    with open_session(None) as s:
        s.add(Tenant(id=tid, name=name, code=code.upper(), deployment_mode="LOCAL" if cfg.edition == "local" else "ON_PREM"))
        s.commit()
    with open_session(tid) as s:
        u = User(id=uid, tenant_id=tid, external_subject=f"local:{uid}", email=email, department=department, password_hash=password_hash)
        s.add(u)
        s.flush()
        set_roles(s, u, roles)
        s.add(Policy(tenant_id=tid, name="Customer reporting", version=1, status="ACTIVE", created_by=uid,
                     policy_json=starter_policy().model_dump()))
        audit.record(s, tid, "tenant.created", label="setup", institution=name, starter_policy=1)
    return tid, uid
