"""Health and Readiness Check Schemas."""

from datetime import datetime
from typing import Dict
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = Field(default="ok", json_schema_extra={"example": "ok"})
    app: str = Field(..., json_schema_extra={"example": "Salon360 Platform"})
    version: str = Field(default="0.1.0", json_schema_extra={"example": "0.1.0"})
    timestamp: datetime = Field(..., description="Current server UTC timestamp")


class ReadinessResponse(BaseModel):
    status: str = Field(..., json_schema_extra={"example": "ready"})
    checks: Dict[str, str] = Field(..., description="Status of individual dependent services")
    timestamp: datetime = Field(..., description="Current server UTC timestamp")
