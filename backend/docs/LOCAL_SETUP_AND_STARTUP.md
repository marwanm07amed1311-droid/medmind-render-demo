# Local setup and startup

This guide describes the scripts and files in this repository as they are. Windows/PowerShell is the
team's main environment (`setup.ps1`, `check.ps1`, `run.ps1`); Linux commands are given where they
differ.

## 1. Prerequisites

| Item | Version / note |
|---|---|
| Python | 3.11 (the version in `Dockerfile.backend`). The offline test suite was also run on 3.13.18 |
| SQL Server ODBC driver | **ODBC Driver 18 for SQL Server** (`DB_DRIVER` must match the installed name exactly; `Get-OdbcDriver` lists them) |
| SQL Server | 2016 SP1 or later, compatibility level ≥ 130 (filtered indexes, `CREATE OR ALTER`, `DROP … IF EXISTS`, `THROW`) |
| Dependencies | `requirements.txt` for development (ranges); `requirements-prod.txt` for production (exact pins: FastAPI 0.139.2, SQLAlchemy 2.0.51, Pydantic 2.13.4, pyodbc 5.3.0, Uvicorn 0.51.0, sentence-transformers 5.6.1). **Alembic is pinned only in `requirements.txt` (1.17.2)**; install it on the host that runs migrations |
| Heavy packages | `torch` (`requirements.txt`: `>=2.2,<3.0`; the Dockerfile installs 2.6.0 CPU separately) and `sentence_transformers`, both needed by RAG/AI at startup |
| Optional services | ClamAV `clamd` (for `MALWARE_SCAN_MODE=clamd`), webhook receivers for SMS/WhatsApp/e-mail (for example n8n), Qdrant for RAG (see `INTEGRATION_HANDOFF.md`) |

## 2. Install

```powershell
cd <repo>\01_PROJECT_SOURCE\Backend
.\setup.ps1                     # or: python -m pip install -r requirements.txt ; Copy-Item .env.example .env
```

Linux:

```bash
python3.11 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Then fill in `.env` (placeholders only in the template). Use `docs/ENVIRONMENT_CONFIGURATION.md` as
the reference.

## 3. Database

1. Point `DB_*` at **your own integration or scratch database**. Never point it at `MedMind_Booking_DB`.
2. Apply migrations: `alembic upgrade head`. The head is `o8c0e2a4b6d7`; the chain is linear with 23 revisions.
   - `migrations/env.py` refuses unsafe targets.
   - With `APP_ENV=staging`, `DB_NAME` must be explicit.
3. Run the SQL Server validation first, on a scratch copy, before running migrations on any shared database. See `docs/SQLSERVER_VALIDATION_HANDOVER.md`.

## 4. Start

| What | Command | Notes |
|---|---|---|
| API (development) | `.\run.ps1` → `uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --no-access-log` | Swagger `http://127.0.0.1:8000/docs` |
| API (script) | `python run_backend.py` | Reads `APP_HOST`/`APP_PORT` (defaults 127.0.0.1:8004). Loads `.env` unless `APP_ENV=staging` |
| API (container) | `docker build -f Dockerfile.backend .` | Listens on port 8001, `--no-access-log`; installs msodbcsql18 |
| Worker | `python -m app.workers.run` (or `--once`) | Required for notifications, outbox publishing and stale-job recovery. Same database-target guard as the API |

**Always pass `--no-access-log`.** Uvicorn's access log contains full paths, which can include patient
identifiers.

### Startup behaviour (`app/main.py` lifespan)

1. Database-target guard (`ensure_safe_database_target`) and service-auth mode guard.
2. `.env` loading (skipped in staging).
3. RAG embedding model warm-up, planner and agent clients.
4. Database pool warm-up.

A bad CORS setting stops startup. Shutdown releases the application state; there are no long-running
in-process tasks, because notifications run in the separate worker.

### Health checks

- `GET /health/live`: 200 without touching the database.
- `GET /health` (also `/api/v1/health`): 200 `{"status": "ok", "database": "connected"}` or 503 `{"status": "unavailable", "database": "disconnected"}`.

## 5. Run the tests (offline)

```bash
cd 01_PROJECT_SOURCE/Backend          # the folder must be named Backend
python -I -B -m pytest -p no:cacheprovider tests/clinical_network          # 121 tests, no database
python -I -B -m pytest -p no:cacheprovider -rfE --continue-on-collection-errors --junitxml=full.xml
```

The root `conftest.py` and `tools/test_guard` put the run in offline mode: database drivers and held-out
data are blocked. The full suite therefore reports known environmental failures (offline guard, absent
held-out data, missing ML packages). The 21 Nov baseline is in
`docs/clinical_network/closure_2026-11-21/F_FINAL_TEST_VERIFICATION_REPORT.md`; compare by test id with
`docs/clinical_network/audit_2026-11-21/tools/junit_summary.py old.xml new.xml`.

SQL Server tests (`tests/sqlserver/`) never run offline. See `docs/SQLSERVER_VALIDATION_HANDOVER.md`.

## 6. Regenerate the integration artifacts after route or setting changes

```bash
python -I scripts/docs/generate_full_openapi.py . docs/openapi_full.json
python -I scripts/docs/generate_api_inventory.py docs/openapi_full.json docs/API_ENDPOINT_INVENTORY.md
python -I scripts/docs/generate_env_reference.py . > /tmp/env.md   # paste into ENVIRONMENT_CONFIGURATION.md §3
python -I docs/clinical_network/audit_2026-11-21/tools/gen_openapi.py .   # clinical-network subset
```
