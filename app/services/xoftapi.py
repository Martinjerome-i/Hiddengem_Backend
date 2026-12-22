"""XoftAPI outbound WhatsApp messaging client.

Uses only verified XoftAPI endpoints:
- POST {base_url}/instance/{instance_id}/sendMessage/{api_token}
"""

import logging

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)


class XoftAPIClient:
    """HTTP client for sending outbound WhatsApp messages via XoftAPI."""

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.XOFTAPI_BASE_URL.rstrip("/")
        self.instance_id = settings.XOFTAPI_INSTANCE_ID.strip()
        self.api_token = settings.XOFTAPI_API_TOKEN.strip()

    def is_configured(self) -> bool:
        """Return True if XoftAPI instance ID and token are configured."""
        return bool(self.base_url and self.instance_id and self.api_token)

    def send_text_message(self, chat_id: str, message: str) -> bool:
        """Dispatch a text message via XoftAPI sendMessage.

        Returns True when XoftAPI accepts the request (2xx); does not imply handset delivery.
        """
        if not self.is_configured():
            logger.warning("XoftAPI credentials not configured; outbound message skipped.")
            return False

        clean_chat_id = "".join(ch for ch in chat_id if ch.isdigit())
        url = f"{self.base_url}/instance/{self.instance_id}/sendMessage/{self.api_token}"
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(url, json={"chatId": clean_chat_id, "message": message})
            if 200 <= resp.status_code < 300:
                logger.info("XoftAPI sendMessage dispatched (status=%s)", resp.status_code)
                return True
            logger.warning("XoftAPI sendMessage failed (status=%s)", resp.status_code)
            return False
        except httpx.HTTPError as exc:
            logger.error("XoftAPI HTTP error during sendMessage: %s", exc.__class__.__name__)
            return False
