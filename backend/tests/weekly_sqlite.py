"""A real, in-memory SQLite database built from the project's ORM models.

Used by the weekly-plan tests so services run against real SQL (unique
constraints, conditional UPDATEs, joins) with no SQL Server. Only DDL
differs from production: UNIQUEIDENTIFIER becomes CHAR(36), DATETIMEOFFSET
becomes DATETIME and the SQL Server-only column defaults are replaced by
SQLite equivalents on a COPY of the metadata (the real metadata is never
modified, so the other test modules are unaffected).
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import DefaultClause, MetaData, create_engine, event, text
from sqlalchemy.dialects.mssql import DATETIMEOFFSET, UNIQUEIDENTIFIER
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.base import Base
from app.models import (
    Patient,
    PatientProviderProfile,
    Provider,
)


@compiles(UNIQUEIDENTIFIER, "sqlite")
def _uuid_ddl(type_, compiler, **kwargs):
    return "CHAR(36)"


@compiles(DATETIMEOFFSET, "sqlite")
def _dto_ddl(type_, compiler, **kwargs):
    return "DATETIME"


def make_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _sqlite_functions(dbapi_connection, _record):
        # SQL Server's LEN() appears in the models' CHECK constraints.
        dbapi_connection.create_function(
            "sysutcdatetime", 0, lambda: datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")
        )
        dbapi_connection.create_function("len", 1, lambda value: None if value is None else len(value))

    copy = MetaData()
    for table in Base.metadata.tables.values():
        table.to_metadata(copy)

    for table in copy.tables.values():
        for column in table.columns:
            default = str(column.server_default.arg).lower() if column.server_default is not None else ""
            if "newid" in default:
                column.server_default = None
            elif "sysutc" in default or "getutc" in default or "datetimeoffset" in default:
                column.server_default = DefaultClause(text("CURRENT_TIMESTAMP"))

    copy.create_all(engine)
    return engine


def make_session_factory(engine=None):
    engine = engine or make_engine()
    return engine, sessionmaker(bind=engine, expire_on_commit=False, autoflush=True)


def add_provider(session: Session, *, tenant_key="clinic-001", active=True, org_type="clinic",
                 verification="verified", tz="Africa/Cairo") -> Provider:
    provider = Provider(
        id=uuid4(), tenant_key=tenant_key, name=f"Provider {tenant_key}", slug=f"slug-{tenant_key}",
        org_type=org_type, verification_status=verification, default_language="ar",
        timezone=tz, currency_code="EGP", is_active=active,
    )
    session.add(provider)
    session.commit()
    return provider


def add_patient(session: Session, provider: Provider | None, *, phone="01012345678",
                national_id_hash=None, name="مريض تجربة") -> Patient:
    patient = Patient(
        id=uuid4(), phone=phone, preferred_language="ar", is_active=True,
        patient_code=f"P-{uuid4().hex[:8]}", national_id_hash=national_id_hash or (uuid4().hex + uuid4().hex),
        national_id_encrypted=b"x", national_id_last4="4567", full_name_ar=name,
    )
    session.add(patient)
    session.flush()

    if provider is not None:
        session.add(
            PatientProviderProfile(
                id=uuid4(), patient_id=patient.id, provider_id=provider.id,
                preferred_channel="voice", consent_status="granted", consent_timestamp=now_utc(), is_active=True,
            )
        )

    session.commit()
    return patient


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------ HTTP helpers

GATEWAY_TOKEN = "g" * 40
MCP_TOKEN = "m" * 40


def set_service_env(monkeypatch, *tenants: str):
    """voice_gateway (any gateway route) and mcp_server (booking only) credentials."""
    from app.core.config import get_settings

    monkeypatch.setenv(
        "MEDMIND_SERVICE_CREDENTIALS",
        f"voice_gateway={GATEWAY_TOKEN}@{','.join(tenants)};mcp_server={MCP_TOKEN}@{','.join(tenants)}",
    )
    monkeypatch.setenv("JWT_SECRET_KEY", "j" * 48)
    get_settings.cache_clear()


def build_client(session_factory, routers, *, provider, staff=None):
    """The real routers and services over a SQLite session.

    Tenant resolution (X-Tenant-ID) is replaced by `provider`, and
    `staff` replaces the bearer-token check; service-token and role checks
    are the real ones.
    """
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api import dependencies as deps
    from app.db.session import get_db_session

    app = FastAPI()
    for router in routers:
        app.include_router(router, prefix="/api/v1")

    def _session():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = _session
    app.dependency_overrides[deps.get_current_provider] = lambda: provider

    if staff is not None:
        app.dependency_overrides[deps.get_current_staff] = lambda: staff
    else:
        app.dependency_overrides[deps.get_staff_access_service] = lambda: object()

    return TestClient(app)


def staff_context(provider, role="provider_admin"):
    from app.security.staff_context import StaffContext

    return StaffContext(
        user_id=uuid4(), membership_id=uuid4(), provider_id=provider.id, role=role,
        doctor_id=uuid4() if role == "doctor" else None,
    )


def gateway_headers(token=GATEWAY_TOKEN):
    return {"X-MedMind-Service-Token": token}
