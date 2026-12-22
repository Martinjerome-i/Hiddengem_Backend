"""Pydantic v2 schemas for incoming WhatsApp webhooks."""

import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class WhatsAppLocationPayload(BaseModel):
    """Customer-shared GPS coordinates."""

    latitude: Decimal = Field(ge=Decimal("-90"), le=Decimal("90"))
    longitude: Decimal = Field(ge=Decimal("-180"), le=Decimal("180"))


class WhatsAppWebhookPayload(BaseModel):
    """Normalized incoming WhatsApp webhook event."""

    event_id: str = Field(min_length=1, max_length=128)
    from_phone: str = Field(min_length=10, max_length=24)
    message_type: Literal["text", "location"] = "text"
    text: str | None = Field(default=None, max_length=1000)
    location: WhatsAppLocationPayload | None = None
    timestamp: int | None = None

    @field_validator("from_phone")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        digits = re.sub(r"\D+", "", value.strip())
        if not (10 <= len(digits) <= 15):
            raise ValueError("Invalid WhatsApp phone number.")
        return digits


class WhatsAppWebhookResponse(BaseModel):
    """Webhook acknowledgement response."""

    status: Literal["processed", "duplicate_ignored"]
    event_id: str
    state: str | None = None
    reply_dispatched: bool = False
