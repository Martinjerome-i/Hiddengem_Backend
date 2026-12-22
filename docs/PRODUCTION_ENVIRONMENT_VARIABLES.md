# Production Environment Variables — Hidden Gem Cafe

Set all values in the Render Dashboard (never commit `.env` or real values to Git).

| Variable | Example / Format | Required | Notes |
| :--- | :--- | :--- | :--- |
| `APP_NAME` | `Hidden Gem Cafe API` | Yes | Service display name |
| `APP_ENV` | `production` | Yes | Enables strict startup validation |
| `DEBUG` | `false` | Yes | Must be `false` in production |
| `API_V1_PREFIX` | `/api/v1` | Yes | API prefix |
| `LOG_LEVEL` | `INFO` | Yes | Structured JSON logging |
| `SECRET_KEY` | `<64-char random hex>` | Yes | Auto-generated on Render (`openssl rand -hex 32`) |
| `DATABASE_URL` | `postgresql+psycopg://user:pass@host/db?sslmode=require` | Yes | Neon PostgreSQL connection string |
| `CORS_ALLOWED_ORIGINS` | `https://hiddengemcafe.com,https://www.hiddengemcafe.com` | Yes | Explicit origins only (no `*`) |
| `TRUSTED_HOSTS` | `hiddengem-api.onrender.com,api.hiddengemcafe.com` | Yes | Explicit hosts only (no `*`) |
| `DB_POOL_SIZE` | `5` | Yes | Sized for free-tier DB |
| `DB_MAX_OVERFLOW` | `5` | Yes | Sized for free-tier DB |
| `XOFTAPI_BASE_URL` | `https://xoftapi.lajix.com/api/v1` | Yes | XoftAPI gateway base URL |
| `XOFTAPI_INSTANCE_ID` | `<instance-id>` | Yes | From XoftAPI dashboard |
| `XOFTAPI_API_TOKEN` | `<secret-token>` | Yes | From XoftAPI dashboard |
| `WHATSAPP_WEBHOOK_SECRET` | `<32-char random hex>` | Yes | Verified on `POST /api/v1/webhooks/whatsapp` |
| `WHATSAPP_SESSION_TTL_MINUTES` | `60` | No | Session expiry in minutes |
