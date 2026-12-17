"""FastAPI Application Factory for Salon360."""

import logging
import os
import socket
import sys
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

# Ensure `backend/` is on sys.path when Vercel imports `app/main.py` directly.
_BACKEND_DIR = str(Path(__file__).resolve().parent.parent)
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)

from app.api.v1.health import router as root_health_router
from app.api.v1.router import api_v1_router
from app.mcp.server import mcp_router
from app.core.cache import get_request_cache_status, reset_request_cache_status
from app.core.config import get_settings
from app.core.errors import AppException, app_exception_handler, generic_exception_handler
from app.core.logging import setup_logging
from app.db.session import check_db_connection


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Assigns and echoes a correlation ID (UUID) for each request."""

    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        header_name = settings.REQUEST_ID_HEADER
        request_id = request.headers.get(header_name, str(uuid.uuid4()))
        request.state.request_id = request_id
        reset_request_cache_status()

        start_time = time.time()
        try:
            response = await call_next(request)
        except (socket.gaierror, OperationalError, OSError) as exc:
            logger.error("Database/network connectivity error on %s: %s", request.url.path, exc)
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "error": {
                        "code": "DATABASE_UNAVAILABLE",
                        "message": "Unable to reach the database server. Please check internet/DNS connectivity and retry.",
                        "request_id": request_id,
                    }
                },
                headers={header_name: request_id},
            )
        process_time = time.time() - start_time

        response.headers[header_name] = request_id
        response.headers["X-Response-Time"] = f"{process_time:.4f}s"
        response.headers["X-Cache"] = get_request_cache_status()
        if process_time > 1.5:
            logger.warning(
                "Slow request %s %s took %.3fs (cache=%s, request_id=%s)",
                request.method,
                request.url.path,
                process_time,
                get_request_cache_status(),
                request_id,
            )
        perm_ver = getattr(request.state, "permission_version", None)
        if perm_ver:
            response.headers["X-Permission-Version"] = str(perm_ver)
        return response


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    setup_logging(log_level=settings.LOG_LEVEL, log_format=settings.LOG_FORMAT)
    if "PYTEST_CURRENT_TEST" not in os.environ:
        settings.validate_production_security()
        # Pre-warm PostgreSQL connection pool for persistent servers (skip on Vercel NullPool cold starts)
        if not os.getenv("VERCEL"):
            await check_db_connection()
    yield


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        description="Production API for Salon360 AI-Powered Salon Management System",
        docs_url="/docs" if settings.APP_ENV != "production" else None,
        redoc_url="/redoc" if settings.APP_ENV != "production" else None,
        openapi_url="/api/v1/openapi.json" if settings.APP_ENV != "production" else None,
        lifespan=lifespan,
    )

    # Middleware
    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Exception Handlers
    app.add_exception_handler(AppException, app_exception_handler)
    app.add_exception_handler(Exception, generic_exception_handler)

    # Mount Root Health Endpoints (for Kubernetes / load balancers)
    app.include_router(root_health_router)

    @app.get("/", include_in_schema=False)
    async def root_status():
        return {"service": settings.APP_NAME, "status": "ok", "health": "/health"}

    # Mount API v1
    app.include_router(api_v1_router, prefix="/api")

    # Mount Embedded Stateless Streamable HTTP MCP Server (/mcp and /mcp/)
    app.include_router(mcp_router)

    return app


app = create_app()
