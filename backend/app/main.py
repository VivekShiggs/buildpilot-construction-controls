from __future__ import annotations

import logging
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import settings
from .database import engine, init_db
from .routers import (
    approvals,
    auth,
    budgets,
    dashboard,
    documents,
    finance,
    invitations,
    planning,
    procurement,
    projects,
    reports,
    site_reports,
    suppliers,
    tasks,
    team,
)

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("buildpilot")

app = FastAPI(
    title=settings.app_name,
    version="2.0.0",
    description="Construction project controls, finance and procurement platform.",
    docs_url="/api/docs" if settings.enable_api_docs else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if settings.enable_api_docs else None,
)


class HealthExemptTrustedHost(TrustedHostMiddleware):
    """TrustedHost that always allows the load-balancer health endpoint.

    ALB health checks connect straight to the task and send the task IP as the
    Host header, which would otherwise be rejected outside development.
    """

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path") == "/api/health":
            await self.app(scope, receive, send)
            return
        await super().__call__(scope, receive, send)


if settings.allowed_host_list and settings.allowed_host_list != ["*"]:
    app.add_middleware(HealthExemptTrustedHost, allowed_hosts=settings.allowed_host_list)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Company-Id"],
    expose_headers=["Content-Disposition"],
    max_age=600,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit():
        if int(content_length) > (settings.max_upload_mb + 2) * 1024 * 1024:
            return JSONResponse(status_code=413, content={"detail": "Request body is too large"})
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; "
        "object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
    )
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    elif request.url.path.startswith("/assets/"):
        # Static assets are unhashed, so always revalidate: browsers and
        # proxies keep the ETag but check for new releases on every page load.
        response.headers["Cache-Control"] = "no-cache"
    if settings.is_production_like:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.on_event("startup")
def on_startup() -> None:
    if settings.auto_create_tables:
        init_db()
        logger.info("Database tables ensured (development mode)")
    if settings.seed_demo_data:
        from .seed import seed_demo

        seed_demo(force=False)
    logger.info(
        "%s started env=%s storage=%s", settings.app_name, settings.app_env, settings.storage_backend
    )


@app.get("/api/health", tags=["system"])
def health():
    db_ok = True
    try:
        from sqlalchemy import text

        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:  # pragma: no cover - operational guard
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "app": settings.app_name,
        "environment": settings.app_env,
        "version": app.version,
        "database": "ok" if db_ok else "unavailable",
        "storage": settings.storage_backend,
    }


for api_router in (
    auth.router,
    invitations.router,
    team.router,
    projects.router,
    tasks.router,
    planning.router,
    budgets.router,
    finance.router,
    suppliers.router,
    procurement.router,
    approvals.router,
    site_reports.router,
    documents.router,
    dashboard.router,
    reports.router,
):
    app.include_router(api_router, prefix=settings.api_prefix)


# --------------------------------------------------------------------------- #
# Single-page frontend (no build step)
# --------------------------------------------------------------------------- #
FRONTEND = Path(settings.frontend_dir)
if (FRONTEND / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND / "assets"), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa(full_path: str):
    if full_path.startswith("api/"):
        return JSONResponse(status_code=404, content={"detail": "Not found"})
    candidate = (FRONTEND / full_path).resolve()
    if full_path and candidate.is_file() and FRONTEND.resolve() in candidate.parents:
        return FileResponse(candidate)
    index = FRONTEND / "index.html"
    if index.is_file():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return JSONResponse(
        status_code=503,
        content={"detail": "Frontend is not installed. See README.md for local setup."},
    )
