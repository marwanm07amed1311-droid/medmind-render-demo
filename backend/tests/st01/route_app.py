"""Loads the real staff appointment router with no database engine.

Importing the routers normally imports app.db.session, which builds an engine at import, even though it
doesn't connect. This order forbids initializing one, so that module is replaced here by an inert stub
whose only session dependency always refuses. The stub stays for this test process.

Every dependency that would use a session is overridden with a fake. The auth chain and role checks are real.
"""

from __future__ import annotations

import sys
import types

from fastapi import FastAPI


class DatabaseSessionRefused(RuntimeError):
    """A route tried to get a real database session under the ST-01 stub."""


def _install_stub() -> None:
    existing = sys.modules.get("app.db.session")
    if existing is not None:
        if getattr(existing, "st01_stub", False):
            return
        raise RuntimeError("app.db.session was already imported: an engine exists in this process.")

    def get_db_session():
        raise DatabaseSessionRefused("No database session under ST-01.")

    stub = types.ModuleType("app.db.session")
    stub.st01_stub = True
    stub.get_db_session = get_db_session
    sys.modules["app.db.session"] = stub


_install_stub()

from app.api import dependencies as deps  # noqa: E402
from app.api.routers import patient_access, staff_appointments  # noqa: E402


def build_app(*, catalog, access, appointment_service, audit_service, throttle) -> FastAPI:
    app = FastAPI()
    app.include_router(staff_appointments.router, prefix="/api/v1")
    app.dependency_overrides[deps.get_catalog_service] = lambda: catalog
    app.dependency_overrides[deps.get_staff_access_service] = lambda: access
    app.dependency_overrides[deps.get_appointment_service] = lambda: appointment_service
    app.dependency_overrides[deps.get_staff_audit_service] = lambda: audit_service
    app.dependency_overrides[patient_access.get_identity_verify_throttle] = lambda: throttle
    return app
