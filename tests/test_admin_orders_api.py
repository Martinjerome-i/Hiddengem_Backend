"""Comprehensive Phase 4B tests for Admin Order Management and Status Workflow."""

from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cli import seed_database
from app.models import (
    Customer,
    Order,
    OrderItem,
    OrderSource,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    Product,
)
from app.services.orders import hash_lookup_token


def _seed_sample_orders(client: TestClient, db_session: Session) -> tuple[str, str]:
    """Create one website order via API and one whatsapp order directly in DB."""
    seed_database(db_session)
    fries = db_session.scalar(select(Product).where(Product.slug == "snacks-french-fries"))
    assert fries is not None

    # 1. Website order via checkout API
    r_web = client.post(
        "/api/v1/orders",
        json={
            "customer_name": "Priya Dharshini",
            "customer_phone": "+919876500001",
            "delivery_address": "10 Main Road, Pollachi",
            "latitude": "10.665000",
            "longitude": "77.008200",
            "items": [{"product_id": fries.id, "quantity": 2}],
        },
    )
    assert r_web.status_code == 201
    web_order_num = r_web.json()["order_number"]

    # 2. WhatsApp order in DB
    wa_customer = Customer(name="Karthik Raja", phone="+919876500002")
    db_session.add(wa_customer)
    db_session.flush()

    wa_order = Order(
        order_number="HGC-20261222-WA0001",
        customer_id=wa_customer.id,
        source=OrderSource.WHATSAPP.value,
        status=OrderStatus.CONFIRMED.value,
        payment_method=PaymentMethod.COD.value,
        payment_status=PaymentStatus.PENDING.value,
        subtotal=Decimal("70.00"),
        delivery_fee=Decimal("0.00"),
        total_amount=Decimal("70.00"),
        delivery_address="45 Temple Street, Pollachi",
        latitude=Decimal("10.661000"),
        longitude=Decimal("77.009000"),
        delivery_distance_km=Decimal("0.25"),
        lookup_token_hash=hash_lookup_token("wa-secret-token"),
        items=[
            OrderItem(
                product_id=fries.id,
                product_name_snapshot="Peri Peri French Fries",
                unit_price_snapshot=Decimal("70.00"),
                quantity=1,
                line_total=Decimal("70.00"),
            )
        ],
    )
    db_session.add(wa_order)
    db_session.commit()
    return web_order_num, wa_order.order_number


def test_admin_orders_auth_and_role_permissions(
    client: TestClient,
    db_session: Session,
    manager_headers: dict[str, str],
) -> None:
    web_num, _ = _seed_sample_orders(client, db_session)

    # Unauthenticated rejected
    assert client.get("/api/v1/admin/orders").status_code == 401
    assert client.get(f"/api/v1/admin/orders/{web_num}").status_code == 401
    assert client.patch(f"/api/v1/admin/orders/{web_num}/status", json={"status": "confirmed"}).status_code == 401

    # Manager can read list, detail, history, but cannot mutate status (403)
    assert client.get("/api/v1/admin/orders", headers=manager_headers).status_code == 200
    assert client.get(f"/api/v1/admin/orders/{web_num}", headers=manager_headers).status_code == 200
    assert client.get(f"/api/v1/admin/orders/{web_num}/history", headers=manager_headers).status_code == 200
    assert (
        client.patch(
            f"/api/v1/admin/orders/{web_num}/status",
            headers=manager_headers,
            json={"status": "confirmed"},
        ).status_code
        == 403
    )


def test_admin_order_list_filters_search_pagination_and_privacy(
    client: TestClient,
    db_session: Session,
    admin_headers: dict[str, str],
) -> None:
    web_num, wa_num = _seed_sample_orders(client, db_session)

    # Full list + privacy checks (no address, no lookup_token_hash, masked phone)
    list_resp = client.get("/api/v1/admin/orders?page=1&page_size=1", headers=admin_headers)
    assert list_resp.status_code == 200
    body = list_resp.json()
    assert body["total"] == 2
    assert body["page"] == 1
    assert body["page_size"] == 1
    assert body["total_pages"] == 2
    assert len(body["items"]) == 1
    assert "delivery_address" not in body["items"][0]
    assert "lookup_token" not in list_resp.text

    # Search by order number, customer name, and phone
    assert client.get(f"/api/v1/admin/orders?search={wa_num}", headers=admin_headers).json()["total"] == 1
    assert client.get("/api/v1/admin/orders?search=Priya", headers=admin_headers).json()["total"] == 1
    assert client.get("/api/v1/admin/orders?search=500002", headers=admin_headers).json()["total"] == 1

    # Source filter (website vs whatsapp)
    web_filtered = client.get("/api/v1/admin/orders?source=website", headers=admin_headers).json()
    assert web_filtered["total"] == 1
    assert web_filtered["items"][0]["order_number"] == web_num

    wa_filtered = client.get("/api/v1/admin/orders?source=whatsapp", headers=admin_headers).json()
    assert wa_filtered["total"] == 1
    assert wa_filtered["items"][0]["order_number"] == wa_num

    # Status, payment, and date filters
    assert client.get("/api/v1/admin/orders?status=confirmed", headers=admin_headers).json()["total"] == 1
    assert client.get("/api/v1/admin/orders?payment_method=cod&payment_status=pending", headers=admin_headers).json()["total"] == 2

    today = date.today().isoformat()
    future = (date.today() + timedelta(days=5)).isoformat()
    assert client.get(f"/api/v1/admin/orders?date_from={today}", headers=admin_headers).json()["total"] == 2
    assert client.get(f"/api/v1/admin/orders?date_from={future}", headers=admin_headers).json()["total"] == 0


def test_admin_order_detail_and_historical_snapshot_accuracy(
    client: TestClient,
    db_session: Session,
    admin_headers: dict[str, str],
) -> None:
    web_num, _ = _seed_sample_orders(client, db_session)

    # Edit product price AFTER order creation
    fries = db_session.scalar(select(Product).where(Product.slug == "snacks-french-fries"))
    assert fries is not None
    client.patch(
        f"/api/v1/admin/products/{fries.id}",
        headers=admin_headers,
        json={"name": "Gold Fries", "price": "250.00"},
    )

    detail_resp = client.get(f"/api/v1/admin/orders/{web_num}", headers=admin_headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert "lookup_token" not in detail_resp.text
    assert detail["source"] == "website"
    assert detail["customer"]["phone"] == "+919876500001"
    assert detail["delivery_address"] == "10 Main Road, Pollachi"
    assert detail["items"][0]["product_name_snapshot"] == "French Fries"
    assert detail["items"][0]["unit_price_snapshot"] == "60.00"
    assert detail["subtotal"] == "120.00"


def test_status_workflow_history_cancellation_and_concurrency(
    client: TestClient,
    db_session: Session,
    admin_headers: dict[str, str],
) -> None:
    web_num, wa_num = _seed_sample_orders(client, db_session)

    # Invalid transition: pending -> delivered directly -> 422
    bad_trans = client.patch(
        f"/api/v1/admin/orders/{web_num}/status",
        headers=admin_headers,
        json={"status": "delivered"},
    )
    assert bad_trans.status_code == 422

    # Valid transitions: pending -> confirmed -> preparing -> ready -> out_for_delivery -> delivered
    for next_status in ("confirmed", "preparing", "ready", "out_for_delivery", "delivered"):
        resp = client.patch(
            f"/api/v1/admin/orders/{web_num}/status",
            headers=admin_headers,
            json={"status": next_status},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == next_status

    # Delivered order cannot be modified, and payment_status remains pending (not auto-paid)
    delivered_detail = client.get(f"/api/v1/admin/orders/{web_num}", headers=admin_headers).json()
    assert delivered_detail["payment_status"] == "pending"
    assert len(delivered_detail["status_history"]) == 5

    modify_delivered = client.patch(
        f"/api/v1/admin/orders/{web_num}/status",
        headers=admin_headers,
        json={"status": "cancelled", "reason": "Too late"},
    )
    assert modify_delivered.status_code == 422

    # Cancellation requires reason
    no_reason = client.patch(
        f"/api/v1/admin/orders/{wa_num}/status",
        headers=admin_headers,
        json={"status": "cancelled"},
    )
    assert no_reason.status_code == 422

    # Concurrent update protection via expected_status
    conflict = client.patch(
        f"/api/v1/admin/orders/{wa_num}/status",
        headers=admin_headers,
        json={"status": "preparing", "expected_status": "pending"},  # wa_num is already confirmed
    )
    assert conflict.status_code == 409

    # Valid cancellation with reason
    cancel_ok = client.patch(
        f"/api/v1/admin/orders/{wa_num}/status",
        headers=admin_headers,
        json={"status": "cancelled", "reason": "Customer requested cancellation", "expected_status": "confirmed"},
    )
    assert cancel_ok.status_code == 200
    assert cancel_ok.json()["status"] == "cancelled"

    # Cancelled order cannot be modified
    modify_cancelled = client.patch(
        f"/api/v1/admin/orders/{wa_num}/status",
        headers=admin_headers,
        json={"status": "confirmed"},
    )
    assert modify_cancelled.status_code == 422

    # History endpoint returns immutable cancellation entry with reason
    hist = client.get(f"/api/v1/admin/orders/{wa_num}/history", headers=admin_headers).json()
    assert len(hist) == 1
    assert hist[0]["previous_status"] == "confirmed"
    assert hist[0]["new_status"] == "cancelled"
    assert hist[0]["reason"] == "Customer requested cancellation"
