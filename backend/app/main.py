from __future__ import annotations

import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import update
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.routes import router
from app.database import session_scope
from app.models import tables as t
from app.services import reset

log = logging.getLogger("lifegraph")
LOCAL_ORIGIN = re.compile(r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$")
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
       "connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'")


@asynccontextmanager
async def lifespan(_: FastAPI):
    reset.initialise()
    with session_scope() as db:  # a run cut off by a restart committed no clinical data
        db.execute(update(t.ProcessingRun).where(t.ProcessingRun.status == "RUNNING")
                   .values(status="FAILED", error="Interrupted by a restart", finished_at=t.now()))
        db.execute(update(t.StageExecution).where(t.StageExecution.status == "RUNNING").values(status="FAILED"))
    yield


def allowed_origin(request: Request, public: bool) -> bool:
    origin = request.headers.get("origin")
    if not origin or LOCAL_ORIGIN.match(origin):
        return True
    hosts = {request.headers.get("host"), request.headers.get("x-forwarded-host")}
    return public and urlsplit(origin).netloc in hosts


def serve_frontend(app: FastAPI, root: Path) -> None:
    """Hosted demo only: one process serves the built frontend and the API."""
    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        if path == "api" or path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, 404)
        target = (root / path).resolve()
        if not (target.is_relative_to(root) and target.is_file()):
            target = root / "index.html"  # client-side routes such as /ask
        return FileResponse(target, headers={"Content-Security-Policy": CSP})


def create_app() -> FastAPI:
    # A public demo is opt-in. By default only this machine can talk to the API.
    public = os.environ.get("LIFEGRAPH_PUBLIC_DEMO") == "1"
    # Interactive docs pages load assets from a CDN, so only the raw OpenAPI schema is served.
    app = FastAPI(title="OVAHX LifeGraph", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url="/api/openapi.json")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["*"] if public else ["localhost", "127.0.0.1", "testserver"])

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if not allowed_origin(request, public):
            return JSONResponse({"detail": "Cross-origin requests are not allowed"}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(_, exc: RequestValidationError):
        # Never echo submitted values back.
        where = ", ".join(sorted({".".join(str(p) for p in e["loc"][1:]) or "body" for e in exc.errors()}))
        return JSONResponse({"detail": f"Invalid request: check {where}."}, 422)

    @app.exception_handler(Exception)
    async def crashed(_, exc: Exception):
        log.error("request failed: %s", type(exc).__name__)
        return JSONResponse({"detail": "Internal error. See the server log for the error type."}, 500)

    app.include_router(router)
    if static := os.environ.get("LIFEGRAPH_STATIC_DIR"):
        serve_frontend(app, Path(static).resolve())
    return app


app = create_app()
