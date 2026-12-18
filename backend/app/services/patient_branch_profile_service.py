from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException, status

from app.repositories.patient_branch_profile_repository import (
    PatientBranchProfileRepository,
)


# WP-0 §4 / NC-6, CD-1 Option B: one service-layer code for an inactive branch
# registration, raised by both resolve() and require_active_registration().
# POST /staff/appointments maps it back to the legacy wire code (see
# app/api/routers/staff_appointments.py) so that external contract is unchanged.
INACTIVE_REGISTRATION_CODE = "PATIENT_BRANCH_REGISTRATION_INACTIVE"
LEGACY_INACTIVE_PROFILE_CODE = "BRANCH_PROFILE_INACTIVE"
LEGACY_INACTIVE_PROFILE_MESSAGE = "The patient's branch profile is inactive."


def inactive_registration_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "code": INACTIVE_REGISTRATION_CODE,
            "message": "The patient's registration at the destination branch is inactive.",
        },
    )


@dataclass(frozen=True, slots=True)
class BranchProfileResult:
    profile_id: UUID
    medical_record_number: str
    created: bool


class PatientBranchProfileService:
    def __init__(
        self,
        repository: PatientBranchProfileRepository,
    ) -> None:
        self.repository = repository

    def has_registration(
        self,
        *,
        provider_id: UUID,
        branch_id: UUID,
        patient_id: UUID,
    ) -> bool:
        """Whether a profile exists at this branch, active or not. Creates nothing."""
        return (
            self.repository.get_existing_profile(
                provider_id=provider_id,
                branch_id=branch_id,
                patient_id=patient_id,
            )
            is not None
        )

    def require_active_registration(
        self,
        *,
        provider_id: UUID,
        branch_id: UUID,
        patient_id: UUID,
    ) -> None:
        """OD-8: an active profile must already exist at this branch. This never
        creates a profile, issues an MRN or reactivates anything. The lookup is
        scoped to this provider, so neither answer says anything about another."""
        existing = self.repository.get_existing_profile(
            provider_id=provider_id,
            branch_id=branch_id,
            patient_id=patient_id,
        )

        if existing is not None and not existing["is_active"]:
            raise inactive_registration_error()

        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "PATIENT_NOT_REGISTERED_AT_BRANCH",
                    "message": (
                        "The patient must be registered at the "
                        "destination branch before rescheduling there."
                    ),
                },
            )

    def resolve(
        self,
        *,
        provider_id: UUID,
        branch_id: UUID,
        patient_id: UUID,
        year: int,
    ) -> BranchProfileResult:

        # Existing patient in this branch.
        existing = (
            self.repository
            .get_existing_profile(
                provider_id=provider_id,
                branch_id=branch_id,
                patient_id=patient_id,
            )
        )

        if existing is not None:
            if not existing["is_active"]:
                raise inactive_registration_error()

            return BranchProfileResult(
                profile_id=UUID(
                    str(existing["id"])
                ),
                medical_record_number=str(
                    existing[
                        "medical_record_number"
                    ]
                ),
                created=False,
            )

        # First visit to this branch.
        branch_code = (
            self.repository.get_branch_code(
                provider_id=provider_id,
                branch_id=branch_id,
            )
        )

        if branch_code is None:
            raise HTTPException(
                status_code=(
                    status.HTTP_409_CONFLICT
                ),
                detail={
                    "code": (
                        "BRANCH_MRN_CODE_MISSING"
                    ),
                    "message": (
                        "This branch does not have "
                        "an MRN code."
                    ),
                },
            )

        branch_code = (
            branch_code.strip().upper()
        )

        if (
            len(branch_code) != 3
            or not branch_code.isascii()
            or not branch_code.isalpha()
        ):
            raise HTTPException(
                status_code=(
                    status.HTTP_409_CONFLICT
                ),
                detail={
                    "code": (
                        "INVALID_BRANCH_MRN_CODE"
                    ),
                    "message": (
                        "Branch MRN code must be "
                        "exactly 3 letters."
                    ),
                },
            )

        number = self.repository.next_number(
            provider_id=provider_id,
            branch_id=branch_id,
            year=year,
        )

        if number > 999:
            raise HTTPException(
                status_code=(
                    status.HTTP_409_CONFLICT
                ),
                detail={
                    "code": (
                        "BRANCH_MRN_LIMIT_REACHED"
                    ),
                    "message": (
                        "The branch reached the "
                        "annual MRN limit."
                    ),
                },
            )

        mrn = (
            f"{branch_code}-"
            f"{year:04d}-"
            f"{number:03d}"
        )

        profile_id = (
            self.repository.create_profile(
                provider_id=provider_id,
                branch_id=branch_id,
                patient_id=patient_id,
                medical_record_number=mrn,
            )
        )

        return BranchProfileResult(
            profile_id=profile_id,
            medical_record_number=mrn,
            created=True,
        )