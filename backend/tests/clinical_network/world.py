"""A two-hospital, two-laboratory network on a private in-memory SQLite database.

Real routers, services, the authorization engine and real JWTs; only the
database differs from production (see tests/weekly_sqlite.py). This is offline
evidence only: SQL Server behaviour (locking, triggers, filtered indexes) is
covered by tests/sqlserver/, which needs an authorized scratch database.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.patient_identity import PatientIdentityProtector
from app.integrations.notification_channels import RecordingChannelGateway, set_channel_gateway
from app.models import (
    Branch,
    Doctor,
    EHREncounter,
    Patient,
    PatientProviderProfile,
    Provider,
    ProviderMembership,
    ProviderRelationship,
    Specialty,
    UserAccount,
)
from app.models.identity import UserRoleAssignment
from app.security.passwords import hash_password
from app.security.permissions import clear_permission_cache
from app.security.rbac_catalog import seed_rbac, uid
from app.security.tokens import create_access_token
from tests.weekly_sqlite import make_session_factory

HASH_KEY = "h" * 40
FERNET_KEY = base64.urlsafe_b64encode(b"k" * 32).decode()
MFA_KEY = base64.urlsafe_b64encode(b"m" * 32).decode()


def configure_env(monkeypatch, tmp_path, **extra) -> None:
    values = {
        "JWT_SECRET_KEY": "j" * 48,
        "NATIONAL_ID_HASH_KEY": HASH_KEY,
        "NATIONAL_ID_ENCRYPTION_KEY": FERNET_KEY,
        "MFA_ENCRYPTION_KEY": MFA_KEY,
        "SIGNED_URL_KEY": "s" * 48,
        "INVITATION_DELIVERY_MODE": "response",
        "MEDICAL_STORAGE_DIR": str(tmp_path / "medical"),
        "MALWARE_SCAN_MODE": "disabled",
        "PLATFORM_ADMIN_EMAILS": "root@medmind.test",
    }
    values.update(extra)
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    clear_permission_cache()


def identity() -> PatientIdentityProtector:
    return PatientIdentityProtector(hash_key=HASH_KEY, encryption_key=FERNET_KEY)


@dataclass
class Staff:
    user_id: UUID
    membership_id: UUID
    provider: "Org"
    role: str
    doctor_id: UUID | None = None
    email: str = ""

    @property
    def headers(self) -> dict:
        token = create_access_token(user_id=self.user_id, membership_id=self.membership_id, provider_id=self.provider.id)
        return {"Authorization": f"Bearer {token}", "X-Tenant-ID": self.provider.tenant_key}


@dataclass
class Org:
    id: UUID
    tenant_key: str
    branch_id: UUID
    specialty_id: UUID
    staff: dict = field(default_factory=dict)


class World:
    def __init__(self, monkeypatch, tmp_path, routers=None, **env) -> None:
        configure_env(monkeypatch, tmp_path, **env)
        self.engine, self.factory = make_session_factory()
        # SQLite ignores foreign keys unless asked; the clinical suite enforces them so that the
        # composite tenant/patient foreign keys are exercised, not only declared (audit D-24).
        # StaticPool keeps this single connection for the whole test.
        with self.engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        self.gateway = RecordingChannelGateway()
        set_channel_gateway(self.gateway)
        with self.factory() as session:
            seed_rbac(session)
        self.orgs: dict[str, Org] = {}
        self.client = self._client(routers)

    # ------------------------------------------------------------------ build
    def _client(self, routers) -> TestClient:
        from app.api.clinical_network import clinical_network_routers
        from app.api.routers import auth, patient_access, staff_ehr
        from app.db.session import get_db_session

        app = FastAPI()
        for router in routers or [auth.router, staff_ehr.router, patient_access.directory_router, *clinical_network_routers()]:
            app.include_router(router, prefix="/api/v1")

        def _session():
            session = self.factory()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db_session] = _session
        return TestClient(app)

    def org(self, key: str, org_type: str, *, verified: bool = True, active: bool = True) -> Org:
        with self.factory() as session:
            provider = Provider(
                id=uuid4(), tenant_key=key, name=f"Org {key}", slug=f"slug-{key}", org_type=org_type,
                verification_status="verified" if verified else "pending", default_language="ar", timezone="Africa/Cairo",
                currency_code="EGP", is_active=active, lifecycle_status="active" if (active and verified) else "pending_verification",
            )
            session.add(provider)
            session.flush()
            branch = Branch(id=uuid4(), provider_id=provider.id, code=f"B-{key}", name_ar="فرع", name_en="Main", timezone="Africa/Cairo", is_active=True)
            specialty = Specialty(id=uuid4(), provider_id=provider.id, code="GEN", name_ar="عام", name_en="General", is_active=True)
            session.add_all([branch, specialty])
            session.commit()
            org = Org(id=provider.id, tenant_key=key, branch_id=branch.id, specialty_id=specialty.id)
        self.orgs[key] = org
        return org

    def staff(self, org: Org, name: str, role: str, *, reviewer: bool = False, email: str | None = None) -> Staff:
        email = email or f"{name}.{org.tenant_key}@medmind.test"
        with self.factory() as session:
            doctor_id = None
            if role == "doctor":
                doctor = Doctor(
                    id=uuid4(), provider_id=org.id, specialty_id=org.specialty_id, full_name_ar="د", full_name_en=f"Dr {name}",
                    review_count=0, accepting_new_patients=True, verification_status="verified", is_active=True,
                )
                session.add(doctor)
                session.flush()
                doctor_id = doctor.id
            user = UserAccount(id=uuid4(), email=email, password_hash=hash_password("correct-horse-battery"), is_active=True)
            session.add(user)
            session.flush()
            membership = ProviderMembership(id=uuid4(), user_id=user.id, provider_id=org.id, role=role, doctor_id=doctor_id, is_active=True)
            session.add(membership)
            session.flush()
            if reviewer:
                session.add(
                    UserRoleAssignment(
                        id=uuid4(), user_id=user.id, role_id=uid("role:diagnostic_reviewer"), provider_id=org.id,
                        assigned_by_user_id=user.id,
                    )
                )
            session.commit()
        staff = Staff(user_id=user.id, membership_id=membership.id, provider=org, role=role, doctor_id=doctor_id, email=email)
        org.staff[name] = staff
        return staff

    def patient(self, *orgs: Org, national_id: str | None = None, phone: str = "01012345678", name: str = "مريض") -> SimpleNamespace:
        national_id = national_id or ("2" + str(uuid4().int)[:13])
        protected = identity().protect(national_id)
        with self.factory() as session:
            patient = Patient(
                id=uuid4(), phone=phone, preferred_language="ar", is_active=True, patient_code=f"P-{uuid4().hex[:8]}",
                national_id_hash=protected.hash_value, national_id_encrypted=protected.encrypted_value,
                national_id_last4=protected.last4, full_name_ar=name, full_name_en="Test Patient",
                date_of_birth=datetime(1990, 5, 17).date(), gender="female",
            )
            session.add(patient)
            session.flush()
            for org in orgs:
                session.add(self._profile(patient.id, org.id))
            session.commit()
        return SimpleNamespace(id=patient.id, national_id=national_id, phone=phone)

    @staticmethod
    def _profile(patient_id: UUID, provider_id: UUID) -> PatientProviderProfile:
        return PatientProviderProfile(
            id=uuid4(), patient_id=patient_id, provider_id=provider_id, preferred_channel="web",
            consent_status="granted", consent_timestamp=datetime.now(timezone.utc), is_active=True,
        )

    def encounter(self, org: Org, patient, doctor: Staff) -> UUID:
        with self.factory() as session:
            encounter = EHREncounter(
                id=uuid4(), patient_id=patient.id, provider_id=org.id, doctor_id=doctor.doctor_id, branch_id=org.branch_id,
                encounter_type="outpatient", status="in_progress", started_at=datetime.now(timezone.utc) - timedelta(hours=1),
            )
            session.add(encounter)
            session.commit()
            return encounter.id

    def relate(self, source: Org, target: Org, relationship_type: str = "lab_partner", status: str = "active") -> UUID:
        with self.factory() as session:
            rel = ProviderRelationship(
                id=uuid4(), provider_id=source.id, related_provider_id=target.id, relationship_type=relationship_type,
                status=status, created_by_user_id=uuid4(),
            )
            session.add(rel)
            session.commit()
            return rel.id
