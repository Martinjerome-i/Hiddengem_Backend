"""Durable PostgreSQL backup queue, Cloudinary quota monitoring, and fallback service."""

from datetime import datetime, timedelta, timezone
import logging
import uuid

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    ImageBackupJob,
    Product,
    ProductImageAsset,
    StorageProviderStatus,
)
from app.services.storage import (
    StorageNotConfiguredError,
    get_cloudinary_client,
    get_github_lfs_client,
    get_storage_provider,
    normalize_image_to_webp,
)

logger = logging.getLogger(__name__)


def get_warning_level(usage_percent: float, is_healthy: bool) -> str:
    settings = get_settings()
    if not is_healthy or usage_percent >= 100.0:
        return "unhealthy"
    if usage_percent >= settings.CLOUDINARY_CUTOFF_PERCENT:
        return "cutoff_95"
    if usage_percent >= settings.CLOUDINARY_HIGH_WARN_PERCENT:
        return "high_85"
    if usage_percent >= settings.CLOUDINARY_WARN_PERCENT:
        return "warn_70"
    return "none"


def refresh_cloudinary_status(
    db: Session, *, force: bool = False
) -> tuple[StorageProviderStatus, str]:
    """Return cached or freshly fetched Cloudinary usage & health snapshot."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    row = db.scalar(
        select(StorageProviderStatus).where(StorageProviderStatus.provider == "cloudinary")
    )
    if row is None:
        row = StorageProviderStatus(provider="cloudinary", is_healthy=True)
        db.add(row)
        db.flush()

    cloud = get_cloudinary_client()
    cache_fresh = (
        not force
        and row.last_checked_at is not None
        and (now - row.last_checked_at).total_seconds() < settings.CLOUDINARY_USAGE_CACHE_SECONDS
        and not (row.last_error == "Cloudinary credentials not configured." and cloud.is_configured)
    )
    if cache_fresh:
        return row, get_warning_level(row.usage_percent, row.is_healthy)
    if not cloud.is_configured:
        row.is_healthy = False
        row.last_checked_at = now
        row.last_error = "Cloudinary credentials not configured."
        db.commit()
        db.refresh(row)
        return row, "unhealthy"

    try:
        snap = cloud.fetch_usage()
        row.usage_percent = snap.usage_percent
        row.storage_used_bytes = snap.storage_used_bytes
        row.bandwidth_used_bytes = snap.bandwidth_used_bytes
        row.transformations_count = snap.transformations_count
        row.credits_used = snap.credits_used
        row.credits_limit = snap.credits_limit
        row.is_healthy = snap.usage_percent < 100.0
        row.last_error = None
    except Exception as exc:
        logger.warning("Cloudinary usage check failed: %s", exc)
        row.is_healthy = False
        row.last_error = str(exc)

    row.last_checked_at = now
    db.commit()
    db.refresh(row)
    return row, get_warning_level(row.usage_percent, row.is_healthy)


def upload_product_image_dual(
    db: Session,
    *,
    filename: str,
    content_type: str,
    raw_bytes: bytes,
    product_id: int | None = None,
) -> ProductImageAsset:
    """Validate, convert to WebP, upload to Cloudinary + queue/execute GitHub LFS backup."""
    settings = get_settings()
    validator = get_storage_provider()
    validator.validate_upload_metadata(filename, content_type, len(raw_bytes))

    webp_bytes, checksum = normalize_image_to_webp(raw_bytes)
    image_uuid = str(uuid.uuid4())
    folder_segment = str(product_id) if product_id else "unassigned"
    asset_path = f"products/{folder_segment}/{image_uuid}.webp"

    cloud_status_row, warn_level = refresh_cloudinary_status(db)
    cloud = get_cloudinary_client()
    lfs = get_github_lfs_client()

    cloudinary_status = "SKIPPED"
    cloudinary_url: str | None = None
    cloudinary_public_id: str | None = None
    backup_status = "PENDING"
    github_backup_url: str | None = None
    last_backup_at: datetime | None = None
    backup_error: str | None = None

    if warn_level in ("cutoff_95", "unhealthy") or not cloud.is_configured:
        cloudinary_status = "QUOTA_EXCEEDED" if warn_level == "cutoff_95" else "FAILED"
    else:
        try:
            meta = cloud.upload_webp(webp_bytes, image_uuid)
            cloudinary_status = "ACTIVE"
            cloudinary_url = meta.url
            cloudinary_public_id = meta.public_id
        except Exception as exc:
            logger.warning("Cloudinary upload failed: %s", exc)
            cloudinary_status = "FAILED"
            cloud_status_row.is_healthy = False
            cloud_status_row.last_error = str(exc)

    if lfs.is_configured:
        try:
            github_backup_url = lfs.upload_and_commit_webp(webp_bytes, asset_path, checksum)
            backup_status = "BACKED_UP"
            last_backup_at = datetime.now(timezone.utc)
        except Exception as exc:
            logger.warning("Immediate GitHub LFS backup failed (will retry): %s", exc)
            backup_status = "PENDING"
            backup_error = str(exc)
    else:
        backup_status = "PENDING"
        backup_error = "GitHub Assets repository is not configured."

    if cloudinary_status == "ACTIVE":
        active_provider = "cloudinary"
    elif backup_status == "BACKED_UP" and github_backup_url:
        active_provider = "github_lfs"
    else:
        if not cloud.is_configured and not lfs.is_configured:
            raise StorageNotConfiguredError(
                "Neither Cloudinary nor GitHub Assets storage is configured."
            )
        raise RuntimeError("Both Cloudinary primary upload and GitHub LFS backup failed.")

    asset = ProductImageAsset(
        product_id=product_id,
        image_uuid=image_uuid,
        image_checksum=checksum,
        active_image_provider=active_provider,
        cloudinary_status=cloudinary_status,
        cloudinary_url=cloudinary_url,
        cloudinary_public_id=cloudinary_public_id,
        backup_status=backup_status,
        github_backup_url=github_backup_url,
        github_asset_path=asset_path,
        last_backup_at=last_backup_at,
        is_current=True,
    )
    db.add(asset)
    db.flush()

    job_status = "SUCCEEDED" if backup_status == "BACKED_UP" else "PENDING"
    job = ImageBackupJob(
        asset_id=asset.id,
        idempotency_key=f"backup:{asset.id}:{checksum}",
        status=job_status,
        attempts=1 if backup_status == "BACKED_UP" or backup_error else 0,
        max_attempts=settings.IMAGE_BACKUP_MAX_ATTEMPTS,
        next_retry_at=(
            datetime.now(timezone.utc) + timedelta(seconds=30)
            if job_status == "PENDING"
            else None
        ),
        last_error=backup_error,
    )
    db.add(job)
    db.commit()
    db.refresh(asset)
    return asset


def process_pending_backup_jobs(db: Session, *, limit: int = 10) -> int:
    """Process due PostgreSQL backup jobs with stale-lock recovery and exponential backoff."""
    lfs = get_github_lfs_client()
    if not lfs.is_configured:
        return 0

    now = datetime.now(timezone.utc)
    stale_cutoff = now - timedelta(minutes=5)

    jobs = db.scalars(
        select(ImageBackupJob)
        .where(
            (
                ImageBackupJob.status.in_(["PENDING", "FAILED"])
                & ((ImageBackupJob.next_retry_at.is_(None)) | (ImageBackupJob.next_retry_at <= now))
            )
            | ((ImageBackupJob.status == "PROCESSING") & (ImageBackupJob.locked_at <= stale_cutoff))
        )
        .order_by(ImageBackupJob.id.asc())
        .limit(limit)
    ).all()

    processed = 0
    for job in jobs:
        job.status = "PROCESSING"
        job.locked_at = now
        db.commit()

        asset = db.get(ProductImageAsset, job.asset_id)
        if asset is None:
            job.status = "DEAD_LETTER"
            job.last_error = "Associated asset record no longer exists."
            db.commit()
            continue

        if asset.backup_status == "BACKED_UP" and asset.github_backup_url:
            job.status = "SUCCEEDED"
            job.locked_at = None
            db.commit()
            processed += 1
            continue

        if not asset.cloudinary_url:
            job.status = "DEAD_LETTER"
            job.locked_at = None
            job.last_error = "No Cloudinary source URL available for backup retry."
            db.commit()
            continue

        try:
            with httpx.Client(timeout=20.0, follow_redirects=True) as client:
                resp = client.get(asset.cloudinary_url)
            if resp.status_code != 200:
                raise RuntimeError(f"Failed to download source image (HTTP {resp.status_code}).")
            webp_bytes, checksum = normalize_image_to_webp(resp.content)
            target_path = asset.github_asset_path or f"products/unassigned/{asset.image_uuid}.webp"
            backup_url = lfs.upload_and_commit_webp(webp_bytes, target_path, checksum)

            asset.backup_status = "BACKED_UP"
            asset.github_backup_url = backup_url
            asset.github_asset_path = target_path
            asset.last_backup_at = datetime.now(timezone.utc)

            job.status = "SUCCEEDED"
            job.locked_at = None
            job.last_error = None
            db.commit()
            processed += 1
        except Exception as exc:
            job.attempts += 1
            job.locked_at = None
            job.last_error = str(exc)
            if job.attempts >= job.max_attempts:
                job.status = "DEAD_LETTER"
                asset.backup_status = "FAILED"
            else:
                backoff_seconds = min(3600, 30 * (2 ** job.attempts))
                job.status = "FAILED"
                job.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=backoff_seconds)
            db.commit()

    return processed


def attach_asset_to_product(
    db: Session,
    *,
    product: Product,
    new_image_url: str | None,
    previous_image_url: str | None,
) -> None:
    """Link uploaded asset to product and safely mark replaced assets inactive if unreferenced."""
    if new_image_url:
        asset = db.scalar(
            select(ProductImageAsset).where(
                (ProductImageAsset.cloudinary_url == new_image_url)
                | (ProductImageAsset.github_backup_url == new_image_url)
            )
        )
        if asset is not None:
            asset.product_id = product.id
            asset.is_current = True

    if previous_image_url and previous_image_url != new_image_url:
        other_refs = db.scalar(
            select(func.count(Product.id)).where(
                Product.id != product.id,
                Product.image_url == previous_image_url,
            )
        )
        if not other_refs:
            old_assets = db.scalars(
                select(ProductImageAsset).where(
                    ProductImageAsset.product_id == product.id,
                    (ProductImageAsset.cloudinary_url == previous_image_url)
                    | (ProductImageAsset.github_backup_url == previous_image_url),
                )
            ).all()
            for old in old_assets:
                old.is_current = False
                # Only delete from Cloudinary if backup is verified or no longer needed
                if old.cloudinary_public_id and old.backup_status == "BACKED_UP":
                    try:
                        get_cloudinary_client().delete_asset(old.cloudinary_public_id)
                    except Exception as exc:
                        logger.warning("Old Cloudinary asset cleanup skipped: %s", exc)
    db.commit()


def get_effective_image_url(asset: ProductImageAsset, cloudinary_healthy: bool) -> str | None:
    """Return active delivery URL with automatic fallback to verified Git backup proxy."""
    if cloudinary_healthy and asset.cloudinary_status == "ACTIVE" and asset.cloudinary_url:
        return asset.cloudinary_url
    if asset.backup_status == "BACKED_UP":
        if get_settings().ASSETS_PUBLIC_BASE_URL and asset.github_backup_url:
            return asset.github_backup_url
        return f"/api/v1/assets/products/{asset.image_uuid}.webp"
    return asset.cloudinary_url or asset.github_backup_url


def get_backup_queue_counts(db: Session) -> dict[str, int]:
    rows = db.execute(
        select(ImageBackupJob.status, func.count(ImageBackupJob.id)).group_by(ImageBackupJob.status)
    ).all()
    counts = {"pending": 0, "processing": 0, "succeeded": 0, "failed": 0, "dead_letter": 0}
    for st, cnt in rows:
        key = str(st).lower()
        if key in counts:
            counts[key] = int(cnt)
    return counts
