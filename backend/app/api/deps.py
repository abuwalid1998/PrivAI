from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timezone
from typing import Annotated, Iterator

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import security
from ..core.config import get_settings
from ..core.permissions import Principal
from ..database.models import ApiKey, Tenant, User, UserRole
from ..database.session import open_session

COOKIE = "privai_session"


def fail(status: int, message: str, **extra):
    raise HTTPException(status, {"message": message, **extra})


def client_ip(request: Request) -> str:
    # uvicorn rewrites this from X-Forwarded-For only for proxies we trust
    return request.client.host if request.client else "?"


def tenant_by_code(code: str) -> Tenant | None:
    with open_session(None) as s:
        return s.scalar(select(Tenant).where(Tenant.code == code.upper(), Tenant.status == "ACTIVE"))


def load_principal(s: Session, user: User, code: str) -> Principal:
    roles = set(s.scalars(select(UserRole.role).where(UserRole.user_id == user.id)))
    return Principal(user.id, user.tenant_id, code, user.email, "user", user.department, roles)


def get_principal(request: Request) -> Principal:
    """The tenant always comes from verified credentials, never from the request body."""
    cfg = get_settings()
    auth = request.headers.get("authorization", "")
    who = None
    if auth.lower().startswith("bearer pvg_"):
        key = auth[7:].strip()
        tenant = tenant_by_code(key.split("_")[1]) if key.count("_") >= 2 else None
        if tenant:
            with open_session(tenant.id) as s:
                k = s.scalar(select(ApiKey).where(ApiKey.tenant_id == tenant.id, ApiKey.key_hash == security.hash_api_key(key), ApiKey.status == "ACTIVE"))
                exp = k.expires_at if k else None
                if exp and exp.tzinfo is None:
                    exp = exp.replace(tzinfo=timezone.utc)
                if k and (exp is None or exp > datetime.now(timezone.utc)):
                    k.last_used_at = datetime.now(timezone.utc)
                    s.commit()
                    who = Principal(k.id, tenant.id, tenant.code, f"agent:{k.name}", "agent", k.department, {"AGENT"})
    elif token := request.cookies.get(COOKIE):
        claims = security.read_session(token)
        if claims:
            # A page on another site can send the cookie but not this header.
            if request.method not in ("GET", "HEAD") and not secrets.compare_digest(request.headers.get("x-privai-csrf", ""), "1"):
                fail(403, "Missing request header. Reload the page and try again.")
            tid = uuid.UUID(claims["tid"])
            with open_session(tid) as s:
                u = s.get(User, uuid.UUID(claims["sub"]))
                t = s.get(Tenant, tid)
                if u and t and t.status == "ACTIVE" and u.status == "ACTIVE" and u.session_epoch == claims["ep"]:
                    who = load_principal(s, u, t.code)
    if who is None:
        fail(401, "Sign in to continue.")
    if not security.limiter().allow(f"p:{who.id}", cfg.rate_limit_per_minute):
        fail(429, "Too many requests. Wait a minute and try again.")
    request.state.principal = who
    return who


Who = Annotated[Principal, Depends(get_principal)]


def get_db(who: Who) -> Iterator[Session]:
    with open_session(who.tenant_id) as s:
        yield s


Db = Annotated[Session, Depends(get_db)]


def need(*permissions: str):
    """Allows the call if the caller holds any of the permissions."""
    def check(who: Who, s: Db) -> Principal:
        if not any(who.can(p) for p in permissions):
            from ..audit import service as audit
            audit.record(s, who.tenant_id, "access.denied", who, decision="DENY", needed=list(permissions))
            fail(403, "Your role does not allow this.")
        return who
    return Depends(check)
