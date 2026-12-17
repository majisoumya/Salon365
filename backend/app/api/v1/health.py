"""Health and Readiness Endpoints with Database Ping Check."""

from datetime import datetime, timezone
from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.cache import get_cache_metrics, upstash_cache
from app.core.config import get_settings
from app.db.session import check_db_connection
from app.schemas.health import HealthResponse, ReadinessResponse

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Liveness probe",
    description="Returns 200 if the FastAPI application process is alive.",
)
async def liveness_check() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="ok",
        app=settings.APP_NAME,
        version="0.1.0",
        timestamp=datetime.now(timezone.utc),
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness probe",
    description="Returns 200 if dependencies (database, redis) are reachable.",
)
async def readiness_check() -> JSONResponse:
    settings = get_settings()

    db_healthy = await check_db_connection()
    checks = {
        "api": "ok",
        "database": "connected" if db_healthy else "unreachable",
        "redis": "upstash_rest" if upstash_cache.is_enabled() else "l1_memory_fallback",
    }

    # In dev/test without running DB service, we report status honestly
    is_ready = db_healthy or settings.APP_ENV in ["development", "test"]
    status_code = status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE

    return JSONResponse(
        status_code=status_code,
        content=ReadinessResponse(
            status="ready" if is_ready else "not_ready",
            checks=checks,
            timestamp=datetime.now(timezone.utc),
        ).model_dump(mode="json"),
    )


@router.get(
    "/health/cache",
    summary="Cache hit/miss metrics",
    description="Returns non-sensitive L1 + Upstash Redis cache hit/miss and error metrics.",
)
async def cache_health() -> dict:
    return get_cache_metrics()
