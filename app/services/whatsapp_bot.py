"""Persistent PostgreSQL WhatsApp conversational ordering state machine."""

import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    BusinessSettings,
    Category,
    OrderSource,
    Product,
    WhatsAppConversationState,
    WhatsAppSession,
)
from app.schemas.order import OrderCreate, OrderItemCreate
from app.schemas.whatsapp import WhatsAppWebhookPayload
from app.services.delivery import check_delivery_eligibility
from app.services.orders import create_website_cod_order

logger = logging.getLogger(__name__)

MAX_ITEM_QTY = 50
RESTART_COMMANDS = frozenset({"hi", "hello", "hey", "menu", "start", "restart"})


def _build_welcome_and_categories(db: Session, session: WhatsAppSession) -> str:
    categories = db.scalars(
        select(Category)
        .where(Category.is_active.is_(True))
        .order_by(Category.display_order.asc(), Category.id.asc())
    ).all()
    if not categories:
        return "Welcome to Hidden Gem Cafe! Our menu is currently being updated. Please try again shortly."

    cat_map: dict[str, int] = {}
    lines = [
        "Welcome to *Hidden Gem Cafe*! 🍨",
        "Reply with a category number to browse our menu:",
        "",
    ]
    for idx, cat in enumerate(categories, start=1):
        cat_map[str(idx)] = cat.id
        lines.append(f"{idx}. {cat.name}")
    lines.append("\nReply *CART* to view your cart or *RESTART* anytime.")

    session.current_state = WhatsAppConversationState.CATEGORY_SELECTION.value
    session.selected_category_id = None
    session.selected_product_id = None
    session.context_json = {**session.context_json, "category_map": cat_map}
    return "\n".join(lines)


def _build_category_products(db: Session, session: WhatsAppSession, category: Category) -> str:
    products = db.scalars(
        select(Product)
        .where(Product.category_id == category.id, Product.is_active.is_(True))
        .order_by(Product.display_order.asc(), Product.id.asc())
    ).all()
    if not products:
        return f"*{category.name}* currently has no active items.\nReply *MENU* to choose another category."

    prod_map: dict[str, int] = {}
    lines = [f"*{category.name}* — Reply with an item number:", ""]
    for idx, prod in enumerate(products, start=1):
        prod_map[str(idx)] = prod.id
        avail = "" if prod.is_available else " [Unavailable]"
        lines.append(f"{idx}. {prod.name} — ₹{prod.price}{avail}")
    lines.append("\nReply *MENU* for categories or *CART* to review your cart.")

    session.current_state = WhatsAppConversationState.PRODUCT_SELECTION.value
    session.selected_category_id = category.id
    session.selected_product_id = None
    session.context_json = {**session.context_json, "product_map": prod_map}
    return "\n".join(lines)


def _build_cart_summary(db: Session, session: WhatsAppSession) -> str:
    cart_items: list[dict] = session.cart_json or []
    if not cart_items:
        return "Your cart is empty.\n" + _build_welcome_and_categories(db, session)

    product_ids = [item["product_id"] for item in cart_items]
    products = db.scalars(select(Product).where(Product.id.in_(product_ids))).all()
    prod_by_id = {p.id: p for p in products}

    subtotal = Decimal("0.00")
    lines = ["*Your Cart:*", ""]
    for item in cart_items:
        prod = prod_by_id.get(item["product_id"])
        if prod and prod.is_active and prod.is_available:
            line_total = (Decimal(prod.price) * int(item["quantity"])).quantize(Decimal("0.01"))
            subtotal += line_total
            lines.append(f"• {prod.name} × {item['quantity']} = ₹{line_total}")
        else:
            lines.append(f"• {item.get('name', 'Item')} × {item['quantity']} [Unavailable]")

    lines.extend([
        "",
        f"Estimated Subtotal: *₹{subtotal}*",
        "",
        "Reply:",
        "1. Add more items",
        "2. Proceed to checkout",
        "3. Clear cart",
    ])
    session.current_state = WhatsAppConversationState.CART_REVIEW.value
    return "\n".join(lines)


def _reset_session(session: WhatsAppSession, ttl_minutes: int) -> None:
    session.current_state = WhatsAppConversationState.WELCOME.value
    session.selected_category_id = None
    session.selected_product_id = None
    session.cart_json = []
    session.customer_name = None
    session.delivery_address = None
    session.latitude = None
    session.longitude = None
    session.context_json = {}
    session.expires_at = datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)


def _parse_coordinates_text(text: str) -> tuple[Decimal, Decimal] | None:
    """Parse explicit 'lat, lon' coordinates if shared as text fallback; never fabricates coords."""
    match = re.fullmatch(r"\s*(-?\d{1,2}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)\s*", text)
    if not match:
        return None
    return Decimal(match.group(1)), Decimal(match.group(2))


def process_whatsapp_message(
    db: Session,
    payload: WhatsAppWebhookPayload,
    ttl_minutes: int = 60,
) -> tuple[str, str]:
    """Process one verified, deduplicated WhatsApp message and return (reply_text, new_state)."""
    now = datetime.now(timezone.utc)
    session = db.scalar(
        select(WhatsAppSession)
        .where(WhatsAppSession.phone_number == payload.from_phone)
        .with_for_update()
    )
    if session is None:
        session = WhatsAppSession(
            phone_number=payload.from_phone,
            current_state=WhatsAppConversationState.WELCOME.value,
            cart_json=[],
            context_json={},
            expires_at=now + timedelta(minutes=ttl_minutes),
        )
        db.add(session)
        db.flush()
    elif session.expires_at <= now:
        _reset_session(session, ttl_minutes)

    session.expires_at = now + timedelta(minutes=ttl_minutes)
    raw_text = (payload.text or "").strip()
    lower_text = raw_text.lower()

    # Global restart / cancel / cart commands
    if lower_text in RESTART_COMMANDS:
        if lower_text == "restart":
            _reset_session(session, ttl_minutes)
        reply = _build_welcome_and_categories(db, session)
        db.commit()
        return reply, session.current_state

    if lower_text == "cancel":
        _reset_session(session, ttl_minutes)
        db.commit()
        return "Order cancelled. Send *HI* anytime to start a new order.", session.current_state

    if lower_text == "cart":
        reply = _build_cart_summary(db, session)
        db.commit()
        return reply, session.current_state

    state = session.current_state

    if state == WhatsAppConversationState.WELCOME.value:
        reply = _build_welcome_and_categories(db, session)

    elif state == WhatsAppConversationState.CATEGORY_SELECTION.value:
        cat_id = (session.context_json or {}).get("category_map", {}).get(raw_text)
        cat = db.get(Category, cat_id) if cat_id else None
        if cat is None or not cat.is_active:
            reply = "Invalid category number. Please reply with a valid category number or *MENU*."
        else:
            reply = _build_category_products(db, session, cat)

    elif state == WhatsAppConversationState.PRODUCT_SELECTION.value:
        prod_id = (session.context_json or {}).get("product_map", {}).get(raw_text)
        prod = db.get(Product, prod_id) if prod_id else None
        if prod is None or not prod.is_active:
            reply = "Invalid item number. Please reply with a valid item number or *MENU*."
        elif not prod.is_available:
            reply = f"Sorry, *{prod.name}* is currently unavailable. Please choose another item."
        else:
            session.selected_product_id = prod.id
            session.current_state = WhatsAppConversationState.QUANTITY_SELECTION.value
            reply = f"Selected *{prod.name}* (₹{prod.price}).\nHow many would you like? (Reply 1–{MAX_ITEM_QTY})"

    elif state == WhatsAppConversationState.QUANTITY_SELECTION.value:
        if not raw_text.isdigit() or not (1 <= int(raw_text) <= MAX_ITEM_QTY):
            reply = f"Please enter a valid quantity between 1 and {MAX_ITEM_QTY}."
        else:
            qty = int(raw_text)
            prod = db.get(Product, session.selected_product_id) if session.selected_product_id else None
            if prod is None or not prod.is_active or not prod.is_available:
                reply = "That item is no longer available. Reply *MENU* to browse items."
                session.current_state = WhatsAppConversationState.CATEGORY_SELECTION.value
            else:
                cart = list(session.cart_json or [])
                existing = next((i for i in cart if i["product_id"] == prod.id), None)
                if existing:
                    new_qty = existing["quantity"] + qty
                    if new_qty > MAX_ITEM_QTY:
                        db.commit()
                        return f"Maximum quantity per item is {MAX_ITEM_QTY}.", session.current_state
                    existing["quantity"] = new_qty
                    existing["name"] = prod.name
                else:
                    cart.append({"product_id": prod.id, "name": prod.name, "quantity": qty})
                session.cart_json = cart
                reply = _build_cart_summary(db, session)

    elif state == WhatsAppConversationState.CART_REVIEW.value:
        if raw_text == "1":
            reply = _build_welcome_and_categories(db, session)
        elif raw_text == "2":
            if not session.cart_json:
                reply = _build_welcome_and_categories(db, session)
            else:
                session.current_state = WhatsAppConversationState.CUSTOMER_DETAILS.value
                session.context_json = {**session.context_json, "details_step": "name"}
                reply = "Please enter your *Full Name*:"
        elif raw_text == "3":
            session.cart_json = []
            reply = "Cart cleared.\n" + _build_welcome_and_categories(db, session)
        else:
            reply = "Please reply *1* (Add more), *2* (Checkout), or *3* (Clear cart)."

    elif state == WhatsAppConversationState.CUSTOMER_DETAILS.value:
        step = (session.context_json or {}).get("details_step", "name")
        if step == "name":
            if len(raw_text) < 2 or len(raw_text) > 120:
                reply = "Please enter a valid name (2–120 characters)."
            else:
                session.customer_name = raw_text
                session.context_json = {**session.context_json, "details_step": "address"}
                reply = "Please enter your full *Delivery Address*:"
        else:
            if len(raw_text) < 5 or len(raw_text) > 500:
                reply = "Please enter a complete delivery address (at least 5 characters)."
            else:
                session.delivery_address = raw_text
                session.current_state = WhatsAppConversationState.LOCATION_REQUEST.value
                reply = (
                    "Please share your *WhatsApp Live Location* pin so we can verify "
                    "you are within our delivery radius."
                )

    elif state == WhatsAppConversationState.LOCATION_REQUEST.value:
        coords = None
        if payload.message_type == "location" and payload.location is not None:
            coords = (payload.location.latitude, payload.location.longitude)
        elif raw_text:
            coords = _parse_coordinates_text(raw_text)

        if coords is None:
            reply = (
                "We need your GPS location pin to verify delivery eligibility "
                "(a text address alone cannot be used). Please share your WhatsApp location."
            )
        else:
            lat, lon = coords
            try:
                delivery = check_delivery_eligibility(db, lat, lon)
            except ValueError as exc:
                db.commit()
                return str(exc), session.current_state

            if not delivery.is_delivery_enabled:
                reply = "Sorry, delivery is currently disabled. Please try again later."
            elif not delivery.eligible:
                reply = (
                    f"Sorry, your location is {delivery.distance_km} km away, which is outside our "
                    f"{delivery.max_delivery_radius_km} km delivery radius.\n"
                    "Share another location or reply *CANCEL*."
                )
            else:
                session.latitude = lat
                session.longitude = lon
                cart_items = session.cart_json or []
                prod_ids = [i["product_id"] for i in cart_items]
                products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(prod_ids))).all()}
                subtotal = Decimal("0.00")
                summary_lines = ["*Order Summary (Cash on Delivery):*", ""]
                for item in cart_items:
                    prod = products.get(item["product_id"])
                    if not prod or not prod.is_active or not prod.is_available:
                        db.commit()
                        return "One of your cart items became unavailable. Reply *CART* to review.", session.current_state
                    line_total = (Decimal(prod.price) * int(item["quantity"])).quantize(Decimal("0.01"))
                    subtotal += line_total
                    summary_lines.append(f"• {prod.name} × {item['quantity']} = ₹{line_total}")

                total = (subtotal + Decimal(delivery.delivery_fee)).quantize(Decimal("0.01"))
                summary_lines.extend([
                    "",
                    f"Subtotal: ₹{subtotal}",
                    f"Delivery Fee ({delivery.distance_km} km): ₹{delivery.delivery_fee}",
                    f"*Total (COD): ₹{total}*",
                    "",
                    "Reply *CONFIRM* to place your order or *CANCEL* to abort.",
                ])
                session.current_state = WhatsAppConversationState.ORDER_CONFIRMATION.value
                session.context_json = {
                    **session.context_json,
                    "checkout_idempotency_key": f"wa-{session.id}-{secrets.token_hex(8)}",
                }
                reply = "\n".join(summary_lines)

    elif state == WhatsAppConversationState.ORDER_CONFIRMATION.value:
        if raw_text.upper() != "CONFIRM":
            reply = "Reply *CONFIRM* to place your Cash on Delivery order, or *CANCEL* to abort."
        else:
            idem_key = (session.context_json or {}).get("checkout_idempotency_key")
            order_payload = OrderCreate(
                customer_name=session.customer_name or "WhatsApp Customer",
                customer_phone=f"+{session.phone_number}",
                delivery_address=session.delivery_address or "",
                latitude=session.latitude,
                longitude=session.longitude,
                items=[
                    OrderItemCreate(product_id=i["product_id"], quantity=i["quantity"])
                    for i in (session.cart_json or [])
                ],
            )
            try:
                created = create_website_cod_order(
                    db,
                    order_payload,
                    header_idempotency_key=idem_key,
                    source=OrderSource.WHATSAPP.value,
                )
            except HTTPException as exc:
                return f"Unable to place order: {exc.detail}", session.current_state

            session.current_state = WhatsAppConversationState.ORDER_COMPLETED.value
            session.cart_json = []
            return (
                f"Order Confirmed! 🎉\n"
                f"Order Number: *{created.order_number}*\n"
                f"Total (Cash on Delivery): *₹{created.total_amount}*\n"
                f"Send *HI* anytime to start a new order.",
                session.current_state,
            )

    else:
        reply = _build_welcome_and_categories(db, session)

    db.commit()
    return reply, session.current_state
