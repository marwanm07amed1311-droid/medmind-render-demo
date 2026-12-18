"""Create a minimal working dataset in the local SQLite dev database.

One provider (tenant clinic-001), one provider_admin, one branch, one specialty, one doctor,
one patient with a portal account, and a handful of open slots. Local development only.
"""
import os
import uuid
from datetime import date, datetime, time, timedelta, timezone

os.environ.setdefault("NATIONAL_ID_HASH_KEY", "dev-hash-key-please-change-0123456789abcdef")
os.environ.setdefault("NATIONAL_ID_ENCRYPTION_KEY", "ZGV2LWVuY3J5cHRpb24ta2V5LTMyLWJ5dGVzISE=")

ADMIN_EMAIL = "admin@clinic-001.test"
ADMIN_PASSWORD = "MedMind@2026!"
PATIENT_NATIONAL_ID = "30106180102456"
PATIENT_PASSWORD = "Patient@2026!"


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def seed_all(session):
    from sqlalchemy import select
    from app.core.config import get_settings
    from app.security.field_protection import get_field_protector
    from app.security.passwords import hash_password
    from app.models.auth import UserAccount
    from app.models.identity import ProviderMembership, Role
    from app.models.provider import Provider, Branch, Specialty, Doctor
    from app.models.patient import Patient
    from app.models.identity import PatientAccount
    from app.models.scheduling import DoctorAvailabilitySlot

    settings = get_settings()
    protector = get_field_protector(settings)
    now = _now()

    existing = session.scalar(select(Provider).where(Provider.tenant_key == "clinic-001"))
    if existing:
        return {"status": "already seeded", "provider_id": str(existing.id)}

    provider = Provider(
        id=uuid.uuid4(), tenant_key="clinic-001", name="Clinic 001 (local dev)", slug="clinic-001",
        org_type="clinic", verification_status="verified", default_language="ar",
        timezone="Africa/Cairo", currency_code="EGP", is_active=True, lifecycle_status="active",
        created_at=now, updated_at=now,
    )
    session.add(provider)

    branch = Branch(
        id=uuid.uuid4(), provider_id=provider.id, code="MAIN", name_ar="الفرع الرئيسي",
        name_en="Main Branch", governorate="Cairo", timezone="Africa/Cairo", is_active=True,
        created_at=now, updated_at=now,
    )
    session.add(branch)

    specialty = Specialty(
        id=uuid.uuid4(), provider_id=provider.id, code="DERM", name_ar="الجلدية",
        name_en="Dermatology", is_active=True, created_at=now, updated_at=now,
    )
    session.add(specialty)

    doctor = Doctor(
        id=uuid.uuid4(), provider_id=provider.id, specialty_id=specialty.id,
        full_name_ar="د. سلمى حسن", full_name_en="Dr. Salma Hassan", consultation_fee=450,
        experience_years=14, review_count=0, accepting_new_patients=True,
        verification_status="verified", is_active=True, created_at=now, updated_at=now,
    )
    session.add(doctor)

    for code in ("provider_admin", "doctor", "receptionist", "lab_staff"):
        session.add(Role(id=uuid.uuid4(), code=code, name=code.replace("_", " ").title(),
                         scope="provider", is_system=True, created_at=now))

    user = UserAccount(
        id=uuid.uuid4(), email=ADMIN_EMAIL, password_hash=hash_password(ADMIN_PASSWORD),
        is_active=True, created_at=now, updated_at=now,
    )
    session.add(user)
    session.add(ProviderMembership(
        id=uuid.uuid4(), user_id=user.id, provider_id=provider.id, role="provider_admin",
        doctor_id=doctor.id, is_active=True, created_at=now, updated_at=now,
    ))

    nid_hash = protector.hash_national_id(PATIENT_NATIONAL_ID)
    patient = Patient(
        id=uuid.uuid4(), phone="01000000002", preferred_language="ar", is_active=True,
        created_at=now, updated_at=now, patient_code="P-1002",
        national_id_hash=nid_hash,
        national_id_encrypted=protector.encrypt_national_id(PATIENT_NATIONAL_ID),
        national_id_last4=PATIENT_NATIONAL_ID[-4:],
        full_name_ar="مروان محمد", full_name_en="Marwan Mohamed",
    )
    session.add(patient)
    session.add(PatientAccount(
        id=uuid.uuid4(), patient_id=patient.id, login_identifier_hash=nid_hash,
        password_hash=hash_password(PATIENT_PASSWORD), identity_state="verified",
        identity_verified_at=now, identity_verification_method="seed", failed_login_count=0,
        is_active=True, created_at=now, updated_at=now,
    ))

    tomorrow = date.today() + timedelta(days=1)
    for hour in (9, 10, 11, 16, 17):
        session.add(DoctorAvailabilitySlot(
            id=uuid.uuid4(), provider_id=provider.id, doctor_id=doctor.id, branch_id=branch.id,
            slot_date=tomorrow, start_time=time(hour, 0), end_time=time(hour, 30),
            status="available", is_waitlist_fill=False, created_at=now, updated_at=now,
        ))

    session.commit()
    return {
        "provider": "clinic-001",
        "admin_email": ADMIN_EMAIL,
        "admin_password": ADMIN_PASSWORD,
        "patient_national_id": PATIENT_NATIONAL_ID,
        "patient_password": PATIENT_PASSWORD,
    }
