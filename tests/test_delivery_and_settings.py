"""Tests for Haversine delivery distance, 3 KM boundary, settings updates, and image storage."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.cli import seed_database
from app.services.delivery import check_delivery_eligibility, haversine_distance_km
from app.services.storage import get_storage_provider


def test_haversine_distance_and_coordinate_validation() -> None:
    assert haversine_distance_km(10.6589, 77.0082, 10.6589, 77.0082) == Decimal("0.00")

    with pytest.raises(ValueError, match="Latitude"):
        haversine_distance_km(95.0, 77.0, 10.0, 77.0)

    with pytest.raises(ValueError, match="Longitude"):
        haversine_distance_km(10.0, 190.0, 10.0, 77.0)


def test_3km_delivery_eligibility_boundary_and_admin_update(
    client: TestClient,
    db_session: Session,
    admin_headers: dict[str, str],
) -> None:
    seed_database(db_session)

    # ~2.78 km north of shop (10.6589 + 0.025 deg lat) -> eligible under 3.00 km
    inside = check_delivery_eligibility(db_session, Decimal("10.6839"), Decimal("77.0082"))
    assert inside.eligible is True
    assert inside.distance_km <= Decimal("3.00")

    # ~3.34 km north of shop (10.6589 + 0.030 deg lat) -> NOT eligible under 3.00 km
    outside = check_delivery_eligibility(db_session, Decimal("10.6889"), Decimal("77.0082"))
    assert outside.eligible is False
    assert outside.distance_km > Decimal("3.00")

    # Admin updates delivery radius to 5.00 km -> same 3.34 km point becomes eligible
    patch_resp = client.patch(
        "/api/v1/admin/settings/delivery",
        headers=admin_headers,
        json={"max_delivery_radius_km": "5.00", "delivery_fee": "25.00"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["max_delivery_radius_km"] == "5.00"

    updated_check = check_delivery_eligibility(db_session, Decimal("10.6889"), Decimal("77.0082"))
    assert updated_check.eligible is True
    assert updated_check.delivery_fee == Decimal("25.00")


def test_business_settings_update(
    client: TestClient,
    db_session: Session,
    admin_headers: dict[str, str],
) -> None:
    seed_database(db_session)
    resp = client.patch(
        "/api/v1/admin/settings/business",
        headers=admin_headers,
        json={"opening_time": "10:30", "closing_time": "22:30"},
    )
    assert resp.status_code == 200
    assert resp.json()["opening_time"] == "10:30"
    assert resp.json()["timezone"] == "Asia/Kolkata"


def test_image_storage_provider_validation() -> None:
    storage = get_storage_provider()
    assert storage.validate_url("/wp-content/themes/emg-topas/assets/img/menu/menu-snacks.png").startswith("/")
    storage.validate_upload_metadata("fries.webp", "image/webp", 1024)

    with pytest.raises(ValueError):
        storage.validate_upload_metadata("malware.exe", "application/octet-stream", 1024)

    with pytest.raises(ValueError):
        storage.validate_upload_metadata("huge.png", "image/png", 10 * 1024 * 1024)
