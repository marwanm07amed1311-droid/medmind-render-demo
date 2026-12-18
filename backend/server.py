"""MedMind API + frontend for a single-container deployment (Render, Docker, or local).

Why this file exists
--------------------
`app/main.py` needs SQL Server (mssql+pyodbc, UNIQUEIDENTIFIER columns, NEWID() defaults) and
imports the MedMind AI stack (langchain, mcp, qdrant, sentence-transformers/torch) at import time.
Neither is available on a free-tier web service.

This entry point assembles the same FastAPI application from the same routers, middleware and
security dependencies, with three differences, all additive:
  * the database is SQLite (sqlite_compat.py renders the mssql column types and drops T-SQL checks),
  * the AI router is not mounted (those endpoints are absent, everything else is unchanged),
  * the built frontend is served from the same origin, with an SPA fallback.

Nothing under app/ is modified.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "agent"))

os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("APP_NAME", "MedMind")
os.environ.setdefault("DB_SERVER", "unused")
os.environ.setdefault("DB_NAME", "medmind")
os.environ.setdefault("DB_DRIVER", "unused")
os.environ.setdefault("DB_TRUSTED_CONNECTION", "true")
os.environ.setdefault("NATIONAL_ID_HASH_KEY", "medmind-demo-hash-key-0123456789abcdef01234567")
os.environ.setdefault("NATIONAL_ID_ENCRYPTION_KEY", "2P-ZI6FJlEw5cBP8dnT8qPt7Fb9o2xhs4LiRjbi1-_o=")
# Demo signing secret. Set JWT_SECRET_KEY in the Render dashboard to keep sessions stable across
# restarts; the fallback below only exists so a first boot works with no configuration.
os.environ.setdefault("JWT_SECRET_KEY", "medmind-demo-jwt-secret-change-me-0123456789abcdef")

DB_PATH = os.environ.get("SQLITE_PATH", os.path.join(HERE, "medmind.db"))
DATABASE_URL = "sqlite+pysqlite:///" + DB_PATH

import app.core.config as cfg  # noqa: E402

cfg.Settings.database_url = property(lambda self: DATABASE_URL)

import sqlite_compat  # noqa: E402

from fastapi import FastAPI  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from app.core.api_baseline import install_api_baseline  # noqa: E402
from app.db.session import settings  # noqa: E402

from app.api.routers import (  # noqa: E402
    admin_catalog, admin_providers, admin_working_hours, appointments, auth, catalog,
    clinical_depth, clinical_orders, compliance, conversations, diagnostic_reports,
    diagnostics, fhir, health, identity_access, operations, ops, outbound_calls,
    patient_access, patient_auth, patient_consents, patient_portal, patients, post_call,
    provider_relationships, public_catalog, search, staff_appointments, staff_ehr,
    staff_patients,
)

ROUTER_MODULES = [
    admin_catalog, admin_providers, admin_working_hours, appointments, auth, catalog,
    clinical_depth, clinical_orders, compliance, conversations, diagnostic_reports,
    diagnostics, identity_access, operations, ops, outbound_calls, patient_access,
    patient_auth, patient_consents, patient_portal, patients, post_call,
    provider_relationships, public_catalog, search, staff_appointments, staff_ehr,
    staff_patients,
]

FRONTEND_DIST = os.environ.get("FRONTEND_DIST", os.path.join(HERE, "frontend_dist"))

app = FastAPI(
    title="MedMind API (SQLite deployment build)",
    version="0.1.0",
    description=(
        "MedMind healthcare platform API on SQLite, without the AI router. "
        "Deployment build: the AI endpoints of the original app are not mounted."
    ),
)

install_api_baseline(app, settings)


@app.on_event("startup")
def prepare_database():
    from app.db.base import Base
    from app.db.session import engine, SessionLocal
    import app.models  # noqa: F401

    sqlite_compat.strip_server_defaults(Base.metadata)
    sqlite_compat.strip_tsql_constraints(Base.metadata)
    Base.metadata.create_all(engine)

    if os.environ.get("SEED_DEMO", "true").lower() != "false":
        from seed_demo import seed_all

        with SessionLocal() as session:
            print("seed:", seed_all(session), flush=True)


app.include_router(health.router)
for module in ROUTER_MODULES:
    module_router = getattr(module, "router", None)
    if module_router is not None:
        app.include_router(module_router, prefix="/api/v1")

from app.api.clinical_network import clinical_network_routers, root_routers  # noqa: E402

for clinical_router in clinical_network_routers():
    app.include_router(clinical_router, prefix="/api/v1")
for root_router in root_routers():
    app.include_router(root_router)

app.add_api_route("/ready", health.readiness, methods=["GET"], include_in_schema=False)


@app.get("/api/v1/deployment/info", include_in_schema=False)
def deployment_info():
    return {
        "mode": "sqlite-demo",
        "database": "sqlite",
        "ai_router": "not mounted",
        "seed_demo": os.environ.get("SEED_DEMO", "true"),
    }


if os.path.isdir(FRONTEND_DIST):
    assets_dir = os.path.join(FRONTEND_DIST, "assets")
    if os.path.isdir(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    index_file = os.path.join(FRONTEND_DIST, "index.html")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        candidate = os.path.join(FRONTEND_DIST, full_path)
        if full_path and os.path.isfile(candidate):
            return FileResponse(candidate)
        if os.path.isfile(index_file):
            return FileResponse(index_file)
        return JSONResponse({"detail": "frontend build not found"}, status_code=404)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), log_level="info")
