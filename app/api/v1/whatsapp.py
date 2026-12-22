"""WhatsApp incoming webhook endpoint with secret auth and deduplication."""

import hmac
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.rate_limit import rate_limit_orders
from app.db.session import get_db
from app.models import WhatsAppWebhookEvent
from app.schemas.whatsapp import WhatsAppWebhookPayload, WhatsAppWebhookResponse
from app.services.whatsapp_bot import process_whatsapp_message
from app.services.xoftapi import XoftAPIClient

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["whatsapp-webhook"])


def get_xoftapi_client(request: Request) -> XoftAPIClient:
    """Dependency returning configured XoftAPIClient."""
    settings: Settings = request.app.state.settings
    return XoftAPIClient(settings)


def _verify_webhook_secret(
    request: Request,
    x_webhook_secret: str | None,
    authorization: str | None,
) -> None:
    settings: Settings = request.app.state.settings
    expected = settings.WHATSAPP_WEBHOOK_SECRET
    candidate = x_webhook_secret
    if not candidate and authorization and authorization.lower().startswith("bearer "):
        candidate = authorization[7:].strip()

    if not candidate or not hmac.compare_digest(candidate, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook authentication.",
        )


@router.post(
    "/whatsapp",
    response_model=WhatsAppWebhookResponse,
    dependencies=[Depends(rate_limit_orders)],
    summary="XoftAPI WhatsApp Incoming Webhook",
)
def whatsapp_webhook(
    payload: WhatsAppWebhookPayload,
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
    xoft_client: XoftAPIClient = Depends(get_xoftapi_client),
) -> WhatsAppWebhookResponse:
    """Authenticate, deduplicate, process, and reply to incoming WhatsApp messages."""
    _verify_webhook_secret(request, x_webhook_secret, authorization)

    existing_evt = db.scalar(
        select(WhatsAppWebhookEvent.id).where(WhatsAppWebhookEvent.event_id == payload.event_id)
    )
    if existing_evt is not None:
        return WhatsAppWebhookResponse(
            status="duplicate_ignored",
            event_id=payload.event_id,
            reply_dispatched=False,
        )

    evt = WhatsAppWebhookEvent(event_id=payload.event_id, phone_number=payload.from_phone)
    db.add(evt)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return WhatsAppWebhookResponse(
            status="duplicate_ignored",
            event_id=payload.event_id,
            reply_dispatched=False,
        )

    settings: Settings = request.app.state.settings
    reply_text, new_state = process_whatsapp_message(
        db,
        payload,
        ttl_minutes=settings.WHATSAPP_SESSION_TTL_MINUTES,
    )
    dispatched = xoft_client.send_text_message(payload.from_phone, reply_text)

    return WhatsAppWebhookResponse(
        status="processed",
        event_id=payload.event_id,
        state=new_state,
        reply_dispatched=dispatched,
    )
