from __future__ import annotations

import json
from functools import lru_cache

import httpx

from ..core.config import get_settings
from ..core.service_auth import sign
from .gateway import EgressRefused, Gateway
from .providers.base import ProviderError


class RemoteGateway:
    def __init__(self, url: str, secret: str) -> None:
        self.secret, self.http = secret, httpx.Client(base_url=url, timeout=httpx.Timeout(620, connect=5), trust_env=False)

    def _call(self, op: str, args: dict):
        path, body = f"/v1/{op}", json.dumps(args).encode()
        try:
            r = self.http.post(path, content=body, headers={
                "content-type": "application/json", "x-privai-service": sign(self.secret, "privai-gateway", path, body)})
        except httpx.HTTPError as exc:
            raise ProviderError("the AI gateway is unavailable") from exc
        if r.status_code == 200:
            return r.json()["result"]
        detail = r.json().get("detail", "") if "json" in r.headers.get("content-type", "") else ""
        raise (EgressRefused if r.status_code == 403 else ProviderError)(detail or f"gateway error {r.status_code}")

    def generate(self, **kw) -> dict:
        return self._call("generate", kw)

    def list_providers(self) -> list[dict]:
        return self._call("list_providers", {})


@lru_cache
def get_gateway():
    cfg = get_settings()
    return RemoteGateway(cfg.gateway_url, cfg.gateway_client_secret) if cfg.gateway_mode == "remote" else Gateway()
