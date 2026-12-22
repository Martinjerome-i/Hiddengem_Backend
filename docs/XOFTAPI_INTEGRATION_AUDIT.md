# XoftAPI Capability Audit — Hidden Gem Cafe

**Audit Date:** 2026-12-22  
**Provider:** XoftAPI (`xoftapi.lajix.com`)

---

## 1. Capability Matrix

| Capability | Status | Verified Endpoint / Format | Evidence & Notes | Implementation Implication |
| :--- | :--- | :--- | :--- | :--- |
| **Instance & Token Auth** | **Supported** | Path parameters: `/instance/{instance_id}/<action>/{api_token}` | Verified from API Credentials UI screenshot & `curl` examples. | Stored exclusively in env vars (`XOFTAPI_BASE_URL`, `XOFTAPI_INSTANCE_ID`, `XOFTAPI_API_TOKEN`); never committed or logged. |
| **Outbound Text Message** | **Supported** | `POST /api/v1/instance/{instance_id}/sendMessage/{api_token}` (`{"chatId": "91...", "message": "..."}`) | Verified from `curl` example. | Used for all conversational replies, numbered menus, cart summaries, and order confirmations. |
| **Outbound File by URL** | **Supported** | `POST /api/v1/instance/{instance_id}/sendFileByUrl/{api_token}` (`{"chatId", "urlFile", "fileName", "caption"}`) | Verified from `curl` example. | Available for future PDF/image invoice delivery. |
| **Outbound File Upload** | **Supported** | `POST /api/v1/instance/{instance_id}/sendFileByUpload/{api_token}` (`multipart/form-data`) | Verified from `curl` example. | Available for future local file uploads. |
| **Interactive Lists & Buttons** | **Unverified** | None provided in available docs. | No interactive list/button endpoint or payload example available. | Implemented a reliable **numbered text-menu fallback** (`1`, `2`, `3`, `cart`, `checkout`, `restart`) over `sendMessage`. |
| **Incoming Message Webhook** | **Unverified** | Exact XoftAPI webhook JSON payload & signature header not documented publicly. | Public `xoftapi.lajix.com` webhook docs are not available on the open web. | Implemented `POST /api/v1/webhooks/whatsapp` with `X-Webhook-Secret` auth, `event_id` deduplication, and normalized text + location schema. Exact field mapping must be verified against XoftAPI's dashboard webhook tester before production cutover. |
| **Incoming Customer Location Sharing** | **Unverified** | Exact XoftAPI location payload field names not documented. | No incoming location webhook example provided. | Webhook accepts structured `location: { latitude, longitude }` (validated via Haversine); also supports explicit `lat, lon` coordinate input as a documented fallback when GPS pin sharing is unavailable, without ever fabricating coordinates. |
| **Delivery Status Callbacks** | **Unverified** | Not documented in available XoftAPI materials. | No status callback schema provided. | Outbound API `2xx` is logged as *dispatched*, never assumed *delivered* to customer handset. |
| **Retry & Duplicate Webhook Behavior** | **Unverified** | Not documented. | Standard at-least-once webhook delivery assumed. | Enforced persistent `whatsapp_webhook_events` deduplication table keyed by `event_id` in PostgreSQL. |
