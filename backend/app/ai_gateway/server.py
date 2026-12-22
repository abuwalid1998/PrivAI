"""The AI gateway as its own service (enterprise edition)."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from pydantic_settings import BaseSettings, SettingsConfigDict
from starlette.concurrency import run_in_threadpool

from ..core.config import SECRETS_DIR
from ..core.service_auth import ReplayGuard, ServiceAuthError, verify
from .gateway import EgressRefused, Gateway
from .providers.base import ProviderError


class GatewaySettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PRIVAI_GATEWAY_", extra="ignore",
                                      secrets_dir=SECRETS_DIR if Path(SECRETS_DIR).is_dir() else None)
    client_secret: str = ""


def create_app(cfg: GatewaySettings | None = None, gateway: Gateway | None = None) -> FastAPI:
    cfg = cfg or GatewaySettings()
    if len(cfg.client_secret) < 32:
        raise RuntimeError("PRIVAI_GATEWAY_CLIENT_SECRET must be at least 32 characters")
    gw, guard = gateway or Gateway(), ReplayGuard()
    app = FastAPI(title="PrivAI AI Gateway", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/v1/{op}")
    async def call(op: str, request: Request):
        body = await request.body()
        try:
            verify(cfg.client_secret, "privai-gateway", f"/v1/{op}", body, request.headers.get("x-privai-service", ""), guard)
        except ServiceAuthError as exc:
            raise HTTPException(401, "unauthorised") from exc
        if op not in {"generate", "list_providers"}:
            raise HTTPException(404)
        try:
            return {"result": await run_in_threadpool(getattr(gw, op), **(await request.json()))}
        except EgressRefused as exc:
            raise HTTPException(403, str(exc)) from exc
        except ProviderError as exc:
            raise HTTPException(502, str(exc)) from exc

    return app
