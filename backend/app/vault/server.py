"""The vault as its own service (enterprise edition).

Holds the only database credentials for token mappings and the only KMS
credentials. Requires a signed request; not reachable from the AI gateway."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic_settings import BaseSettings, SettingsConfigDict

from ..core.config import SECRETS_DIR
from ..core.service_auth import ReplayGuard, ServiceAuthError, verify
from .kms import LocalKMS, TransitKMS
from .service import VaultError, VaultService


class VaultSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PRIVAI_VAULT_", extra="ignore",
                                      secrets_dir=SECRETS_DIR if Path(SECRETS_DIR).is_dir() else None)
    database_url: str = ""
    client_secret: str = ""
    kms: Literal["local", "transit"] = "local"
    keyring: Path = Path("/var/lib/privai-vault/keyring.json")
    transit_addr: str = ""
    transit_token: str = ""
    transit_mount: str = "transit"


OPS = {"tokenize", "detokenize", "leaked", "new_data_key", "open_data_key", "rotate", "revoke", "purge", "stats"}


def build_kms(cfg: VaultSettings):
    if cfg.kms == "transit":
        return TransitKMS(cfg.transit_addr, cfg.transit_token, cfg.transit_mount)
    return LocalKMS(cfg.keyring)


def create_app(cfg: VaultSettings | None = None, service: VaultService | None = None) -> FastAPI:
    cfg = cfg or VaultSettings()
    if len(cfg.client_secret) < 32:
        raise RuntimeError("PRIVAI_VAULT_CLIENT_SECRET must be at least 32 characters")
    svc = service or VaultService(cfg.database_url, build_kms(cfg))
    guard = ReplayGuard()
    app = FastAPI(title="PrivAI Vault", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health():
        ok = svc.healthy()
        return JSONResponse({"status": "ok" if ok else "unavailable"}, 200 if ok else 503)

    @app.post("/v1/{op}")
    async def call(op: str, request: Request):
        body = await request.body()
        try:
            verify(cfg.client_secret, "privai-vault", f"/v1/{op}", body,
                   request.headers.get("x-privai-service", ""), guard)
        except ServiceAuthError as exc:
            raise HTTPException(401, "unauthorised") from exc
        if op not in OPS:
            raise HTTPException(404)
        from starlette.concurrency import run_in_threadpool
        try:
            args = await request.json()
            return {"result": await run_in_threadpool(getattr(svc, op), **args)}
        except VaultError as exc:
            raise HTTPException(503, str(exc)) from exc
        except TypeError as exc:
            raise HTTPException(422, "bad arguments") from exc

    return app
