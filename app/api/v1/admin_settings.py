"""Admin business, delivery, and Super Admin (/dnone) feature settings endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import AdminRole, AdminUser, BusinessSettings, DeliverySettings
from app.schemas.admin import (
    BackupQueueSummary,
    BusinessSettingsResponse,
    BusinessSettingsUpdate,
    CloudinaryStatusSummary,
    DnoneSettingsResponse,
    DnoneSettingsUpdate,
    DeliverySettingsResponse,
    DeliverySettingsUpdate,
)
from app.services.image_backup import (
    get_backup_queue_counts,
    process_pending_backup_jobs,
    refresh_cloudinary_status,
)

router = APIRouter(prefix="/admin", tags=["admin-settings"])

READ_ROLES = require_roles(AdminRole.SUPER_ADMIN, AdminRole.ADMIN, AdminRole.MANAGER)
WRITE_ROLES = require_roles(AdminRole.SUPER_ADMIN, AdminRole.ADMIN)
SUPER_ADMIN_ONLY = require_roles(AdminRole.SUPER_ADMIN)


def _get_or_404_business(db: Session) -> BusinessSettings:
    settings = db.scalar(select(BusinessSettings).order_by(BusinessSettings.id.asc()).limit(1))
    if settings is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business settings not initialized.")
    return settings


def _build_dnone_response(db: Session, *, force_refresh: bool = False) -> DnoneSettingsResponse:
    biz = db.scalar(select(BusinessSettings).order_by(BusinessSettings.id.asc()).limit(1))
    upload_enabled = bool(biz.product_image_upload_enabled) if biz is not None else True
    cloud_row, warn_level = refresh_cloudinary_status(db, force=force_refresh)
    queue_counts = get_backup_queue_counts(db)
    return DnoneSettingsResponse(
        product_image_upload_enabled=upload_enabled,
        cloudinary=CloudinaryStatusSummary(
            usage_percent=cloud_row.usage_percent,
            warning_level=warn_level,
            storage_used_bytes=cloud_row.storage_used_bytes,
            bandwidth_used_bytes=cloud_row.bandwidth_used_bytes,
            transformations_count=cloud_row.transformations_count,
            credits_used=cloud_row.credits_used,
            credits_limit=cloud_row.credits_limit,
            is_healthy=cloud_row.is_healthy,
            last_checked_at=cloud_row.last_checked_at,
            last_error=cloud_row.last_error,
        ),
        backup_queue=BackupQueueSummary(**queue_counts),
    )


@router.get("/settings/business", response_model=BusinessSettingsResponse)
def get_business_settings(
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> BusinessSettingsResponse:
    return BusinessSettingsResponse.model_validate(_get_or_404_business(db))


@router.patch("/settings/business", response_model=BusinessSettingsResponse)
def update_business_settings(
    payload: BusinessSettingsUpdate,
    _: AdminUser = Depends(WRITE_ROLES),
    db: Session = Depends(get_db),
) -> BusinessSettingsResponse:
    settings = _get_or_404_business(db)
    for key, val in payload.model_dump(exclude_unset=True).items():
        setattr(settings, key, val)
    db.commit()
    db.refresh(settings)
    return BusinessSettingsResponse.model_validate(settings)


@router.get("/settings/delivery", response_model=DeliverySettingsResponse)
def get_delivery_settings_endpoint(
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> DeliverySettingsResponse:
    settings = db.scalar(select(DeliverySettings).order_by(DeliverySettings.id.asc()).limit(1))
    if settings is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Delivery settings not initialized.")
    return DeliverySettingsResponse.model_validate(settings)


@router.patch("/settings/delivery", response_model=DeliverySettingsResponse)
def update_delivery_settings_endpoint(
    payload: DeliverySettingsUpdate,
    _: AdminUser = Depends(WRITE_ROLES),
    db: Session = Depends(get_db),
) -> DeliverySettingsResponse:
    settings = db.scalar(select(DeliverySettings).order_by(DeliverySettings.id.asc()).limit(1))
    if settings is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Delivery settings not initialized.")
    for key, val in payload.model_dump(exclude_unset=True).items():
        setattr(settings, key, val)
    db.commit()
    db.refresh(settings)
    return DeliverySettingsResponse.model_validate(settings)


# --- Super Admin Only (/dnone) Feature Controls & Storage Diagnostics ---

@router.get("/dnone/settings", response_model=DnoneSettingsResponse)
def get_dnone_settings(
    _: AdminUser = Depends(SUPER_ADMIN_ONLY),
    db: Session = Depends(get_db),
) -> DnoneSettingsResponse:
    return _build_dnone_response(db, force_refresh=False)


@router.patch("/dnone/settings", response_model=DnoneSettingsResponse)
def update_dnone_settings(
    payload: DnoneSettingsUpdate,
    _: AdminUser = Depends(SUPER_ADMIN_ONLY),
    db: Session = Depends(get_db),
) -> DnoneSettingsResponse:
    biz = db.scalar(select(BusinessSettings).order_by(BusinessSettings.id.asc()).limit(1))
    if biz is None:
        biz = BusinessSettings(product_image_upload_enabled=payload.product_image_upload_enabled)
        db.add(biz)
    else:
        biz.product_image_upload_enabled = payload.product_image_upload_enabled
    db.commit()
    return _build_dnone_response(db, force_refresh=False)


@router.post("/dnone/storage/refresh", response_model=DnoneSettingsResponse)
def refresh_dnone_storage_status(
    _: AdminUser = Depends(SUPER_ADMIN_ONLY),
    db: Session = Depends(get_db),
) -> DnoneSettingsResponse:
    return _build_dnone_response(db, force_refresh=True)


@router.post("/dnone/backup/process", response_model=DnoneSettingsResponse)
def run_dnone_backup_queue(
    _: AdminUser = Depends(SUPER_ADMIN_ONLY),
    db: Session = Depends(get_db),
) -> DnoneSettingsResponse:
    process_pending_backup_jobs(db, limit=25)
    return _build_dnone_response(db, force_refresh=False)
