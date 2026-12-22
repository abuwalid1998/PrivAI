"""Passwords, sessions, API keys, OIDC and rate limiting."""
from __future__ import annotations

import base64
import hashlib
import secrets
import threading
import time
from functools import lru_cache

import httpx
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError

from .config import get_settings

_hasher = PasswordHasher()
_DUMMY = _hasher.hash("not-a-real-password")
MIN_PASSWORD = 12


def hash_password(pw: str) -> str:
    if len(pw) < MIN_PASSWORD:
        raise ValueError(f"Use at least {MIN_PASSWORD} characters.")
    return _hasher.hash(pw)


def check_password(stored: str | None, pw: str) -> bool:
    """Takes the same time whether or not the account exists."""
    try:
        return _hasher.verify(stored or _DUMMY, pw) and stored is not None
    except (Argon2Error, InvalidHashError):
        return False


def new_session(user_id: str, tenant_id: str, epoch: int) -> str:
    cfg, now = get_settings(), int(time.time())
    return jwt.encode({"sub": user_id, "tid": tenant_id, "ep": epoch, "aud": "privai-ui", "iat": now,
                       "exp": now + cfg.session_minutes * 60}, cfg.session_secret, algorithm="HS256")


def read_session(token: str) -> dict | None:
    try:
        return jwt.decode(token, get_settings().session_secret, algorithms=["HS256"], audience="privai-ui",
                          options={"require": ["exp", "sub", "tid", "ep"]})
    except jwt.PyJWTError:
        return None


# -- API keys: pvg_<tenant code>_<secret> ------------------------------------
def new_api_key(tenant_code: str) -> tuple[str, str]:
    key = f"pvg_{tenant_code}_{secrets.token_urlsafe(32)}"
    return key, hash_api_key(key)


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()  # 256-bit random input needs no slow hash


# -- OIDC authorization code flow with PKCE -----------------------------------
class OIDCError(Exception):
    pass


class OIDC:
    def __init__(self) -> None:
        self.cfg = get_settings()
        url = self.cfg.oidc_discovery_url or self.cfg.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration"
        try:
            self.meta = httpx.get(url, timeout=10).raise_for_status().json()
        except httpx.HTTPError as exc:
            raise OIDCError("The sign-in service cannot be reached.") from exc
        if self.meta["issuer"].rstrip("/") != self.cfg.oidc_issuer.rstrip("/"):
            raise OIDCError("The sign-in service reports a different issuer than configured.")
        self.jwks = jwt.PyJWKClient(self.meta["jwks_uri"], cache_keys=True)

    @property
    def redirect_uri(self) -> str:
        return self.cfg.public_url.rstrip("/") + "/api/v1/auth/oidc/callback"

    def start(self) -> tuple[str, str]:
        """(URL to visit, signed state for the cookie)."""
        state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        q = {"response_type": "code", "client_id": self.cfg.oidc_client_id, "redirect_uri": self.redirect_uri, "scope": "openid email profile",
             "state": state, "nonce": nonce, "code_challenge": challenge, "code_challenge_method": "S256"}
        if self.cfg.oidc_required_acr:
            q["acr_values"] = self.cfg.oidc_required_acr
        cookie = jwt.encode({"s": state, "n": nonce, "v": verifier, "aud": "privai-oidc", "exp": int(time.time()) + 600},
                            self.cfg.session_secret, algorithm="HS256")
        return str(httpx.URL(self.meta["authorization_endpoint"], params=q)), cookie

    def finish(self, code: str, state: str, cookie: str) -> dict:
        try:
            c = jwt.decode(cookie, self.cfg.session_secret, algorithms=["HS256"], audience="privai-oidc")
        except jwt.PyJWTError as exc:
            raise OIDCError("The sign-in took too long. Try again.") from exc
        if not secrets.compare_digest(c["s"], state):
            raise OIDCError("The sign-in response does not match the request.")
        try:
            r = httpx.post(self.meta["token_endpoint"], timeout=10, data={
                "grant_type": "authorization_code", "code": code, "redirect_uri": self.redirect_uri, "code_verifier": c["v"],
                "client_id": self.cfg.oidc_client_id, "client_secret": self.cfg.oidc_client_secret})
        except httpx.HTTPError as exc:
            raise OIDCError("The sign-in service cannot be reached.") from exc
        if r.status_code != 200:
            raise OIDCError("The sign-in service refused the login.")
        try:
            token = r.json()["id_token"]
            claims = jwt.decode(token, self.jwks.get_signing_key_from_jwt(token).key, algorithms=["RS256", "ES256", "PS256"],
                                audience=self.cfg.oidc_client_id, issuer=self.meta["issuer"], options={"require": ["exp", "iat", "sub"]}, leeway=30)
        except (jwt.PyJWTError, KeyError) as exc:
            raise OIDCError("The identity token is not valid.") from exc
        if claims.get("nonce") != c["n"]:
            raise OIDCError("The identity token does not match this login.")
        if self.cfg.oidc_required_acr and claims.get("acr") != self.cfg.oidc_required_acr:
            raise OIDCError("This sign-in did not use the required multi-factor method.")
        return claims


@lru_cache(1)
def oidc() -> OIDC:
    return OIDC()


def claim(claims: dict, path: str):
    """'realm_access.roles' style lookup."""
    for p in path.split("."):
        claims = claims.get(p) if isinstance(claims, dict) else None
    return claims


# -- rate limiting -------------------------------------------------------------
class Limiter:
    def __init__(self) -> None:
        self._hits: dict[tuple, int] = {}
        self._lock = threading.Lock()
        url = get_settings().redis_url
        self._redis = None
        if url:
            import redis
            self._redis = redis.Redis.from_url(url, socket_timeout=2)

    def allow(self, bucket: str, limit: int) -> bool:
        window = int(time.time() // 60)
        if self._redis is not None:
            try:
                key = f"rl:{hashlib.sha256(bucket.encode()).hexdigest()[:24]}:{window}"
                n = self._redis.incr(key)
                if n == 1:
                    self._redis.expire(key, 90)
                return n <= limit
            except Exception:
                pass  # fall back to this process's own count
        with self._lock:
            for k in [k for k in self._hits if k[1] < window]:
                del self._hits[k]
            self._hits[(bucket, window)] = self._hits.get((bucket, window), 0) + 1
            return self._hits[(bucket, window)] <= limit


@lru_cache(1)
def limiter() -> Limiter:
    return Limiter()
