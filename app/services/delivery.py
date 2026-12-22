"""Haversine straight-line delivery distance and radius eligibility service."""

import math
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.settings import DeliverySettings

EARTH_RADIUS_KM = 6371.0


@dataclass(frozen=True)
class DeliveryEligibilityResult:
    """Result of evaluating customer coordinates against DB delivery settings."""

    eligible: bool
    distance_km: Decimal
    max_delivery_radius_km: Decimal
    delivery_fee: Decimal
    is_delivery_enabled: bool
    distance_calculation_method: str
    currency: str


def validate_coordinates(latitude: float | Decimal, longitude: float | Decimal) -> tuple[float, float]:
    """Validate geographic latitude [-90, 90] and longitude [-180, 180]."""
    lat = float(latitude)
    lon = float(longitude)
    if not (-90.0 <= lat <= 90.0):
        raise ValueError("Latitude must be between -90 and 90 degrees.")
    if not (-180.0 <= lon <= 180.0):
        raise ValueError("Longitude must be between -180 and 180 degrees.")
    return lat, lon


def haversine_distance_km(
    shop_lat: float | Decimal,
    shop_lon: float | Decimal,
    customer_lat: float | Decimal,
    customer_lon: float | Decimal,
) -> Decimal:
    """Compute straight-line distance in kilometres using the Haversine formula."""
    lat1, lon1 = validate_coordinates(shop_lat, shop_lon)
    lat2, lon2 = validate_coordinates(customer_lat, customer_lon)

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    distance = Decimal(str(EARTH_RADIUS_KM * c)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return distance


def get_delivery_settings(db: Session) -> DeliverySettings:
    """Fetch the active DeliverySettings record from PostgreSQL."""
    settings = db.scalar(select(DeliverySettings).order_by(DeliverySettings.id.asc()).limit(1))
    if settings is None:
        raise ValueError("Delivery settings have not been initialized in the database.")
    return settings


def check_delivery_eligibility(
    db: Session,
    customer_lat: float | Decimal,
    customer_lon: float | Decimal,
) -> DeliveryEligibilityResult:
    """Evaluate delivery eligibility using DB-configured coordinates and radius."""
    settings = get_delivery_settings(db)
    distance_km = haversine_distance_km(
        settings.shop_latitude,
        settings.shop_longitude,
        customer_lat,
        customer_lon,
    )
    eligible = bool(settings.is_delivery_enabled and distance_km <= settings.max_delivery_radius_km)
    return DeliveryEligibilityResult(
        eligible=eligible,
        distance_km=distance_km,
        max_delivery_radius_km=settings.max_delivery_radius_km,
        delivery_fee=settings.delivery_fee,
        is_delivery_enabled=settings.is_delivery_enabled,
        distance_calculation_method=settings.distance_calculation_method,
        currency=settings.currency,
    )
