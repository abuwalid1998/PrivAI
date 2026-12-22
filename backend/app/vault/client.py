"""One interface over the embedded (local) and remote (enterprise) vault."""
from __future__ import annotations

import json
from functools import lru_cache

import httpx

from ..core.config import Settings, get_settings
from ..core.service_auth import sign
from .kms import LocalKMS
from .service import VaultError, VaultService


class RemoteVault:
    def __init__(self, url: str, secret: str) -> None:
        self.secret = secret
        self.http = httpx.Client(base_url=url, timeout=60, trust_env=False)

    def _call(self, op: str, **args):
        path, body = f"/v1/{op}", json.dumps(args).encode()
        try:
            r = self.http.post(path, content=body, headers={
                "content-type": "application/json",
                "x-privai-service": sign(self.secret, "privai-vault", path, body)})
        except httpx.HTTPError as exc:
            raise VaultError("token vault is unavailable") from exc
        if r.status_code != 200:
            raise VaultError(f"token vault refused the request ({r.status_code})")
        return r.json()["result"]

    def __getattr__(self, op: str):
        if op.startswith("_"):
            raise AttributeError(op)
        import inspect
        sig = inspect.signature(getattr(VaultService, op))
        names = [p for p in sig.parameters if p != "self"]
        return lambda *a, **kw: self._call(op, **dict(zip(names, a)), **kw)

    def healthy(self) -> bool:
        try:
            return self.http.get("/health", timeout=5).status_code == 200
        except httpx.HTTPError:
            return False


def build_vault(cfg: Settings):
    if cfg.vault_mode == "remote":
        return RemoteVault(cfg.vault_url, cfg.vault_client_secret)
    folder = cfg.data_dir / "vault"
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    return VaultService(f"sqlite:///{folder.resolve()}/vault.db", LocalKMS(folder / "keyring.json"))


@lru_cache
def get_vault():
    return build_vault(get_settings())
