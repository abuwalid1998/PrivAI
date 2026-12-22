"""Signed calls between PrivAI services.

Each request carries a 60-second HS256 token bound to the audience, the path and
the SHA-256 of the body, so a captured token cannot be replayed with other
content. The vault and the gateway use different secrets.
"""
from __future__ import annotations

import hashlib
import threading
import time
import uuid

import jwt


class ServiceAuthError(Exception):
    pass


def sign(secret: str, audience: str, path: str, body: bytes) -> str:
    now = int(time.time())
    return jwt.encode(
        {"aud": audience, "path": path, "bsh": hashlib.sha256(body).hexdigest(),
         "iat": now, "exp": now + 60, "jti": uuid.uuid4().hex},
        secret, algorithm="HS256",
    )


class ReplayGuard:
    def __init__(self) -> None:
        self._seen: dict[str, float] = {}
        self._lock = threading.Lock()

    def check(self, jti: str) -> None:
        now = time.time()
        with self._lock:
            for old in [k for k, exp in self._seen.items() if exp < now]:
                del self._seen[old]
            if jti in self._seen:
                raise ServiceAuthError("replayed request")
            self._seen[jti] = now + 90


def verify(secret: str, audience: str, path: str, body: bytes, token: str, guard: ReplayGuard) -> None:
    try:
        claims = jwt.decode(token, secret, algorithms=["HS256"], audience=audience,
                            options={"require": ["exp", "iat", "jti", "aud"]}, leeway=5)
    except jwt.PyJWTError as exc:
        raise ServiceAuthError("invalid service token") from exc
    if claims.get("path") != path or claims.get("bsh") != hashlib.sha256(body).hexdigest():
        raise ServiceAuthError("token does not match this request")
    guard.check(claims["jti"])
