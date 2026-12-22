"""Admin business and delivery settings endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import AdminRole, AdminUser, BusinessSettings, DeliverySettings
from app.schemas.admin import (
    BusinessSettingsResponse,
    BusinessSettingsUpdate,
    DeliverySettingsResponse,
    DeliverySettingsUpdate,
)

router = APIRouter(prefix="/admin/settings", tags=["admin-settings"])

READ_ROLES = require_roles(AdminRole.SUPER_ADMIN, AdminRole.ADMIN, AdminRole.MANAGER)
WRITE_ROLES = require_roles(AdminRole.SUPER_ADMIN, AdminRole.ADMIN)


@router.get("/business", response_model=BusinessSettingsResponse)
def get_business_settings(
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> BusinessSettingsResponse:
    settings = db.scalar(select(BusinessSettings).order_by(BusinessSettings.id.asc()).limit(1))
    if settings is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business settings not initialized.")
    return BusinessSettingsResponse.model_validate(settings)


@router.patch("/business", response_model=BusinessSettingsResponse)
def update_business_settings(
    payload: BusinessSettingsUpdate,
    _: AdminUser = Depends(WRITE_ROLES),
    db: Session = Depends(get_db),
) -> BusinessSettingsResponse:
    settings = db.scalar(select(BusinessSettings).order_by(BusinessSettings.id.asc()).limit(1))
    if settings is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business settings not initialized.")
    for key, val in payload.model_dump(exclude_unset=True).items():
        setattr(settings, key, val)
    db.commit()
    db.refresh(settings)
    return BusinessSettingsResponse.model_validate(settings)


@router.get("/delivery", response_model=DeliverySettingsResponse)
def get_delivery_settings_endpoint(
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> DeliverySettingsResponse:
    settings = db.scalar(select(DeliverySettings).order_by(DeliverySettings.id.asc()).limit(1))
    if settings is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Delivery settings not initialized.")
    return DeliverySettingsResponse.model_validate(settings)


@router.patch("/delivery", response_model=DeliverySettingsResponse)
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
