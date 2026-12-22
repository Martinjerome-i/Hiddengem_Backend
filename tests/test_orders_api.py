"""Comprehensive Phase 4A tests for customer COD ordering and secure lookup."""

from decimal import Decimal
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.cli import seed_database
from app.models import (
    BusinessSettings,
    Customer,
    DeliverySettings,
    Order,
    OrderItem,
    Product,
)
from app.services.delivery import haversine_distance_km


def _valid_order_payload(product_id: int, **overrides) -> dict:
    payload = {
        "customer_name": "Arun Kumar",
        "customer_phone": "+919876543210",
        "delivery_address": "12 Market Road, Pollachi",
        "latitude": "10.670000",
        "longitude": "77.008200",
        "items": [{"product_id": product_id, "quantity": 2}],
        "customer_notes": "Less spicy please",
    }
    payload.update(overrides)
    return payload


def test_successful_cod_order_and_totals(client: TestClient, db_session: Session) -> None:
    seed_database(db_session)
    ds = db_session.scalar(select(DeliverySettings).limit(1))
    assert ds is not None
    ds.delivery_fee = Decimal("20.00")
    db_session.commit()

    fries = db_session.scalar(select(Product).where(Product.slug == "snacks-french-fries"))
    assert fries is not None  # ₹60.00

    resp = client.post("/api/v1/orders", json=_valid_order_payload(fries.id))
    assert resp.status_code == 201
    data = resp.json()
    assert data["order_number"].startswith("HGC-")
    assert data["source"] == "website"
    assert data["status"] == "pending"
    assert data["payment_method"] == "cod"
    assert data["payment_status"] == "pending"
    assert data["subtotal"] == "120.00"
    assert data["delivery_fee"] == "20.00"
    assert data["total_amount"] == "140.00"
    assert data["lookup_token"] is not None
    assert data["idempotent_replay"] is False
    assert len(data["items"]) == 1
    assert data["items"][0]["product_name_snapshot"] == "French Fries"
    assert data["items"][0]["unit_price_snapshot"] == "60.00"
    assert data["items"][0]["line_total"] == "120.00"


def test_invalid_unavailable_and_inactive_products_rejected(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_database(db_session)
    fries = db_session.scalar(select(Product).where(Product.slug == "snacks-french-fries"))
    nuggets = db_session.scalar(select(Product).where(Product.slug == "snacks-veg-nuggets"))
    assert fries is not None and nuggets is not None

    fries.is_available = False
    nuggets.is_active = False
    db_session.commit()

    # Non-existent product
    r1 = client.post("/api/v1/orders", json=_valid_order_payload(999999))
    assert r1.status_code == 422

    # Unavailable product
    r2 = client.post("/api/v1/orders", json=_valid_order_payload(fries.id))
    assert r2.status_code == 422

    # Inactive product
    r3 = client.post("/api/v1/orders", json=_valid_order_payload(nuggets.id))
    assert r3.status_code == 422


def test_invalid_quantities_and_price_tampering_rejected(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_database(db_session)
    fries = db_session.scalar(select(Product).where(Product.slug == "snacks-french-fries"))
    assert fries is not None

    for bad_qty in (0, -2, 51):
        r = client.post(
            "/api/v1/orders",
            json=_valid_order_payload(fries.id, items=[{"product_id": fries.id, "quantity": bad_qty}]),
        )
        assert r.status_code == 422

    # Tampering attempt: supplying price on item or subtotal on order
    tamper_item = client.post(
        "/api/v1/orders",
        json=_valid_order_payload(
            fries.id,
            items=[{"product_id": fries.id, "quantity": 1, "price": "1.00"}],
        ),
    )
    assert tamper_item.status_code == 422

    tamper_order = client.post(
        "/api/v1/orders",
        json=_valid_order_payload(fries.id, subtotal="1.00"),
    )
    assert tamper_order.status_code == 422


def test_delivery_radius_inside_outside_and_exact_3km_boundary(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_database(db_session)
    fries = db_session.scalar(select(Product).where(Product.slug == "snacks-french-fries"))
    ds = db_session.scalar(select(DeliverySettings).limit(1))
    assert fries is not None and ds is not None

    # Outside 3.00 km (~3.34 km north)
    outside = client.post(
        "/api/v1/orders",
        json=_valid_order_payload(fries.id, latitude="10.688900", longitude="77.008200"),
    )
    assert outside.status_code == 422

    # Exact boundary: set max_delivery_radius_km to the exact computed distance of a ~3.00 km point
    boundary_lat = Decimal("10.685880")
    boundary_lon = Decimal("77.008200")
    exact_dist = haversine_distance_km(ds.shop_latitude, ds.shop_longitude, boundary_lat, boundary_lon)
    assert exact_dist == Decimal("3.00")

    exact_resp = client.post(
        "/api/v1/orders",
        json=_valid_order_payload(fries.id, latitude=str(boundary_lat), longitude=str(boundary_lon)),
    )
    assert exact_resp.status_code == 201
    assert exact_resp.json()["delivery_distance_km"] == "3.00"


def test_missing_or_inactive_business_settings(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_database(db_session)
    fries = db_session.scalar(select(Product).where(Product.slug == "snacks-french-fries"))
    bs = db_session.scalar(select(BusinessSettings).limit(1))
    assert fries is not None and bs is not None

    # Inactive business
    bs.is_active = False
    db_session.commit()
    r_inactive = client.post("/api/v1/orders", json=_valid_order_payload(fries.id))
    assert r_inactive.status_code == 400

    # Missing business settings
    db_session.delete(bs)
    db_session.commit()
    r_missing = client.post("/api/v1/orders", json=_valid_order_payload(fries.id))
    assert r_missing.status_code == 503


def test_transaction_rollback_leaves_no_partial_records(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_database(db_session)
    fries = db_session.scalar(select(Product).where(Product.slug == "snacks-french-fries"))
    assert fries is not None

    with patch.object(db_session, "commit", side_effect=RuntimeError("Simulated DB failure")):
        try:
            client.post("/api/v1/orders", json=_valid_order_payload(fries.id))
        except Exception:
            pass

    assert db_session.scalar(select(func.count(Order.id))) == 0
    assert db_session.scalar(select(func.count(OrderItem.id))) == 0
    assert db_session.scalar(select(func.count(Customer.id))) == 0


def test_order_number_uniqueness_and_idempotent_retry(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_database(db_session)
    fries = db_session.scalar(select(Product).where(Product.slug == "snacks-french-fries"))
    assert fries is not None

    r1 = client.post(
        "/api/v1/orders",
        headers={"Idempotency-Key": "retry-key-123456"},
        json=_valid_order_payload(fries.id),
    )
    assert r1.status_code == 201
    order_num_1 = r1.json()["order_number"]

    # Idempotent retry returns same order and does not create a duplicate
    r2 = client.post(
        "/api/v1/orders",
        headers={"Idempotency-Key": "retry-key-123456"},
        json=_valid_order_payload(fries.id),
    )
    assert r2.status_code == 201
    assert r2.json()["order_number"] == order_num_1
    assert r2.json()["idempotent_replay"] is True
    assert r2.json()["lookup_token"] is None

    # Second distinct order gets a different unique order_number
    r3 = client.post("/api/v1/orders", json=_valid_order_payload(fries.id))
    assert r3.status_code == 201
    assert r3.json()["order_number"] != order_num_1
    assert db_session.scalar(select(func.count(Order.id))) == 2


def test_secure_order_lookup_and_historical_price_preservation(
    client: TestClient,
    db_session: Session,
    admin_headers: dict[str, str],
) -> None:
    seed_database(db_session)
    fries = db_session.scalar(select(Product).where(Product.slug == "snacks-french-fries"))
    assert fries is not None

    create_resp = client.post("/api/v1/orders", json=_valid_order_payload(fries.id))
    assert create_resp.status_code == 201
    order_number = create_resp.json()["order_number"]
    token = create_resp.json()["lookup_token"]

    # Admin edits product name and price AFTER order creation
    patch_resp = client.patch(
        f"/api/v1/admin/products/{fries.id}",
        headers=admin_headers,
        json={"name": "Truffle Fries", "price": "199.00"},
    )
    assert patch_resp.status_code == 200

    # Missing token -> 401
    assert client.get(f"/api/v1/orders/{order_number}").status_code == 401
    # Wrong token -> 404 (no enumeration)
    assert client.get(f"/api/v1/orders/{order_number}", headers={"X-Order-Token": "wrong"}).status_code == 404
    # Nonexistent order -> 404
    assert client.get("/api/v1/orders/HGC-00000000-999999", headers={"X-Order-Token": token}).status_code == 404

    # Valid lookup preserves historical snapshot (French Fries @ 60.00) and masks phone
    lookup_resp = client.get(f"/api/v1/orders/{order_number}", headers={"X-Order-Token": token})
    assert lookup_resp.status_code == 200
    body = lookup_resp.json()
    assert body["customer_phone_masked"] == "*********3210"
    assert "delivery_address" not in body
    assert body["items"][0]["product_name_snapshot"] == "French Fries"
    assert body["items"][0]["unit_price_snapshot"] == "60.00"
    assert body["subtotal"] == "120.00"
