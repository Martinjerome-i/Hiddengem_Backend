"""Top-level API router."""

from fastapi import APIRouter

from app.api.v1.router import v1_router
from app.core.config import Settings


def build_api_router(settings: Settings) -> APIRouter:
    """Create the root API router with versioned prefixes."""
    api_router = APIRouter()
    api_router.include_router(v1_router, prefix=settings.API_V1_PREFIX)
    return api_router
