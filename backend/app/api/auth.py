from __future__ import annotations

import uuid

from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..audit import service as audit
from ..core import security
from ..core.config import get_settings
from ..core.permissions import ASSIGNABLE
from ..database.bootstrap import create_tenant, set_roles
from ..database.models import Tenant, User
from ..database.session import open_session
from .deps import COOKIE, Db, Who, client_ip, fail, tenant_by_code

router = APIRouter(prefix="/auth", tags=["auth"])


def _cookie(r: Response, token: str) -> None:
    cfg = get_settings()
    r.set_cookie(COOKIE, token, max_age=cfg.session_minutes * 60, httponly=True, secure=cfg.cookie_secure, samesite="strict", path="/")


def _needs_setup() -> bool:
    if get_settings().edition != "local":
        return False
    with open_session(None) as s:
        return not s.scalar(select(func.count()).select_from(Tenant))


@router.get("/config")
def config():
    cfg = get_settings()
    return {"edition": cfg.edition, "needs_setup": _needs_setup(), "sso": bool(cfg.oidc_issuer), "password_login": cfg.password_login,
            "ask_institution": cfg.edition == "enterprise"}


class Setup(BaseModel):
    institution: str = Field(min_length=2, max_length=200)
    email: str = Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+$")
    password: str = Field(max_length=200)


@router.post("/setup")
def setup(body: Setup, response: Response):
    if not _needs_setup():
        fail(409, "PrivAI is already set up. Sign in instead.")
    try:
        hashed = security.hash_password(body.password)
    except ValueError as exc:
        fail(422, str(exc))
    tid, uid = create_tenant("LOCAL", body.institution, body.email, hashed, ASSIGNABLE)
    _cookie(response, security.new_session(str(uid), str(tid), 0))
    return {"ok": True}


class Login(BaseModel):
    institution: str = Field("LOCAL", max_length=50)
    email: str = Field(max_length=255)
    password: str = Field(max_length=200)


@router.post("/login")
def login(body: Login, request: Request, response: Response):
    cfg = get_settings()
    if not cfg.password_login:
        fail(403, "Password sign-in is off. Use single sign-on.")
    lim = security.limiter()
    if not (lim.allow(f"login:{client_ip(request)}", cfg.login_attempts_per_minute * 3) and lim.allow(f"login:{body.email.lower()}", cfg.login_attempts_per_minute)):
        fail(429, "Too many attempts. Wait a minute and try again.")
    tenant = tenant_by_code(body.institution or "LOCAL")
    if tenant is None:
        security.check_password(None, body.password)
        fail(401, "The institution, email or password is wrong.")
    with open_session(tenant.id) as s:
        u = s.scalar(select(User).where(User.tenant_id == tenant.id, func.lower(User.email) == body.email.lower()))
        if not security.check_password(u.password_hash if u else None, body.password) or u.status != "ACTIVE":
            audit.record(s, tenant.id, "login.failed", decision="DENY", label="unknown", target=u.id if u else None)
            fail(401, "The institution, email or password is wrong.")
        audit.record(s, tenant.id, "login", label=u.email, target=u.id, method="password")
        _cookie(response, security.new_session(str(u.id), str(tenant.id), u.session_epoch))
    return {"ok": True}


@router.get("/me")
def me(who: Who, s: Db):
    t = s.get(Tenant, who.tenant_id)
    return {"id": str(who.id), "email": who.label, "department": who.department, "roles": sorted(who.roles),
            "permissions": sorted(who.permissions), "institution": t.name, "edition": get_settings().edition, "kind": who.kind}


@router.post("/logout")
def logout(who: Who, s: Db, response: Response):
    if who.kind == "user":
        s.get(User, who.id).session_epoch += 1  # ends every open session of this user
        audit.record(s, who.tenant_id, "logout", who)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/oidc/login")
def oidc_login():
    if not get_settings().oidc_issuer:
        fail(404, "Single sign-on is not configured.")
    try:
        url, state = security.oidc().start()
    except security.OIDCError as exc:
        fail(502, str(exc))
    r = RedirectResponse(url, 302)
    r.set_cookie("privai_oidc", state, max_age=600, httponly=True, secure=get_settings().cookie_secure, samesite="lax", path="/api/v1/auth/oidc")
    return r


@router.get("/oidc/callback")
def oidc_callback(request: Request, code: str = "", state: str = ""):
    cfg = get_settings()

    def back(msg: str):
        from urllib.parse import quote
        return RedirectResponse(f"/?login_error={quote(msg)}", 302)
    if not cfg.oidc_issuer:
        fail(404, "Single sign-on is not configured.")
    if not code:
        return back("The sign-in was cancelled.")
    try:
        claims = security.oidc().finish(code, state, request.cookies.get("privai_oidc", ""))
    except security.OIDCError as exc:
        return back(str(exc))
    tenant = tenant_by_code(cfg.oidc_tenant or cfg.bootstrap_tenant)
    if tenant is None:
        return back("No institution is linked to this sign-in service.")
    granted = security.claim(claims, cfg.oidc_role_claim) or []
    granted = [granted] if isinstance(granted, str) else granted
    roles = [r for r in ASSIGNABLE if r in {str(g).upper().removeprefix("PRIVAI_") for g in granted}]
    with open_session(tenant.id) as s:
        if not roles:
            audit.record(s, tenant.id, "login.failed", decision="DENY", label="sso", why="no PrivAI role assigned")
            return back("Your account has no PrivAI role. Ask your administrator to assign one.")
        subject = f"oidc:{claims['sub']}"
        u = s.scalar(select(User).where(User.tenant_id == tenant.id, User.external_subject == subject))
        email = claims.get("email") or claims.get("preferred_username") or claims["sub"]
        if u is None:
            if s.scalar(select(User).where(User.tenant_id == tenant.id, User.email == email)):
                return back("A local account already uses this email address. Ask your administrator to remove it.")
            u = User(id=uuid.uuid4(), tenant_id=tenant.id, external_subject=subject, email=email)
            s.add(u)
        if u.status != "ACTIVE" and u.created_at is not None:
            return back("Your account is disabled.")
        # The identity provider is the source of truth on every login
        u.display_name, u.department = claims.get("name", ""), str(security.claim(claims, cfg.oidc_department_claim) or "")
        s.flush()
        set_roles(s, u, roles)
        audit.record(s, tenant.id, "login", label=u.email, target=u.id, method="sso", roles=roles)
        r = RedirectResponse("/", 302)
        _cookie(r, security.new_session(str(u.id), str(tenant.id), u.session_epoch or 0))
        r.delete_cookie("privai_oidc", path="/api/v1/auth/oidc")
        return r
