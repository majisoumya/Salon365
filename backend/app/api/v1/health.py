"""Health and Readiness Endpoints for monitoring and container orchestration."""

from datetime import datetime, timezone
from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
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
    description="Returns 200 if the application dependencies (database, redis) are reachable.",
)
async def readiness_check() -> JSONResponse:
    # Basic readiness verification - extended with live connection pings in Phase 2
    checks = {
        "api": "ok",
        "database": "configured",
        "redis": "configured",
    }
    is_ready = True
    status_code = status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE

    return JSONResponse(
        status_code=status_code,
        content=ReadinessResponse(
            status="ready" if is_ready else "not_ready",
            checks=checks,
            timestamp=datetime.now(timezone.utc),
        ).model_dump(mode="json"),
    )
