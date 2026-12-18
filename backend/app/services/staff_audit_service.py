from collections.abc import Callable
from uuid import (
    UUID,
    uuid4,
)

from app.models.staff_audit_log import (
    StaffAuditLog,
)
from app.repositories.staff_audit_repository import (
    StaffAuditRepository,
)
from app.security.staff_context import (
    StaffContext,
)


ALLOWED_AUDIT_OUTCOMES = frozenset(
    {
        "success",
        "not_found",
        "denied",
        "error",
    }
)


class StaffAuditService:

    def __init__(
        self,
        repository: StaffAuditRepository,
    ) -> None:

        self.repository = repository

    def record(
        self,
        *,
        provider_id: UUID,
        user_id: UUID,
        membership_id: UUID,
        action: str,
        resource_type: str,
        outcome: str,
        patient_id: UUID | None = None,
        resource_id: str | None = None,
    ) -> StaffAuditLog:
        """Write one audit row in its own commit (used after reads)."""

        session = (
            self.repository.session
        )

        try:

            audit_log = self.stage(
                provider_id=provider_id,
                user_id=user_id,
                membership_id=membership_id,
                action=action,
                resource_type=resource_type,
                outcome=outcome,
                patient_id=patient_id,
                resource_id=resource_id,
            )

            session.commit()

            session.refresh(
                audit_log
            )

            return audit_log

        except Exception:

            session.rollback()

            raise

    def stage(
        self,
        *,
        provider_id: UUID,
        user_id: UUID,
        membership_id: UUID,
        action: str,
        resource_type: str,
        outcome: str,
        patient_id: UUID | None = None,
        resource_id: str | None = None,
    ) -> StaffAuditLog:
        """Add one audit row WITHOUT committing.

        For writes: the caller's own commit saves the change and its
        audit row together, so neither can exist without the other.
        """

        if (
            outcome
            not in ALLOWED_AUDIT_OUTCOMES
        ):
            raise ValueError(
                "Unsupported audit outcome."
            )

        normalized_action = (
            action.strip()
        )

        normalized_resource_type = (
            resource_type.strip()
        )

        if not normalized_action:

            raise ValueError(
                "Audit action is required."
            )

        if not normalized_resource_type:

            raise ValueError(
                "Audit resource type "
                "is required."
            )

        audit_log = StaffAuditLog(
            id=uuid4(),
            provider_id=provider_id,
            user_id=user_id,
            membership_id=(
                membership_id
            ),
            patient_id=patient_id,
            action=normalized_action,
            resource_type=(
                normalized_resource_type
            ),
            resource_id=resource_id,
            outcome=outcome,
        )

        self.repository.add(
            audit_log
        )

        return audit_log

    def write_hook(
        self,
        *,
        staff: StaffContext,
        action: str,
        resource_type: str,
    ) -> Callable[[str | None], None]:
        """A callback for a write service: it stages the success audit
        row (with the new resource id) just before that service commits."""

        def stage_success(
            resource_id: str | None,
        ) -> None:

            self.stage(
                provider_id=staff.provider_id,
                user_id=staff.user_id,
                membership_id=staff.membership_id,
                action=action,
                resource_type=resource_type,
                resource_id=resource_id,
                outcome="success",
            )

        return stage_success

    def appointment_write_hook(
        self,
        *,
        staff: StaffContext,
        action: str,
    ) -> Callable[[str, UUID], None]:
        """Like write_hook, for a booking write: only the service knows the
        appointment id and, for a cancel or reschedule, its patient."""

        def stage_success(
            resource_id: str,
            patient_id: UUID,
        ) -> None:

            self.stage(
                provider_id=staff.provider_id,
                user_id=staff.user_id,
                membership_id=staff.membership_id,
                patient_id=patient_id,
                action=action,
                resource_type="appointment",
                resource_id=resource_id,
                outcome="success",
            )

        return stage_success

    def first_visit_registration_hook(
        self,
        *,
        staff: StaffContext,
    ) -> Callable[[UUID, UUID, str], None]:
        """Records who registered a patient at a first booking, and the stated
        source of consent. The branch profile ID ties the row to the patient,
        provider and branch. Staged like the booking's own row, so they commit
        together. Holds no national ID or phone number."""

        def stage_success(
            patient_id: UUID,
            branch_profile_id: UUID,
            consent_source: str,
        ) -> None:

            self.stage(
                provider_id=staff.provider_id,
                user_id=staff.user_id,
                membership_id=staff.membership_id,
                patient_id=patient_id,
                action=f"patient_registration.consent.{consent_source}",
                resource_type="patient_branch_profile",
                resource_id=str(branch_profile_id),
                outcome="success",
            )

        return stage_success

    def patient_write_hook(
        self,
        *,
        staff: StaffContext,
        action: str,
        resource_type: str,
        patient_id: UUID,
    ) -> Callable[[str | None], None]:
        """Like write_hook, for a write about one patient (patient_id is audited)."""

        def stage_success(
            resource_id: str | None,
        ) -> None:

            self.stage(
                provider_id=staff.provider_id,
                user_id=staff.user_id,
                membership_id=staff.membership_id,
                patient_id=patient_id,
                action=action,
                resource_type=resource_type,
                resource_id=resource_id,
                outcome="success",
            )

        return stage_success
