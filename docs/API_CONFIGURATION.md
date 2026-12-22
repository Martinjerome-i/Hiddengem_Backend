# API Configuration & Security Guide

---

## 1. Environment Variables

| Variable | Description | Default / Example |
| :--- | :--- | :--- |
| `APP_NAME` | Service display name | `"Hidden Gem Cafe API"` |
| `APP_ENV` | Runtime environment (`development`, `test`, `production`) | `development` |
| `DEBUG` | FastAPI debug mode (must be `false` in `production`) | `false` |
| `API_V1_PREFIX` | Versioned API prefix | `/api/v1` |
| `LOG_LEVEL` | Logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) | `INFO` |
| `SECRET_KEY` | Cryptographic secret (>=32 chars required in `production`) | Placeholder in `.env.example` |
| `DATABASE_URL` | PostgreSQL connection URL (`postgresql+psycopg://...`) | Required |
| `CORS_ALLOWED_ORIGINS` | Allowed frontend origins (comma-separated or JSON array) | `http://localhost:8081,http://127.0.0.1:8081` |
| `TRUSTED_HOSTS` | Allowed `Host` headers for `TrustedHostMiddleware` | `localhost,127.0.0.1,testserver` |

---

## 2. Production Startup Validation

When `APP_ENV=production`, `Settings` enforces at startup:
- `DEBUG` must be `False`.
- `SECRET_KEY` must be at least 32 characters and must not contain placeholder text (`change-me`, `dev-only`).
- `CORS_ALLOWED_ORIGINS` must be non-empty and must not contain `*`.
- `DATABASE_URL` must use a PostgreSQL scheme.

---

## 3. Initial Endpoints (Phase 2)

| Method | Path | Purpose | Status Codes |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/` | Service name, version, and API prefix | `200` |
| `GET` | `/api/v1/health` | Liveness probe (no secrets exposed) | `200` |
| `GET` | `/api/v1/health/ready` | Readiness probe (verifies PostgreSQL `SELECT 1`) | `200` / `503` |
| `GET` | `/docs` | Swagger UI | `200` |
| `GET` | `/openapi.json` | OpenAPI 3.1 schema | `200` |
