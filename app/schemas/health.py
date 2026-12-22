"""Pydantic v2 response schemas for API root and health checks."""

from typing import Literal

from pydantic import BaseModel


class ApiRootResponse(BaseModel):
    """Root API metadata response."""

    service: str
    version: str
    api_prefix: str
    status: Literal["ok"] = "ok"


class HealthResponse(BaseModel):
    """Liveness health check response."""

    status: Literal["healthy"] = "healthy"
    service: str
    version: str


class ReadinessResponse(BaseModel):
    """Readiness check response including database state."""

    status: Literal["ready", "not_ready"]
    database: Literal["connected", "unavailable"]
