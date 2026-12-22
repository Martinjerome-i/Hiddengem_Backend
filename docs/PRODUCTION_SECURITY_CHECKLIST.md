# Production Security Checklist — Hidden Gem Cafe

- [x] **No Secrets in Git:** `.env` is gitignored; `.env.example` and `render.yaml` contain placeholders only.
- [x] **Production Secret Validation:** `Settings` rejects `DEBUG=True`, weak/placeholder `SECRET_KEY` (<32 chars), weak `WHATSAPP_WEBHOOK_SECRET` (<16 chars), wildcard `CORS_ALLOWED_ORIGINS`, and wildcard `TRUSTED_HOSTS` when `APP_ENV=production`.
- [x] **JWT Expiry & Persistent Revocation:** `HS256` JWTs expire in `3600s`; logout persists `jti` in PostgreSQL `revoked_tokens`.
- [x] **Admin Browser Token Storage:** `/admin/` holds Bearer JWTs **strictly in memory** (never `localStorage`). *Remaining risk:* Any third-party script or XSS on the same origin could read JS memory; keep zero third-party scripts in `/admin/`, or upgrade `/admin/auth/login` to `HttpOnly; Secure; SameSite=Lax` cookies in a future hardening pass.
- [x] **CORS & TrustedHost:** Explicit allowlists only; `Idempotency-Key` and `X-Order-Token` allowed in preflight.
- [x] **Webhook Security:** `POST /api/v1/webhooks/whatsapp` validates `X-Webhook-Secret` via `hmac.compare_digest` and deduplicates `event_id` in PostgreSQL.
- [x] **Rate Limiting:** `SlidingWindowRateLimiter` protects `/orders` and `/webhooks/whatsapp` (recommend adding Cloudflare/edge or Redis rate limiting for multi-worker scale).
- [x] **SQL Injection & Error Sanitization:** SQLAlchemy ORM parameterized queries; global exception handlers hide stack traces and SQL errors.
- [x] **Customer Data Protection:** Customer lookup requires one-time `X-Order-Token` (SHA-256 hashed in DB) and masks phone numbers; list APIs omit raw addresses.
