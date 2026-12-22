"""PrivAI Guard API and web app."""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import metrics
from .ai_gateway.providers.base import ProviderError
from .api import auth, manage, start, work
from .artifacts.storage import StorageError
from .core.config import get_settings
from .database.session import engine, init_schema
from .discovery import ner
from .vault.client import get_vault
from .vault.service import VaultError
from .workers import jobs

log = logging.getLogger("privai")
CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


class BodyLimit:
    """Stops reading an oversized request, whether or not it declares a length."""

    def __init__(self, app, limit: int) -> None:
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        declared = dict(scope["headers"]).get(b"content-length", b"0")
        if declared.isdigit() and int(declared) > self.limit:
            return await JSONResponse({"detail": {"message": "The request is too large."}}, 413)(scope, receive, send)
        seen = 0

        async def counted():
            nonlocal seen
            msg = await receive()
            seen += len(msg.get("body", b""))
            if seen > self.limit:
                return {"type": "http.disconnect"}
            return msg
        await self.app(scope, counted, send)


def create_app() -> FastAPI:
    cfg = get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        stop = threading.Event()
        if cfg.edition == "local":
            init_schema(engine())
            jobs.recover_interrupted()
            jobs.start_retention_timer(stop)
        threading.Thread(target=ner.available, daemon=True).start()  # load the model before the first request
        yield
        stop.set()

    app = FastAPI(title="PrivAI Guard", version="1.0.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url="/api/openapi.json")
    app.add_middleware(BodyLimit, limit=(cfg.max_upload_mb + 1) * 1024 * 1024)
    # Refusing unknown Host headers stops a web page from reaching a localhost install through DNS rebinding
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[h.strip() for h in cfg.allowed_hosts.split(",")])

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        metrics.http.labels(request.method, response.status_code).inc()
        h = response.headers
        h["content-security-policy"], h["x-content-type-options"], h["referrer-policy"] = CSP, "nosniff", "no-referrer"
        h["x-frame-options"], h["permissions-policy"] = "DENY", "camera=(), microphone=(), geolocation=()"
        if request.url.path.startswith("/api"):
            h.setdefault("cache-control", "no-store")
        if cfg.cookie_secure:
            h["strict-transport-security"] = "max-age=31536000"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(_, exc: RequestValidationError):
        e = exc.errors()[0]  # field and problem only: echoing the input could echo personal data
        return JSONResponse({"detail": {"message": f"{'.'.join(str(x) for x in e['loc'][1:]) or 'request'}: {e['msg']}"}}, 422)

    async def closed(_, exc: Exception):
        log.error("fail closed: %s: %s", type(exc).__name__, exc)
        return JSONResponse({"detail": {"message": f"Nothing was released: {exc}."}}, 503)
    for kind in (VaultError, StorageError, ProviderError):
        app.add_exception_handler(kind, closed)

    @app.exception_handler(OperationalError)
    async def no_database(_, exc: OperationalError):
        log.error("fail closed: database: %s", type(exc.orig).__name__)
        return JSONResponse({"detail": {"message": "The database cannot be reached. Nothing was released. Try again shortly."}}, 503)

    @app.exception_handler(Exception)
    async def crash(_, exc: Exception):
        log.exception("unhandled error", exc_info=exc)
        return JSONResponse({"detail": {"message": "Something went wrong. Nothing was released."}}, 500)

    for r in (auth.router, start.router, work.router, manage.router):
        app.include_router(r, prefix="/api/v1")

    @app.get("/health", include_in_schema=False)
    def health():
        try:
            with engine().connect() as c:
                c.execute(text("SELECT 1"))
            db = True
        except Exception:
            db = False
        state = {"database": db, "vault": get_vault().healthy(), "detector": ner.available()}
        return JSONResponse({"status": "ok" if all(state.values()) else "degraded", **state}, 200 if db else 503)

    @app.get("/metrics", include_in_schema=False)
    def prom():
        return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    static = cfg.static_dir or Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if (static / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse({"detail": {"message": "Not found."}}, 404)
            f = (static / path).resolve()
            return FileResponse(f if path and f.is_file() and f.is_relative_to(static.resolve()) else static / "index.html",
                                headers={"cache-control": "no-cache"})
    return app


if __name__ != "__main__":
    app = create_app()
