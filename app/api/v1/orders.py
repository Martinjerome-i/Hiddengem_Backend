"""Customer Cash on Delivery (COD) ordering and secure lookup endpoints."""

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.orm import Session

from app.core.rate_limit import rate_limit_orders
from app.db.session import get_db
from app.schemas.order import OrderCreate, OrderCreateResponse, OrderLookupResponse
from app.services.orders import create_website_cod_order, lookup_order_by_number_and_token

router = APIRouter(prefix="/orders", tags=["customer-orders"])


@router.post(
    "",
    response_model=OrderCreateResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_orders)],
    summary="Create Website COD Order",
)
def create_order(
    payload: OrderCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> OrderCreateResponse:
    """Create a Cash on Delivery order from the website."""
    return create_website_cod_order(db, payload, header_idempotency_key=idempotency_key)


@router.get(
    "/{order_number}",
    response_model=OrderLookupResponse,
    dependencies=[Depends(rate_limit_orders)],
    summary="Secure Customer Order Lookup",
)
def get_order(
    order_number: str,
    x_order_token: str | None = Header(default=None, alias="X-Order-Token"),
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> OrderLookupResponse:
    """Look up an order using its order number and one-time lookup token."""
    effective_token = x_order_token or token
    return lookup_order_by_number_and_token(db, order_number, effective_token)
