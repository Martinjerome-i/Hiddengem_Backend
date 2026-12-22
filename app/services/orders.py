"""Customer COD ordering and secure order lookup service."""

import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models import (
    BusinessSettings,
    Category,
    Customer,
    Order,
    OrderItem,
    OrderSource,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    Product,
    order_number_seq,
)
from app.schemas.order import (
    OrderCreate,
    OrderCreateResponse,
    OrderItemResponse,
    OrderLookupResponse,
)
from app.services.delivery import check_delivery_eligibility

logger = logging.getLogger(__name__)


def hash_lookup_token(token: str) -> str:
    """Return SHA-256 hex digest of an order lookup token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def mask_phone(phone: str) -> str:
    """Mask all but the last 4 digits of a phone number."""
    if len(phone) <= 4:
        return "****"
    return f"{'*' * (len(phone) - 4)}{phone[-4:]}"


def _to_create_response(
    order: Order,
    lookup_token: str | None = None,
    idempotent_replay: bool = False,
) -> OrderCreateResponse:
    return OrderCreateResponse(
        order_number=order.order_number,
        status=order.status,
        source=order.source,
        payment_method="cod",
        payment_status=order.payment_status,
        currency="INR",
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        total_amount=order.total_amount,
        delivery_distance_km=order.delivery_distance_km,
        items=[OrderItemResponse.model_validate(item) for item in order.items],
        lookup_token=lookup_token,
        idempotent_replay=idempotent_replay,
        created_at=order.created_at,
    )


def create_website_cod_order(
    db: Session,
    payload: OrderCreate,
    header_idempotency_key: str | None = None,
    source: str = OrderSource.WEBSITE.value,
) -> OrderCreateResponse:
    """Validate business, delivery radius, and products, then create a COD order atomically."""
    idem_key = (header_idempotency_key or payload.idempotency_key or "").strip() or None
    if idem_key is not None:
        existing = db.scalar(
            select(Order)
            .where(Order.idempotency_key == idem_key)
            .options(joinedload(Order.items))
        )
        if existing is not None:
            return _to_create_response(existing, lookup_token=None, idempotent_replay=True)

    # 1. Business settings & active check
    business = db.scalar(select(BusinessSettings).order_by(BusinessSettings.id.asc()).limit(1))
    if business is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Business settings are not configured.",
        )
    if not business.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Online ordering is currently closed.",
        )

    # 2. Delivery radius & coordinate check
    try:
        delivery = check_delivery_eligibility(db, payload.latitude, payload.longitude)
    except ValueError as exc:
        msg = str(exc)
        code = (
            status.HTTP_503_SERVICE_UNAVAILABLE
            if "not been initialized" in msg
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise HTTPException(status_code=code, detail=msg) from exc

    if not delivery.is_delivery_enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Delivery service is currently disabled.",
        )
    if not delivery.eligible:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Delivery address is {delivery.distance_km} km away, outside our "
                f"{delivery.max_delivery_radius_km} km delivery radius."
            ),
        )

    # 3. Consolidate quantities and validate products from PostgreSQL
    qty_by_product: dict[int, int] = {}
    for item in payload.items:
        qty_by_product[item.product_id] = qty_by_product.get(item.product_id, 0) + item.quantity
        if qty_by_product[item.product_id] > 50:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Maximum quantity per item is 50.",
            )

    products = db.scalars(
        select(Product)
        .where(Product.id.in_(qty_by_product.keys()))
        .options(joinedload(Product.category))
    ).all()
    products_map = {p.id: p for p in products}

    subtotal = Decimal("0.00")
    order_items: list[OrderItem] = []

    for product_id, quantity in qty_by_product.items():
        product = products_map.get(product_id)
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Product ID {product_id} does not exist.",
            )
        if not product.is_active or not product.category.is_active:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Product '{product.name}' is no longer active.",
            )
        if not product.is_available:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Product '{product.name}' is currently unavailable.",
            )

        unit_price = Decimal(product.price).quantize(Decimal("0.01"))
        line_total = (unit_price * quantity).quantize(Decimal("0.01"))
        subtotal += line_total
        order_items.append(
            OrderItem(
                product_id=product.id,
                product_name_snapshot=product.name,
                unit_price_snapshot=unit_price,
                quantity=quantity,
                line_total=line_total,
            )
        )

    delivery_fee = Decimal(delivery.delivery_fee).quantize(Decimal("0.01"))
    total_amount = (subtotal + delivery_fee).quantize(Decimal("0.01"))

    # 4. Atomic transaction: Customer upsert + Order + OrderItems
    lookup_token = secrets.token_urlsafe(32)
    lookup_hash = hash_lookup_token(lookup_token)

    try:
        customer = db.scalar(select(Customer).where(Customer.phone == payload.customer_phone))
        if customer is None:
            customer = Customer(name=payload.customer_name, phone=payload.customer_phone)
            db.add(customer)
            db.flush()
        else:
            customer.name = payload.customer_name

        seq_val = db.scalar(order_number_seq)
        today = datetime.now(timezone.utc).strftime("%Y%m%d")
        order_number = f"HGC-{today}-{int(seq_val):06d}"

        order = Order(
            order_number=order_number,
            customer_id=customer.id,
            source=source,
            status=OrderStatus.PENDING.value,
            payment_method=PaymentMethod.COD.value,
            payment_status=PaymentStatus.PENDING.value,
            subtotal=subtotal,
            delivery_fee=delivery_fee,
            total_amount=total_amount,
            delivery_address=payload.delivery_address,
            latitude=payload.latitude,
            longitude=payload.longitude,
            delivery_distance_km=delivery.distance_km,
            customer_notes=payload.customer_notes,
            idempotency_key=idem_key,
            lookup_token_hash=lookup_hash,
            items=order_items,
        )
        db.add(order)
        db.commit()
        db.refresh(order)
    except IntegrityError:
        db.rollback()
        if idem_key is not None:
            existing = db.scalar(
                select(Order)
                .where(Order.idempotency_key == idem_key)
                .options(joinedload(Order.items))
            )
            if existing is not None:
                return _to_create_response(existing, lookup_token=None, idempotent_replay=True)
        logger.error("Order creation integrity failure")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Could not create order due to a conflict. Please retry.",
        )
    except Exception:
        db.rollback()
        logger.error("Unexpected order creation failure; transaction rolled back")
        raise

    logger.info("Created website COD order %s (total=%s INR)", order.order_number, order.total_amount)
    return _to_create_response(order, lookup_token=lookup_token, idempotent_replay=False)


def lookup_order_by_number_and_token(
    db: Session,
    order_number: str,
    token: str | None,
) -> OrderLookupResponse:
    """Securely retrieve an order only when the caller provides the matching lookup token."""
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Order lookup token is required.",
        )

    order = db.scalar(
        select(Order)
        .where(Order.order_number == order_number)
        .options(joinedload(Order.customer), joinedload(Order.items))
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")

    provided_hash = hash_lookup_token(token)
    if not hmac.compare_digest(provided_hash, order.lookup_token_hash):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")

    return OrderLookupResponse(
        order_number=order.order_number,
        status=order.status,
        source=order.source,
        payment_method=order.payment_method,
        payment_status=order.payment_status,
        currency="INR",
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        total_amount=order.total_amount,
        delivery_distance_km=order.delivery_distance_km,
        customer_name=order.customer.name,
        customer_phone_masked=mask_phone(order.customer.phone),
        items=[OrderItemResponse.model_validate(item) for item in order.items],
        created_at=order.created_at,
    )
