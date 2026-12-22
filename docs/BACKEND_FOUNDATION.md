# Backend Foundation — Hidden Gem Cafe

**Phase:** 2 — FastAPI Backend & PostgreSQL Foundation  
**Location:** `backend/` (isolated from static frontend `index.html`, `site/`, and `wp-content/`)

---

## 1. Architecture Overview

The backend is a modular **FastAPI** application using **SQLAlchemy 2.x**, **Alembic**, **Pydantic v2**, and **Uvicorn**.

```
backend/
  alembic/
    versions/
    env.py
    script.py.mako
  app/
    main.py              # FastAPI app factory, lifespan, X-Request-ID middleware
    core/
      config.py          # Pydantic Settings & production validation
      logging.py         # Structured JSON logging with request_id correlation
      security.py        # CORS & TrustedHost middleware
      exceptions.py      # Safe global exception handlers
    db/
      base.py            # SQLAlchemy 2.x DeclarativeBase & naming convention
      session.py         # Pooled engine, SessionLocal, get_db(), check_db_connection()
    api/
      router.py          # Top-level API router
      v1/
        router.py        # /api/v1 router
        health.py        # /, /health, /health/ready
    models/              # ORM models package (ready for Phase 3+)
    schemas/             # Pydantic v2 schemas (health.py)
    services/            # Business logic layer (ready for Phase 3+)
    repositories/        # Data access layer (ready for Phase 3+)
  tests/                 # Pytest suite (config, health, CORS, DB)
  alembic.ini
  requirements.txt
  .env.example
  .gitignore
  README.md
```

---

## 2. Key Design Decisions

1. **Isolated `backend/` Directory:** Keeps all Python code, virtual environments, and dependencies completely separate from the static frontend (`index.html`, `site/`, `wp-content/`).
2. **Application Factory (`create_app`):** Allows clean dependency/settings overrides during automated testing without mutating global state.
3. **Structured Logging & Correlation IDs:** Every request receives an `X-Request-ID` header (or preserves an incoming one) propagated via `contextvars` into JSON log records.
4. **Safe Error Handling:** `HTTPException`, `RequestValidationError`, `SQLAlchemyError`, and unhandled exceptions return uniform JSON error payloads without exposing stack traces, SQL strings, or secrets.
5. **Lifespan Management:** Uses FastAPI's `@asynccontextmanager` `lifespan` to log startup/shutdown and call `dispose_db_engine()` cleanly.
