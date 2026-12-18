import re
from uuid import UUID

from fastapi import HTTPException, status

from app.core.patient_identity import (
    PatientIdentityProtector,
)
from app.repositories.patient_repository import (
    PatientRepository,
)
from app.schemas.patient import (
    PatientLookupResult,
)

_DIGIT_TRANSLATION = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹",
    "01234567890123456789",
)

_EGYPTIAN_MOBILE_PATTERN = re.compile(
    r"01[0125]\d{8}\Z"
)


class PatientService:
    def __init__(
        self,
        repository: PatientRepository,
        identity_protector: (
            PatientIdentityProtector
        ),
    ) -> None:
        self.repository = repository
        self.identity_protector = (
            identity_protector
        )

    def lookup(
        self,
        *,
        provider_id: UUID,
        national_id: str,
        language: str,
    ) -> PatientLookupResult | None:
        try:
            national_id_hash = (
                self.identity_protector
                .hash_national_id(national_id)
            )

        except ValueError as exc:
            raise HTTPException(
                status_code=(
                    status
                    .HTTP_422_UNPROCESSABLE_ENTITY
                ),
                detail={
                    "code": "INVALID_NATIONAL_ID",
                    "message": str(exc),
                },
            ) from exc

        patient = (
            self.repository
            .get_active_by_national_id_hash(
                national_id_hash
            )
        )

        if patient is None:
            return None

        provider_profile = (
            self.repository
            .get_provider_profile(
                patient_id=patient.id,
                provider_id=provider_id,
            )
        )

        if (
            provider_profile is None
            or not provider_profile.is_active
        ):
            return None

        display_name = (
            patient.full_name_en
            if (
                language == "en"
                and patient.full_name_en
            )
            else patient.full_name_ar
        )

        return PatientLookupResult(
            patient_id=patient.id,
            patient_code=patient.patient_code,
            display_name=display_name,
            masked_national_id=(
                patient.masked_national_id
            ),
            phone=patient.phone,
        )

    @staticmethod
    def _normalize_name(
        value: str,
    ) -> str:
        normalized = " ".join(
            value.strip().split()
        )

        if len(normalized) < 2:
            raise HTTPException(
                status_code=(
                    status
                    .HTTP_422_UNPROCESSABLE_ENTITY
                ),
                detail={
                    "code": "INVALID_PATIENT_NAME",
                    "message": (
                        "Patient name is too short."
                    ),
                },
            )

        return normalized

    @staticmethod
    def _normalize_phone(
        value: str,
    ) -> str:

        translated = (
            value.strip()
            .translate(
                _DIGIT_TRANSLATION
            )
        )

        normalized = re.sub(
            r"[\s()\-]",
            "",
            translated,
        )

        # International Egyptian format:
        # +201012345678 -> 01012345678
        if normalized.startswith(
            "+20"
        ):
            normalized = (
                "0"
                + normalized[3:]
            )

        # 201012345678 -> 01012345678
        elif normalized.startswith(
            "20"
        ):
            normalized = (
                "0"
                + normalized[2:]
            )

        if not (
            _EGYPTIAN_MOBILE_PATTERN
            .fullmatch(
                normalized
            )
        ):
            raise HTTPException(
                status_code=(
                    status
                    .HTTP_422_UNPROCESSABLE_ENTITY
                ),
                detail={
                    "code":
                        "INVALID_PHONE",

                    "message": (
                        "Egyptian mobile number must contain "
                        "11 digits and start with 010, 011, "
                        "012, or 015."
                    ),
                },
            )

        return normalized


    def list_directory(
        self,
        *,
        provider_id: UUID,
        query: str | None,
        limit: int,
        offset: int,
        branch_ids: frozenset[UUID] | None = None,
    ) -> list[PatientLookupResult]:
        patients = self.repository.search_for_provider(
            provider_id=provider_id,
            query=query,
            limit=limit,
            offset=offset,
            branch_ids=branch_ids,
        )

        return [
            PatientLookupResult(
                patient_id=patient.id,
                patient_code=patient.patient_code,
                display_name=patient.full_name_ar,
                masked_national_id=patient.masked_national_id,
                phone=patient.phone,
            )
            for patient in patients
        ]
