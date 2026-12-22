# Render Backend Deployment Guide — Hidden Gem Cafe

**Blueprint File:** `render.yaml` (repository root)

---

## 1. Service Configuration

- **Root Directory:** `backend`
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers`
- **Health Check Path:** `/api/v1/health`
- **Pool Limits:** `DB_POOL_SIZE=5`, `DB_MAX_OVERFLOW=5` (sized for free-tier PostgreSQL connection limits).

---

## 2. Free-Tier Behavior & Constraints

- Render Free Web Services have **512 MB RAM** and **spin down after 15 minutes of inactivity** (first request after sleep incurs a cold-start delay).
- Render Free has **no persistent local disk**; never store uploaded images or SQLite files locally.

---

## 3. User Dashboard Steps

1. Create a new **Web Service** (or Blueprint) in Render connected to `Martinjerome-i/hiddengem`.
2. Fill in the `sync: false` environment variables (`DATABASE_URL`, `CORS_ALLOWED_ORIGINS`, `TRUSTED_HOSTS`, `XOFTAPI_INSTANCE_ID`, `XOFTAPI_API_TOKEN`).
3. Run `alembic upgrade head`, `python -m app.cli seed-menu`, and `python -m app.cli create-super-admin` once against the production database after approval.
