"""Comprehensive Phase 5 tests for XoftAPI WhatsApp ordering integration."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.whatsapp import get_xoftapi_client
from app.cli import seed_database
from app.models import Order, Product, WhatsAppSession


def _send_wa(
    client: TestClient,
    mock_xoft: MagicMock,
    event_id: str,
    *,
    phone: str = "919876543299",
    text: str | None = None,
    message_type: str = "text",
    location: dict | None = None,
    secret: str = "dev-whatsapp-webhook-secret",
):
    client.app.dependency_overrides[get_xoftapi_client] = lambda: mock_xoft
    return client.post(
        "/api/v1/webhooks/whatsapp",
        headers={"X-Webhook-Secret": secret},
        json={
            "event_id": event_id,
            "from_phone": phone,
            "message_type": message_type,
            "text": text,
            "location": location,
        },
    )


def test_webhook_auth_and_invalid_payloads(client: TestClient) -> None:
    mock_xoft = MagicMock()
    mock_xoft.send_text_message.return_value = True

    # Missing/wrong secret -> 401
    r_unauth = client.post(
        "/api/v1/webhooks/whatsapp",
        json={"event_id": "e1", "from_phone": "919876543299", "text": "Hi"},
    )
    assert r_unauth.status_code == 401

    r_bad_secret = _send_wa(client, mock_xoft, "e1", text="Hi", secret="wrong-secret")
    assert r_bad_secret.status_code == 401

    # Invalid phone -> 422
    r_bad_phone = _send_wa(client, mock_xoft, "e2", phone="123", text="Hi")
    assert r_bad_phone.status_code == 422
    mock_xoft.send_text_message.assert_not_called()


def test_duplicate_webhook_event_ignored(client: TestClient, db_session: Session) -> None:
    seed_database(db_session)
    mock_xoft = MagicMock()
    mock_xoft.send_text_message.return_value = True

    r1 = _send_wa(client, mock_xoft, "dup-evt-1", text="Hi")
    assert r1.status_code == 200
    assert r1.json()["status"] == "processed"
    assert mock_xoft.send_text_message.call_count == 1

    r2 = _send_wa(client, mock_xoft, "dup-evt-1", text="Hi")
    assert r2.status_code == 200
    assert r2.json()["status"] == "duplicate_ignored"
    assert mock_xoft.send_text_message.call_count == 1


def test_full_whatsapp_ordering_flow_and_shared_admin_visibility(
    client: TestClient,
    db_session: Session,
    admin_headers: dict[str, str],
) -> None:
    seed_database(db_session)
    fries = db_session.scalar(select(Product).where(Product.slug == "snacks-french-fries"))
    nuggets = db_session.scalar(select(Product).where(Product.slug == "snacks-veg-nuggets"))
    assert fries is not None and nuggets is not None
    nuggets.is_available = False
    db_session.commit()

    replies: list[str] = []
    mock_xoft = MagicMock()
    mock_xoft.send_text_message.side_effect = lambda _chat, msg: replies.append(msg) or True

    # 1. Hi -> Welcome & categories
    r = _send_wa(client, mock_xoft, "w1", text="Hi")
    assert r.status_code == 200
    assert r.json()["state"] == "category_selection"
    assert "Snacks" in replies[-1]

    # 2. Select category 1 (Snacks)
    r = _send_wa(client, mock_xoft, "w2", text="1")
    assert r.json()["state"] == "product_selection"
    assert "French Fries" in replies[-1]
    assert "[Unavailable]" in replies[-1]

    # 3. Unavailable item rejected
    r = _send_wa(client, mock_xoft, "w3", text="3")
    assert r.json()["state"] == "product_selection"
    assert "unavailable" in replies[-1].lower()

    # 4. Select French Fries (1)
    r = _send_wa(client, mock_xoft, "w4", text="1")
    assert r.json()["state"] == "quantity_selection"

    # 5. Invalid quantity rejected, then valid quantity 2
    _send_wa(client, mock_xoft, "w5", text="0")
    assert "between 1 and 50" in replies[-1]
    r = _send_wa(client, mock_xoft, "w6", text="2")
    assert r.json()["state"] == "cart_review"
    assert "₹120.00" in replies[-1]

    # 6. Proceed to checkout (2) -> Name -> Address
    r = _send_wa(client, mock_xoft, "w7", text="2")
    assert r.json()["state"] == "customer_details"
    _send_wa(client, mock_xoft, "w8", text="Meena Sundaram")
    r = _send_wa(client, mock_xoft, "w9", text="22 Gandhi Road, Pollachi")
    assert r.json()["state"] == "location_request"

    # 7. Plain text address rejected for location; outside-radius rejected; inside-radius accepted
    _send_wa(client, mock_xoft, "w10", text="Near Bus Stand")
    assert "GPS location pin" in replies[-1]

    _send_wa(
        client,
        mock_xoft,
        "w11",
        message_type="location",
        location={"latitude": "10.688900", "longitude": "77.008200"},
    )
    assert "outside our" in replies[-1].lower()

    r = _send_wa(
        client,
        mock_xoft,
        "w12",
        message_type="location",
        location={"latitude": "10.665000", "longitude": "77.008200"},
    )
    assert r.json()["state"] == "order_confirmation"
    assert "Total (COD): ₹120.00" in replies[-1]

    # 8. Confirm -> creates Order with source='whatsapp'
    r = _send_wa(client, mock_xoft, "w13", text="CONFIRM")
    assert r.json()["state"] == "order_completed"
    assert "Order Confirmed!" in replies[-1]

    # Verify in DB & Admin Order Management API
    assert db_session.scalar(select(func.count(Order.id))) == 1
    admin_orders = client.get("/api/v1/admin/orders?source=whatsapp", headers=admin_headers).json()
    assert admin_orders["total"] == 1
    assert admin_orders["items"][0]["source"] == "whatsapp"
    assert admin_orders["items"][0]["total_amount"] == "120.00"


def test_session_expiry_and_restart_clears_stale_cart(client: TestClient, db_session: Session) -> None:
    seed_database(db_session)
    mock_xoft = MagicMock()
    mock_xoft.send_text_message.return_value = True

    _send_wa(client, mock_xoft, "s1", text="Hi")
    _send_wa(client, mock_xoft, "s2", text="1")
    _send_wa(client, mock_xoft, "s3", text="1")
    _send_wa(client, mock_xoft, "s4", text="2")

    sess = db_session.scalar(select(WhatsAppSession).where(WhatsAppSession.phone_number == "919876543299"))
    assert sess is not None and len(sess.cart_json) == 1

    # Simulate expiry
    sess.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db_session.commit()

    r = _send_wa(client, mock_xoft, "s5", text="Hi")
    assert r.json()["state"] == "category_selection"
    db_session.refresh(sess)
    assert sess.cart_json == []
