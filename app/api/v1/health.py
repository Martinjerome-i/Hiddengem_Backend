"""API v1 root, liveness, and readiness endpoints."""

from fastapi import APIRouter, Request, Response, status

from app.core.config import Settings
from app.db.session import check_db_connection
from app.schemas.health import ApiRootResponse, HealthResponse, ReadinessResponse

router = APIRouter()


@router.get("/", response_model=ApiRootResponse, summary="API v1 Root")
def api_root(request: Request) -> ApiRootResponse:
    """Return basic application information and API version."""
    settings: Settings = request.app.state.settings
    return ApiRootResponse(
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        api_prefix=settings.API_V1_PREFIX,
    )


@router.get("/health", response_model=HealthResponse, summary="Liveness Probe")
def health_check(request: Request) -> HealthResponse:
    """Return application liveness status without exposing internal config."""
    settings: Settings = request.app.state.settings
    return HealthResponse(
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
    )


@router.get("/health/ready", response_model=ReadinessResponse, summary="Readiness Probe")
def readiness_check(response: Response) -> ReadinessResponse:
    """Verify PostgreSQL connectivity and return 503 if unavailable."""
    if check_db_connection():
        return ReadinessResponse(status="ready", database="connected")

    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(status="not_ready", database="unavailable")
