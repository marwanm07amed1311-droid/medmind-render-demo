from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import exists, false, select, text
from sqlalchemy.orm import Session

from app.core.patient_identity import normalize_phone_digits
from app.models.patient import Patient
from app.models.patient_branch_profile import PatientBranchProfile
from app.models.patient_provider_profile import (
    PatientProviderProfile,
)


class PatientRepository:
    def __init__(
        self,
        session: Session,
    ) -> None:
        self.session = session

    def get_by_national_id_hash(
        self,
        national_id_hash: str,
    ) -> Patient | None:
        statement = select(Patient).where(
            Patient.national_id_hash
            == national_id_hash
        )

        return self.session.scalar(statement)

    def get_active_by_national_id_hash(
        self,
        national_id_hash: str,
    ) -> Patient | None:
        statement = select(Patient).where(
            Patient.national_id_hash
            == national_id_hash,
            Patient.is_active == 1,
        )

        return self.session.scalar(statement)

    def get_provider_profile(
        self,
        *,
        patient_id: UUID,
        provider_id: UUID,
    ) -> PatientProviderProfile | None:
        statement = select(
            PatientProviderProfile
        ).where(
            PatientProviderProfile.patient_id
            == patient_id,
            PatientProviderProfile.provider_id
            == provider_id,
        )

        return self.session.scalar(statement)

    def generate_patient_code(
        self,
        year: int,
    ) -> str:
        statement = text(
            """
            MERGE dbo.patient_number_sequences
            WITH (HOLDLOCK) AS target

            USING (
                SELECT CAST(:year AS INT) AS [year]
            ) AS source

            ON target.[year] = source.[year]

            WHEN MATCHED THEN
                UPDATE SET
                    last_number =
                        target.last_number + 1,
                    updated_at =
                        SYSUTCDATETIME()

            WHEN NOT MATCHED THEN
                INSERT (
                    [year],
                    last_number,
                    updated_at
                )
                VALUES (
                    source.[year],
                    1,
                    SYSUTCDATETIME()
                )

            OUTPUT inserted.last_number;
            """
        )

        number = self.session.execute(
            statement,
            {
                "year": year,
            },
        ).scalar_one()

        return f"{year}{number:03d}"

    def create_patient(
        self,
        *,
        patient_code: str,
        national_id_hash: str,
        national_id_encrypted: bytes,
        national_id_last4: str,
        full_name_ar: str,
        full_name_en: str | None,
        phone: str,
        preferred_language: str,
    ) -> Patient:
        patient = Patient(
            id=uuid4(),
            patient_code=patient_code,
            national_id_hash=national_id_hash,
            national_id_encrypted=(
                national_id_encrypted
            ),
            national_id_last4=(
                national_id_last4
            ),
            full_name_ar=full_name_ar,
            full_name_en=full_name_en,
            date_of_birth=None,
            gender=None,
            phone=phone,
            email=None,
            preferred_language=(
                preferred_language
            ),
            location=None,
            digital_literacy_flag=(
                "phone_only"
            ),
            is_active=True,
        )

        self.session.add(patient)
        self.session.flush()

        return patient

    def create_provider_profile(
        self,
        *,
        patient_id: UUID,
        provider_id: UUID,
        preferred_channel: str,
        consent_status: str = "pending",
        consent_timestamp: datetime | None = None,
    ) -> PatientProviderProfile:
        profile = PatientProviderProfile(
            id=uuid4(),
            patient_id=patient_id,
            provider_id=provider_id,
            medical_record_number=None,
            preferred_channel=(
                preferred_channel
            ),
            consent_status=consent_status,
            consent_timestamp=consent_timestamp,
            is_active=True,
        )

        self.session.add(profile)
        self.session.flush()

        return profile


    def get_active_by_id(
    self,
    patient_id: UUID,
) -> Patient | None:

        statement = (
            select(
                Patient
            )
            .where(
                Patient.id
                == patient_id,

                Patient.is_active
                == 1,
            )
        )

        return self.session.scalar(
            statement
        )


    def search_for_provider(
        self,
        *,
        provider_id: UUID,
        query: str | None,
        limit: int,
        offset: int,
        branch_ids: frozenset[UUID] | None = None,
    ) -> list[Patient]:
        """Active patients registered with this provider, optionally filtered.

        query matches the name (Arabic or English) by substring, the phone
        EXACTLY after digit normalization (WP-0 §2 / NC-4: no substring phone
        search) or the patient code. LIKE wildcards typed by the caller are
        escaped. branch_ids (WP-0 §1 / NC-2), when given, keeps only patients
        registered at one of those branches; an empty set matches nothing.
        """
        statement = (
            select(Patient)
            .join(
                PatientProviderProfile,
                PatientProviderProfile.patient_id == Patient.id,
            )
            .where(
                PatientProviderProfile.provider_id == provider_id,
                PatientProviderProfile.is_active == 1,
                Patient.is_active == 1,
            )
        )

        if query:
            escaped = (
                query.replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
                .replace("[", "\\[")
            )
            pattern = f"%{escaped}%"
            phone = normalize_phone_digits(query)
            statement = statement.where(
                Patient.full_name_ar.like(pattern, escape="\\")
                | Patient.full_name_en.like(pattern, escape="\\")
                | ((Patient.phone == phone) if phone else false())
                | (Patient.patient_code == query)
            )

        if branch_ids is not None:
            statement = statement.where(
                exists().where(
                    PatientBranchProfile.patient_id == Patient.id,
                    PatientBranchProfile.provider_id == provider_id,
                    PatientBranchProfile.branch_id.in_(list(branch_ids) or [None]),
                    PatientBranchProfile.is_active == 1,
                )
            )

        statement = (
            statement.order_by(Patient.full_name_ar, Patient.id)
            .offset(offset)
            .limit(limit)
        )

        return list(self.session.scalars(statement).all())
