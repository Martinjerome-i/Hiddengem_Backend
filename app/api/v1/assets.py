"""Public read-through fallback proxy for private GitHub LFS product image backups."""

from collections import OrderedDict
import threading
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import ProductImageAsset
from app.services.storage import StorageNotConfiguredError, get_github_lfs_client

router = APIRouter(prefix="/assets", tags=["public-assets"])

_CACHE_MAX_ITEMS = 64
_CACHE_TTL_SECONDS = 3600
_cache_lock = threading.Lock()
_image_cache: OrderedDict[tuple[str, str], tuple[float, bytes]] = OrderedDict()


def clear_asset_proxy_cache() -> None:
    """Clear in-memory fallback image cache (used in tests)."""
    with _cache_lock:
        _image_cache.clear()


def _get_cached(key: tuple[str, str]) -> bytes | None:
    now = time.monotonic()
    with _cache_lock:
        entry = _image_cache.get(key)
        if entry is None:
            return None
        expires_at, data = entry
        if now >= expires_at:
            _image_cache.pop(key, None)
            return None
        _image_cache.move_to_end(key)
        return data


def _set_cached(key: tuple[str, str], data: bytes) -> None:
    expires_at = time.monotonic() + _CACHE_TTL_SECONDS
    with _cache_lock:
        _image_cache[key] = (expires_at, data)
        _image_cache.move_to_end(key)
        while len(_image_cache) > _CACHE_MAX_ITEMS:
            _image_cache.popitem(last=False)


@router.get("/products/{image_uuid}.webp", summary="Public Fallback Product Image Proxy")
def get_fallback_product_image(
    image_uuid: str,
    db: Session = Depends(get_db),
) -> Response:
    """Serve verified WebP binary from private GitHub LFS with server-side caching."""
    try:
        parsed_uuid = str(uuid.UUID(image_uuid))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found.") from exc

    asset = db.scalar(
        select(ProductImageAsset).where(
            ProductImageAsset.image_uuid == parsed_uuid,
            ProductImageAsset.is_current.is_(True),
            ProductImageAsset.backup_status == "BACKED_UP",
        )
    )
    if asset is None or not asset.github_asset_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found.")

    cache_key = (asset.image_uuid, asset.image_checksum)
    headers = {
        "Cache-Control": "public, max-age=3600, stale-while-revalidate=86400",
        "ETag": f'"{asset.image_checksum}"',
        "X-Content-Type-Options": "nosniff",
    }

    cached = _get_cached(cache_key)
    if cached is not None:
        return Response(
            content=cached,
            media_type="image/webp",
            headers={**headers, "X-Image-Cache": "HIT"},
        )

    lfs = get_github_lfs_client()
    try:
        webp_bytes = lfs.download_and_verify_webp(asset.github_asset_path, asset.image_checksum)
    except StorageNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Backup image storage is not configured.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to retrieve verified backup image.",
        ) from exc

    _set_cached(cache_key, webp_bytes)
    return Response(
        content=webp_bytes,
        media_type="image/webp",
        headers={**headers, "X-Image-Cache": "MISS"},
    )
