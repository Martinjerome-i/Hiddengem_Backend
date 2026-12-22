# Database Setup Guide — PostgreSQL & Alembic

**Database:** PostgreSQL 15+ (tested against PostgreSQL 17)  
**ORM / Driver:** SQLAlchemy 2.x + `psycopg[binary]` (psycopg v3)  
**Migrations:** Alembic

---

## 1. Local PostgreSQL Database Creation

### Windows (PowerShell / `psql`)
```powershell
psql -U postgres -c "CREATE DATABASE hiddengem_dev;"
psql -U postgres -c "CREATE DATABASE hiddengem_test;"
```

### Linux / macOS
```bash
sudo -u postgres psql -c "CREATE DATABASE hiddengem_dev;"
sudo -u postgres psql -c "CREATE DATABASE hiddengem_test;"
```

---

## 2. Connection Configuration

Set `DATABASE_URL` in `backend/.env` (never commit `.env`):
```env
DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/hiddengem_dev
TEST_DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/hiddengem_test
```

Connection pooling defaults in `app/core/config.py`:
- `DB_POOL_SIZE=5`
- `DB_MAX_OVERFLOW=10`
- `DB_POOL_TIMEOUT=30`
- `DB_POOL_RECYCLE=1800`
- `pool_pre_ping=True` (detects stale connections automatically)

---

## 3. Alembic Migration Commands

Run all Alembic commands from `backend/` with the virtual environment activated:

```powershell
# Check current migration revision
alembic current

# Generate a new migration after adding/updating ORM models in app/models/
alembic revision --autogenerate -m "describe change"

# Apply all pending migrations
alembic upgrade head

# Rollback one migration
alembic downgrade -1
```

`alembic/env.py` automatically loads `DATABASE_URL` from `app.core.config.get_settings()` and discovers all models imported in `app/models/__init__.py` via `Base.metadata`.
