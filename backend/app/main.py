from __future__ import annotations

import logging
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import update
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.routes import router
from app.database import session_scope
from app.models import tables as t
from app.services import reset

log = logging.getLogger("lifegraph")
LOCAL_ORIGIN = re.compile(r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$")


@asynccontextmanager
async def lifespan(_: FastAPI):
    reset.initialise()
    with session_scope() as db:  # a run cut off by a restart committed no clinical data
        db.execute(update(t.ProcessingRun).where(t.ProcessingRun.status == "RUNNING")
                   .values(status="FAILED", error="Interrupted by a restart", finished_at=t.now()))
        db.execute(update(t.StageExecution).where(t.StageExecution.status == "RUNNING").values(status="FAILED"))
    yield


def create_app() -> FastAPI:
    # Interactive docs pages load assets from a CDN, so only the raw OpenAPI schema is served.
    app = FastAPI(title="OVAHX LifeGraph", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url="/api/openapi.json")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin and not LOCAL_ORIGIN.match(origin):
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
    return app


app = create_app()
