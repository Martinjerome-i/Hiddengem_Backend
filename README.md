# Hidden Gem Cafe — FastAPI Backend

Modular FastAPI + PostgreSQL + SQLAlchemy 2.x + Alembic backend foundation for Hidden Gem Cafe.

## Requirements
- Python 3.11+ (tested on Python 3.13.1)
- PostgreSQL 15+ (tested with PostgreSQL 17)

## Quick Start (Windows PowerShell)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env with your PostgreSQL DATABASE_URL and SECRET_KEY
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## Quick Start (Linux / macOS)
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## Endpoints
- Root API: `http://127.0.0.1:8000/api/v1/`
- Health (Liveness): `http://127.0.0.1:8000/api/v1/health`
- Readiness (PostgreSQL): `http://127.0.0.1:8000/api/v1/health/ready`
- Swagger Docs: `http://127.0.0.1:8000/docs`
- OpenAPI Schema: `http://127.0.0.1:8000/openapi.json`

## Tests
```powershell
pytest -v
```
