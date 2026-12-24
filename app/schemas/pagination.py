"""Shared server-side pagination schemas and helpers."""

import math
from typing import Generic, TypeVar

from fastapi import HTTPException, status
from pydantic import BaseModel

ALLOWED_PAGE_SIZES = (10, 20, 50, 100)
DEFAULT_PAGE_SIZE = 20

T = TypeVar("T")


def validate_page_size(page_size: int) -> int:
    """Validate that page_size is one of the allowed values (10, 20, 50, 100)."""
    if page_size not in ALLOWED_PAGE_SIZES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="page_size must be one of: 10, 20, 50, 100.",
        )
    return page_size


def compute_total_pages(total: int, page_size: int) -> int:
    """Compute total_pages deterministically (0 when total == 0)."""
    if total <= 0:
        return 0
    return math.ceil(total / page_size)


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated response envelope."""

    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int
