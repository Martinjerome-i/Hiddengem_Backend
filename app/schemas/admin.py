"""Pydantic v2 schemas for admin authentication, catalog CRUD, and settings."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AdminLoginRequest(BaseModel):
    """Admin login credentials."""

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)


class AdminUserResponse(BaseModel):
    """Public-safe admin profile (never exposes password_hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    role: str
    is_active: bool
    last_login_at: datetime | None = None
    created_at: datetime


class AdminTokenResponse(BaseModel):
    """Signed JWT login response."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: AdminUserResponse


class SuperAdminSetupRequest(BaseModel):
    """One-time protected Super Admin bootstrap/reset payload."""

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(default="Owner", min_length=2, max_length=120)
    setup_secret: str = Field(min_length=1, max_length=256)


class SuperAdminSetupStatusResponse(BaseModel):
    """Non-sensitive availability status for one-time Super Admin setup."""

    enabled: bool
    completed: bool


class SuperAdminSetupResponse(BaseModel):
    """Result of one-time Super Admin setup."""

    status: Literal["completed"] = "completed"
    user: AdminUserResponse


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=1, max_length=140, pattern=r"^[a-z0-9-]+$")
    description: str | None = None
    image_url: str | None = Field(default=None, max_length=500)
    display_order: int = Field(default=0, ge=0)
    is_active: bool = True


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    slug: str | None = Field(default=None, min_length=1, max_length=140, pattern=r"^[a-z0-9-]+$")
    description: str | None = None
    image_url: str | None = Field(default=None, max_length=500)
    display_order: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class CategoryAdminResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    description: str | None
    image_url: str | None
    display_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class SubcategoryCreate(BaseModel):
    category_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=1, max_length=140, pattern=r"^[a-z0-9-]+$")
    description: str | None = None
    image_url: str | None = Field(default=None, max_length=500)
    display_order: int = Field(default=0, ge=0)
    is_active: bool = True


class SubcategoryUpdate(BaseModel):
    category_id: int | None = Field(default=None, gt=0)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    slug: str | None = Field(default=None, min_length=1, max_length=140, pattern=r"^[a-z0-9-]+$")
    description: str | None = None
    image_url: str | None = Field(default=None, max_length=500)
    display_order: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class SubcategoryAdminResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int
    name: str
    slug: str
    description: str | None
    image_url: str | None
    display_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ProductCreate(BaseModel):
    category_id: int = Field(gt=0)
    subcategory_id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=160)
    slug: str = Field(min_length=1, max_length=180, pattern=r"^[a-z0-9-]+$")
    description: str | None = None
    price: Decimal = Field(ge=Decimal("0.00"), max_digits=10, decimal_places=2)
    image_url: str | None = Field(default=None, max_length=500)
    is_available: bool = True
    is_active: bool = True
    display_order: int = Field(default=0, ge=0)


class ProductUpdate(BaseModel):
    category_id: int | None = Field(default=None, gt=0)
    subcategory_id: int | None = Field(default=None, gt=0)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    slug: str | None = Field(default=None, min_length=1, max_length=180, pattern=r"^[a-z0-9-]+$")
    description: str | None = None
    price: Decimal | None = Field(default=None, ge=Decimal("0.00"), max_digits=10, decimal_places=2)
    image_url: str | None = Field(default=None, max_length=500)
    is_available: bool | None = None
    is_active: bool | None = None
    display_order: int | None = Field(default=None, ge=0)


class ProductAdminResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int
    subcategory_id: int | None
    name: str
    slug: str
    description: str | None
    price: Decimal
    image_url: str | None
    is_available: bool
    is_active: bool
    display_order: int
    created_at: datetime
    updated_at: datetime


class BusinessSettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    shop_name: str
    contact_number: str | None
    whatsapp_number: str | None
    opening_time: str
    closing_time: str
    timezone: str
    shop_latitude: Decimal
    shop_longitude: Decimal
    currency: str
    is_active: bool
    updated_at: datetime


class BusinessSettingsUpdate(BaseModel):
    shop_name: str | None = Field(default=None, min_length=1, max_length=160)
    contact_number: str | None = Field(default=None, max_length=32)
    whatsapp_number: str | None = Field(default=None, max_length=32)
    opening_time: str | None = Field(default=None, max_length=16)
    closing_time: str | None = Field(default=None, max_length=16)
    timezone: str | None = Field(default=None, max_length=64)
    shop_latitude: Decimal | None = Field(default=None, ge=Decimal("-90"), le=Decimal("90"))
    shop_longitude: Decimal | None = Field(default=None, ge=Decimal("-180"), le=Decimal("180"))
    currency: str | None = Field(default=None, min_length=3, max_length=8)
    is_active: bool | None = None


class DeliverySettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    shop_latitude: Decimal
    shop_longitude: Decimal
    max_delivery_radius_km: Decimal
    delivery_fee: Decimal
    is_delivery_enabled: bool
    distance_calculation_method: str
    currency: str
    updated_at: datetime


class DeliverySettingsUpdate(BaseModel):
    shop_latitude: Decimal | None = Field(default=None, ge=Decimal("-90"), le=Decimal("90"))
    shop_longitude: Decimal | None = Field(default=None, ge=Decimal("-180"), le=Decimal("180"))
    max_delivery_radius_km: Decimal | None = Field(default=None, gt=Decimal("0"))
    delivery_fee: Decimal | None = Field(default=None, ge=Decimal("0"))
    is_delivery_enabled: bool | None = None
    distance_calculation_method: Literal["straight_line"] | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=8)

    @field_validator("max_delivery_radius_km")
    @classmethod
    def check_positive_radius(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and value <= 0:
            raise ValueError("max_delivery_radius_km must be greater than 0.")
        return value
