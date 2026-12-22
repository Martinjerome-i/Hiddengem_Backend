# WhatsApp Webhook API — Hidden Gem Cafe

**Endpoint:** `POST /api/v1/webhooks/whatsapp`

---

## 1. Security & Deduplication

- **Authentication:** Requires `X-Webhook-Secret` (or `Authorization: Bearer <secret>`) matching `WHATSAPP_WEBHOOK_SECRET` via `hmac.compare_digest` (`401 Unauthorized` on mismatch).
- **Deduplication:** Inserts `event_id` into `whatsapp_webhook_events` (unique index). Duplicate deliveries return `200 {"status": "duplicate_ignored"}` without reprocessing or sending duplicate replies.
- **Rate Limiting:** Protected by `rate_limit_orders`.
- **Logging:** API tokens, phone numbers, addresses, and message contents are never logged.

---

## 2. Normalized Payload Schema

```json
{
  "event_id": "msg-abc-123",
  "from_phone": "919876543210",
  "message_type": "text",
  "text": "Hi",
  "location": null
}
```

For location sharing:
```json
{
  "event_id": "msg-loc-456",
  "from_phone": "919876543210",
  "message_type": "location",
  "location": {
    "latitude": "10.665000",
    "longitude": "77.008200"
  }
}
```
