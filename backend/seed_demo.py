"""Demo data for the SQLite deployment.

Idempotent: running it twice changes nothing. Creates one provider (tenant clinic-001), one
provider_admin, one branch, one specialty, one doctor, open slots, and one patient with a portal
account plus a short medical history, so every wired screen has something real to show.
"""
import os
import uuid
from datetime import date, datetime, time, timedelta, timezone

ADMIN_EMAIL = os.environ.get("DEMO_ADMIN_EMAIL", "admin@clinic-001.test")
ADMIN_PASSWORD = os.environ.get("DEMO_ADMIN_PASSWORD", "MedMind@2026!")
PATIENT_NATIONAL_ID = os.environ.get("DEMO_PATIENT_NATIONAL_ID", "30106180102456")
PATIENT_PASSWORD = os.environ.get("DEMO_PATIENT_PASSWORD", "Patient@2026!")


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def seed_all(session):
    from sqlalchemy import select
    from app.core.patient_identity import PatientIdentityProtector
    from app.security.passwords import hash_password
    from app.models.auth import ProviderMembership, UserAccount
    from app.models.branch import Branch
    from app.models.doctor import Doctor
    from app.models.identity import PatientAccount, Role
    from app.models.patient import Patient
    from app.models.patient_allergy import PatientAllergy
    from app.models.patient_condition import PatientCondition
    from app.models.patient_medication import PatientMedication
    from app.models.provider import Provider
    from app.models.scheduling import DoctorAvailabilitySlot
    from app.models.specialty import Specialty

    now = _now()
    protector = PatientIdentityProtector(
        hash_key=os.environ["NATIONAL_ID_HASH_KEY"],
        encryption_key=os.environ["NATIONAL_ID_ENCRYPTION_KEY"],
    )

    provider = session.scalar(select(Provider).where(Provider.tenant_key == "clinic-001"))
    if provider is None:
        provider = Provider(
            id=uuid.uuid4(), tenant_key="clinic-001", name="Clinic 001", slug="clinic-001",
            org_type="clinic", verification_status="verified", default_language="ar",
            timezone="Africa/Cairo", currency_code="EGP", is_active=True,
            lifecycle_status="active", created_at=now, updated_at=now,
        )
        session.add(provider)
        session.flush()

    branch = session.scalar(select(Branch).where(Branch.provider_id == provider.id))
    if branch is None:
        branch = Branch(
            id=uuid.uuid4(), provider_id=provider.id, code="MAIN", name_ar="الفرع الرئيسي",
            name_en="Main Branch", address_en="12 Nile St, Cairo", governorate="Cairo",
            timezone="Africa/Cairo", is_active=True, created_at=now, updated_at=now,
        )
        session.add(branch)

    specialty = session.scalar(select(Specialty).where(Specialty.provider_id == provider.id))
    if specialty is None:
        specialty = Specialty(
            id=uuid.uuid4(), provider_id=provider.id, code="DERM", name_ar="الجلدية",
            name_en="Dermatology", is_active=True, created_at=now, updated_at=now,
        )
        session.add(specialty)

    doctor = session.scalar(select(Doctor).where(Doctor.provider_id == provider.id))
    if doctor is None:
        doctor = Doctor(
            id=uuid.uuid4(), provider_id=provider.id, specialty_id=specialty.id,
            full_name_ar="د. سلمى حسن", full_name_en="Dr. Salma Hassan", consultation_fee=450,
            experience_years=14, review_count=0, accepting_new_patients=True,
            verification_status="verified", is_active=True, created_at=now, updated_at=now,
        )
        session.add(doctor)

    for code in ("provider_admin", "doctor", "receptionist", "lab_staff"):
        if session.scalar(select(Role).where(Role.code == code)) is None:
            session.add(Role(id=uuid.uuid4(), code=code, name=code.replace("_", " ").title(),
                             scope="provider", is_system=True, created_at=now))

    admin = session.scalar(select(UserAccount).where(UserAccount.email == ADMIN_EMAIL))
    if admin is None:
        admin = UserAccount(
            id=uuid.uuid4(), email=ADMIN_EMAIL, password_hash=hash_password(ADMIN_PASSWORD),
            is_active=True, created_at=now, updated_at=now,
        )
        session.add(admin)
        session.flush()
    if session.scalar(select(ProviderMembership).where(ProviderMembership.user_id == admin.id)) is None:
        session.add(ProviderMembership(
            id=uuid.uuid4(), user_id=admin.id, provider_id=provider.id, role="provider_admin",
            doctor_id=doctor.id, is_active=True, created_at=now, updated_at=now,
        ))

    protected = protector.protect(PATIENT_NATIONAL_ID)
    nid_hash = protected.hash_value
    patient = session.scalar(select(Patient).where(Patient.national_id_hash == nid_hash))
    if patient is None:
        patient = Patient(
            id=uuid.uuid4(), phone="01000000002", preferred_language="ar", is_active=True,
            date_of_birth=date(1990, 4, 2), gender="male", email="marwan@example.test",
            created_at=now, updated_at=now, patient_code="P-1002", national_id_hash=nid_hash,
            national_id_encrypted=protected.encrypted_value,
            national_id_last4=protected.last4,
            full_name_ar="مروان محمد", full_name_en="Marwan Mohamed",
        )
        session.add(patient)
        session.flush()
    if session.scalar(select(PatientAccount).where(PatientAccount.patient_id == patient.id)) is None:
        session.add(PatientAccount(
            id=uuid.uuid4(), patient_id=patient.id, login_identifier_hash=nid_hash,
            password_hash=hash_password(PATIENT_PASSWORD), identity_state="verified",
            identity_verified_at=now, identity_verification_method="seed", failed_login_count=0,
            is_active=True, created_at=now, updated_at=now,
        ))
        session.add(PatientCondition(
            id=uuid.uuid4(), provider_id=provider.id, patient_id=patient.id,
            condition_name="Atopic Eczema", clinical_status="active",
            created_at=now, updated_at=now,
        ))
        session.add(PatientAllergy(
            id=uuid.uuid4(), provider_id=provider.id, patient_id=patient.id,
            allergen="Penicillin", allergen_type="drug", severity="moderate", status="active",
            created_at=now, updated_at=now,
        ))
        session.add(PatientMedication(
            id=uuid.uuid4(), provider_id=provider.id, patient_id=patient.id,
            medication_name="Cetirizine 10mg", status="active",
            created_at=now, updated_at=now,
        ))

    from app.models.patient_branch_profile import PatientBranchProfile
    from app.models.patient_provider_profile import PatientProviderProfile

    if session.scalar(select(PatientProviderProfile).where(PatientProviderProfile.patient_id == patient.id)) is None:
        session.add(PatientProviderProfile(
            id=uuid.uuid4(), patient_id=patient.id, provider_id=provider.id,
            medical_record_number="MRN-1002", preferred_channel="portal", consent_status="granted",
            consent_timestamp=now, is_active=True, created_at=now, updated_at=now,
        ))
        session.add(PatientBranchProfile(
            id=uuid.uuid4(), provider_id=provider.id, branch_id=branch.id, patient_id=patient.id,
            medical_record_number="MRN-1002", is_active=True, created_at=now, updated_at=now,
        ))

    if session.scalar(select(DoctorAvailabilitySlot).where(DoctorAvailabilitySlot.provider_id == provider.id)) is None:
        day = date.today() + timedelta(days=1)
        for hour in (9, 10, 11, 16, 17):
            session.add(DoctorAvailabilitySlot(
                id=uuid.uuid4(), provider_id=provider.id, doctor_id=doctor.id, branch_id=branch.id,
                slot_date=day, start_time=time(hour, 0), end_time=time(hour, 30),
                status="available", is_waitlist_fill=False, created_at=now, updated_at=now,
            ))

    session.commit()
    return {
        "tenant": "clinic-001",
        "admin_email": ADMIN_EMAIL,
        "admin_password": ADMIN_PASSWORD,
        "patient_national_id": PATIENT_NATIONAL_ID,
        "patient_password": PATIENT_PASSWORD,
    }
