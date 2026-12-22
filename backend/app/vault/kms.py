"""Key-encryption-key providers. KEKs never enter a PrivAI database.

* ``LocalKMS``   - keyring file (mode 0600). For localhost and evaluation.
* ``TransitKMS`` - HashiCorp Vault / OpenBao Transit engine. KEKs never leave the
  KMS, which can itself be sealed by an HSM.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import threading
from pathlib import Path
from typing import Protocol

import httpx

from . import crypto


class KMSError(Exception):
    pass


class KMS(Protocol):
    def wrap(self, tenant: str, dek: bytes) -> tuple[bytes, str]: ...
    def unwrap(self, tenant: str, wrapped: bytes, version: str) -> bytes: ...
    def hmac_many(self, tenant: str, messages: list[bytes]) -> list[bytes]: ...
    def rotate(self, tenant: str) -> str: ...
    def revoke_below(self, tenant: str, version: str) -> None: ...
    def healthy(self) -> bool: ...


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


class LocalKMS:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()

    def _load(self) -> dict:
        if not self.path.exists():
            return {}
        return json.loads(self.path.read_text())

    def _save(self, ring: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(ring, fh)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)

    def _tenant(self, tenant: str) -> dict:
        ring = self._load()
        if tenant not in ring:
            ring[tenant] = {"current": 1, "keys": {"1": b64(crypto.new_dek())}, "hmac": b64(os.urandom(32))}
            self._save(ring)
        return ring[tenant]

    def _key(self, tenant: str, version: str) -> bytes:
        key = self._tenant(tenant)["keys"].get(str(version))
        if not key:
            raise KMSError("key version is revoked or unknown")
        return base64.b64decode(key)

    def wrap(self, tenant: str, dek: bytes) -> tuple[bytes, str]:
        with self._lock:
            version = str(self._tenant(tenant)["current"])
            s = crypto.seal(self._key(tenant, version), dek, crypto.aad("kek", tenant, version))
        return s.nonce + s.ciphertext + s.tag, version

    def unwrap(self, tenant: str, wrapped: bytes, version: str) -> bytes:
        with self._lock:
            key = self._key(tenant, version)
        s = crypto.Sealed(wrapped[:crypto.NONCE], wrapped[crypto.NONCE:-crypto.TAG], wrapped[-crypto.TAG:])
        return crypto.open_(key, s, crypto.aad("kek", tenant, version))

    def hmac_many(self, tenant: str, messages: list[bytes]) -> list[bytes]:
        with self._lock:
            key = base64.b64decode(self._tenant(tenant)["hmac"])
        return [hmac.new(key, m, hashlib.sha256).digest() for m in messages]

    def rotate(self, tenant: str) -> str:
        with self._lock:
            self._tenant(tenant)
            ring = self._load()
            ring[tenant]["current"] += 1
            version = str(ring[tenant]["current"])
            ring[tenant]["keys"][version] = b64(crypto.new_dek())
            self._save(ring)
        return version

    def revoke_below(self, tenant: str, version: str) -> None:
        with self._lock:
            ring = self._load()
            keys = ring[tenant]["keys"]
            ring[tenant]["keys"] = {v: k for v, k in keys.items() if int(v) >= int(version)}
            self._save(ring)

    def healthy(self) -> bool:
        try:
            self._load()
            return True
        except Exception:
            return False


class TransitKMS:
    """One AES-256-GCM key plus one HMAC key per tenant in a Transit mount."""

    def __init__(self, addr: str, token: str, mount: str = "transit", prefix: str = "privai") -> None:
        self.mount, self.prefix = mount, prefix
        self.http = httpx.Client(base_url=addr.rstrip("/"), headers={"X-Vault-Token": token}, timeout=10,
                                 trust_env=False)
        self._ready: set[str] = set()

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        try:
            r = self.http.request(method, f"/v1/{self.mount}/{path}", json=body)
        except httpx.HTTPError as exc:
            raise KMSError("KMS unreachable") from exc
        if r.status_code >= 400:
            raise KMSError(f"KMS refused {path.split('/')[0]} ({r.status_code})")
        return r.json().get("data", {}) if r.content else {}

    def _name(self, tenant: str) -> str:
        name = f"{self.prefix}-{tenant}"
        if name not in self._ready:
            self._call("POST", f"keys/{name}", {"type": "aes256-gcm96"})
            self._call("POST", f"keys/{name}-hmac", {"type": "aes256-gcm96"})
            self._ready.add(name)
        return name

    def wrap(self, tenant: str, dek: bytes) -> tuple[bytes, str]:
        ct = self._call("POST", f"encrypt/{self._name(tenant)}", {"plaintext": b64(dek)})["ciphertext"]
        return ct.encode(), ct.split(":")[1].lstrip("v")

    def unwrap(self, tenant: str, wrapped: bytes, version: str) -> bytes:
        out = self._call("POST", f"decrypt/{self._name(tenant)}", {"ciphertext": wrapped.decode()})
        return base64.b64decode(out["plaintext"])

    def hmac_many(self, tenant: str, messages: list[bytes]) -> list[bytes]:
        if not messages:
            return []
        out = self._call("POST", f"hmac/{self._name(tenant)}-hmac",
                         {"batch_input": [{"input": b64(m)} for m in messages], "algorithm": "sha2-256"})
        return [base64.b64decode(r["hmac"].split(":")[2]) for r in out["batch_results"]]

    def rotate(self, tenant: str) -> str:
        name = self._name(tenant)
        self._call("POST", f"keys/{name}/rotate")
        return str(self._call("GET", f"keys/{name}")["latest_version"])

    def revoke_below(self, tenant: str, version: str) -> None:
        self._call("POST", f"keys/{self._name(tenant)}/config", {"min_decryption_version": int(version)})

    def healthy(self) -> bool:
        try:
            r = self.http.get("/v1/sys/health", params={"standbyok": "true"})
            return r.status_code == 200
        except httpx.HTTPError:
            return False
