import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy.exc import (
    IntegrityError,
    SQLAlchemyError,
)
from app.models.booking_attempt import BookingAttempt
from app.services.idempotency_service import (
    IdempotencyService,
)
from app.repositories.idempotency_repository import (
    idempotency_repository,
)

from app.core.idempotency_exceptions import (
    IdempotencyConflictError,
    IdempotencyInProgressError,
)
from app.core.front_desk_handoff import front_desk_handoff
from app.core.patient_identity import (
    PatientIdentityProtector,
    identity_throttle_key,
)

from app.repositories.patient_repository import (
    PatientRepository,
)

from app.services.patient_branch_profile_service import (
    PatientBranchProfileService,
)
from app.services.patient_service import (
    PatientService,
)

from app.repositories.appointment_repository import (
    AppointmentRepository,
)
from app.repositories.doctor_eligibility import (
    doctor_verification_enforced,
)
from app.security.staff_context import (
    StaffContext,
)
from app.schemas.appointment import (
    AppointmentCancelRequest,
    AppointmentCancelResponse,
    AppointmentConfirmRequest,
    AppointmentConfirmResponse,
    AppointmentCreateRequest,
    AppointmentCreateResponse,
    AppointmentDetails,
    AppointmentRead,
    AppointmentRescheduleRequest,
    AppointmentRescheduleResponse,
    AppointmentSearchByNationalIdRequest,
    AppointmentSearchItem,
    AppointmentsByNationalIdResponse,
    PatientAppointmentsResponse,
    AppointmentLookupRequest,
    AppointmentLookupResponse,
    StaffBookingCancel,
    StaffBookingCreate,
    StaffBookingReschedule,
)

# Lab bookings use diagnostic services (see AppointmentRepository.lab_slot_service_is_valid).
LAB_SERVICE_TYPE = "diagnostic"
# The column's own default. The staff route has no channel the column allows.
FIRST_VISIT_PREFERRED_CHANNEL = "whatsapp"


class AppointmentService:

    def __init__(
        self,
        repository: AppointmentRepository,
        patient_repository: PatientRepository,
        identity_protector: PatientIdentityProtector,
        branch_profile_service: PatientBranchProfileService,
        idempotency_service: IdempotencyService,
    ) -> None:
        self.repository = repository
        self.patient_repository = patient_repository
        self.identity_protector = identity_protector
        self.branch_profile_service = branch_profile_service
        self.idempotency_service = idempotency_service

    def create_confirmed_booking(
        self,
        *,
        provider_id: UUID,
        provider_timezone: str,
        data: AppointmentCreateRequest | StaffBookingCreate,
        idempotency_key: str | None = None,
        audit: Callable[[str, UUID], None] | None = None,
        registration_audit: Callable[[UUID, UUID, str], None] | None = None,
        identity_throttle: Any = None,
    ) -> AppointmentCreateResponse:
        """``audit`` (staff callers) is called with the appointment and
        patient ids just before the commit, so its row shares the transaction.

        ``registration_audit`` and ``identity_throttle`` come with a staff
        first-visit registration (OD-7). Without them, one is refused.
        """
        session = self.repository.session

        try:
            # Set only once identity is verified. The profile itself is
            # created below, after every booking check has passed.
            registration = None

            if isinstance(data, StaffBookingCreate):
                patient, registration = (
                    self._resolve_staff_booking_patient(
                        provider_id=provider_id,
                        data=data,
                        registration_audit=registration_audit,
                        identity_throttle=identity_throttle,
                    )
                )

            else:
                patient = (
                    self
                    ._resolve_patient_by_national_id(
                        provider_id=provider_id,
                        national_id=(
                            data.national_id
                        ),
                        inactive_profile_is_explicit=True,
                        # Before idempotency and the slot lock, so a handoff
                        # touches nothing (OD-7-A).
                        missing_registration_hands_off=True,
                    )
                )

            patient_id = patient.id


            # =====================================
            # Idempotency
            # =====================================

            idempotency_record = None

            if idempotency_key:

                # Never store/hash the raw national ID
                # as the request identity.
                #
                # Resolve it first, then use the
                # internal patient UUID.
                idempotency_payload = (
                    data.model_dump(
                        mode="json",
                        exclude={
                            "national_id",
                            # Holds a national ID and a phone number.
                            "first_visit_registration",
                        },
                    )
                )

                idempotency_payload[
                    "patient_id"
                ] = str(
                    patient_id
                )

                try:

                    idem = (
                        self.idempotency_service.begin(
                            session,
                            # Use the validated internal
                            # provider scope, not the raw
                            # X-Tenant-ID header.
                            tenant_id=str(
                                provider_id
                            ),
                            operation=(
                                "create_booking"
                            ),
                            idempotency_key=(
                                idempotency_key
                            ),
                            payload=(
                                idempotency_payload
                            ),
                        )
                    )

                except IdempotencyConflictError as exc:

                    raise HTTPException(
                        status_code=(
                            status.HTTP_409_CONFLICT
                        ),
                        detail={
                            "code":
                                "IDEMPOTENCY_CONFLICT",

                            "message":
                                (
                                    "The Idempotency-Key "
                                    "was already used with "
                                    "different booking data."
                                ),
                        },
                    ) from exc

                except IdempotencyInProgressError as exc:

                    raise HTTPException(
                        status_code=(
                            status.HTTP_409_CONFLICT
                        ),
                        detail={
                            "code":
                                "IDEMPOTENCY_IN_PROGRESS",

                            "message":
                                (
                                    "The booking request "
                                    "is already being processed."
                                ),
                        },
                    ) from exc

                except RuntimeError as exc:

                    raise HTTPException(
                        status_code=(
                            status.HTTP_503_SERVICE_UNAVAILABLE
                        ),
                        detail={
                            "code":
                                "IDEMPOTENCY_UNAVAILABLE",

                            "message":
                                (
                                    "The booking request could "
                                    "not be safely processed."
                                ),
                        },
                    ) from exc

                # =================================
                # Replay previous successful result
                # =================================

                if idem.is_replay:
                    cached_response = (
                        AppointmentCreateResponse
                        .model_validate(
                            idem.cached_response
                        )
                    )

                    # sp_getapplock uses LockOwner=Transaction.
                    # Release the replay transaction immediately.
                    session.rollback()

                    return cached_response

                idempotency_record = (
                    idem.record
                )
            

            # The row is locked until commit or rollback.
            slot = self.repository.lock_slot(
                provider_id=provider_id,
                slot_id=data.slot_id,
            )

            if slot is None:
                raise HTTPException(
                    status_code=(
                        status.HTTP_404_NOT_FOUND
                    ),
                    detail={
                        "code": "SLOT_NOT_FOUND",
                        "message": (
                            "The slot was not found "
                            "for this provider."
                        ),
                    },
                )

            if slot["status"] != "available":
                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": "SLOT_UNAVAILABLE",
                        "message": (
                            "The selected slot is "
                            "no longer available."
                        ),
                    },
                )

            provider_now = datetime.now(
                ZoneInfo(provider_timezone)
            )

            slot_start = datetime.combine(
                slot["slot_date"],
                slot["start_time"],
                tzinfo=ZoneInfo(
                    provider_timezone
                ),
            )

            if slot_start <= provider_now:
                raise HTTPException(
                    status_code=(
                        status
                        .HTTP_422_UNPROCESSABLE_ENTITY
                    ),
                    detail={
                        "code": "PAST_SLOT",
                        "message": (
                            "A past slot cannot "
                            "be booked."
                        ),
                    },
                )

            # NULL doctor = branch-level lab slot.
            doctor_id = (
                UUID(str(slot["doctor_id"]))
                if slot["doctor_id"] is not None
                else None
            )

            branch_id = UUID(
                str(slot["branch_id"])
            )

            if doctor_id is None:
                self._ensure_lab_slot_service(
                    provider_id=provider_id,
                    branch_id=branch_id,
                    service_id=data.service_id,
                )

            elif not (
                self.repository
                .doctor_branch_is_valid(
                    provider_id=provider_id,
                    doctor_id=doctor_id,
                    branch_id=branch_id,
                )
            ):
                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": (
                            "DOCTOR_BRANCH_MISMATCH"
                        ),
                        "message": (
                            "The slot doctor is not "
                            "active at this branch."
                        ),
                    },
                )

            if doctor_id is not None:
                self._ensure_doctor_bookable(
                    provider_id=provider_id,
                    doctor_id=doctor_id,
                )

            if doctor_id is not None and not (
                self.repository
                .doctor_service_is_valid(
                    provider_id=provider_id,
                    doctor_id=doctor_id,
                    service_id=data.service_id,
                )
            ):
                raise HTTPException(
                    status_code=(
                        status
                        .HTTP_422_UNPROCESSABLE_ENTITY
                    ),
                    detail={
                        "code": (
                            "DOCTOR_SERVICE_MISMATCH"
                        ),
                        "message": (
                            "The selected doctor does "
                            "not provide this service."
                        ),
                    },
                )

            # Owner decision Q12: without a registration at this branch, a non-staff
            # booking hands off, and never opens a branch record or MRN. Staff bookings
            # are unchanged. The HTTP route hands off before this (Q4); this stays as
            # the rule for when an identity mechanism is approved.
            if not isinstance(
                data,
                StaffBookingCreate,
            ) and not (
                self.branch_profile_service.has_registration(
                    provider_id=provider_id,
                    branch_id=branch_id,
                    patient_id=patient_id,
                )
            ):
                raise front_desk_handoff()

            # Every booking check has passed, so nothing is created for a
            # booking that was going to be refused. All of it is in the
            # booking's transaction, and rolls back with it.
            profile_registered = False

            if registration is not None:
                profile_registered = (
                    self._register_at_provider(
                        provider_id=provider_id,
                        patient_id=patient_id,
                        registration=registration,
                    )
                )

            branch_profile = (
                self.branch_profile_service
                .resolve(
                    provider_id=provider_id,
                    branch_id=branch_id,
                    patient_id=patient_id,
                    year=provider_now.year,
                )
            )

            if profile_registered:
                registration_audit(
                    patient_id,
                    branch_profile.profile_id,
                    registration.consent_source,
                )

            appointment_id = uuid4()

            appointment_reference = (
                self._generate_reference(
                    provider_timezone
                )
            )

            patient_name = (
                patient.full_name_ar
                or patient.full_name_en
            )
            self.repository.insert_appointment(
                appointment_id=appointment_id,
                provider_id=provider_id,
                appointment_reference=(
                    appointment_reference
                ),

                patient_id=patient_id,
                patient_name=patient.full_name_ar,
                phone=patient.phone,

                slot_id=data.slot_id,
                doctor_id=doctor_id,
                branch_id=branch_id,
                service_id=data.service_id,

                scheduled_date=(
                    slot["slot_date"]
                ),
                start_time=(
                    slot["start_time"]
                ),
                end_time=(
                    slot["end_time"]
                ),

                channel=data.channel,
                notes=data.notes,

                created_by_type=(
                    data.created_by_type
                ),
                created_by_reference=(
                    data.created_by_reference
                ),
            )

            slot_updated = (
                self.repository.mark_slot_booked(
                    provider_id=provider_id,
                    slot_id=data.slot_id,
                )
            )

            if not slot_updated:
                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": "SLOT_UNAVAILABLE",
                        "message": (
                            "The selected slot became "
                            "unavailable."
                        ),
                    },
                )

            self.repository.insert_status_history(
                provider_id=provider_id,
                appointment_id=appointment_id,
                slot_id=data.slot_id,
                changed_by=(
                    data.created_by_type
                ),
                actor_reference=(
                    data.created_by_reference
                ),
            )

            appointment = (
                self.repository
                .get_appointment_by_id(
                    appointment_id
                )
            )

            if appointment is None:
                raise RuntimeError(
                    "Appointment was inserted but "
                    "could not be read."
                )

            appointment[
                "branch_medical_record_number"
            ] = (
                branch_profile.medical_record_number
            )

            

            response = AppointmentCreateResponse(
                appointment_reference=(
                    appointment[
                        "appointment_reference"
                    ]
                ),
                patient_code=(
                    patient.patient_code
                ),
                patient_name=(
                    patient.full_name_ar
                ),
                branch_medical_record_number=(
                    branch_profile
                    .medical_record_number
                ),
                scheduled_date=(
                    appointment[
                        "scheduled_date"
                    ]
                ),
                start_time=(
                    appointment[
                        "start_time"
                    ]
                ),
                end_time=(
                    appointment[
                        "end_time"
                    ]
                ),
                channel=(
                    appointment["channel"]
                ),
                status=(
                    appointment["status"]
                ),
                notes=(
                    appointment["notes"]
                ),
                confirmed_at=(
                    appointment[
                        "confirmed_at"
                    ]
                ),
                reschedule_count=(
                    appointment[
                        "reschedule_count"
                    ]
                ),
                doctor_name=(
                    appointment.get(
                        "doctor_name"
                    )
                ),

                service_name=(
                    appointment.get(
                        "service_name"
                    )
                ),

                specialty_name=(
                    appointment.get(
                        "specialty_name"
                    )
                ),

                branch_name=(
                    appointment.get(
                        "branch_name"
                    )
                ),
            )

            if audit is not None:
                audit(str(appointment_id), patient_id)

            if idempotency_record is not None:

                idempotency_repository.mark_completed(
                    idempotency_record,
                    response=(
                        response.model_dump(
                            mode="json"
                        )
                    ),
                )

            # =====================================
            # ONE atomic commit
            # =====================================

            session.commit()

            return response




        except HTTPException:
            session.rollback()
            raise

        except IntegrityError as exc:
            session.rollback()

            raise HTTPException(
                status_code=(
                    status.HTTP_409_CONFLICT
                ),
                detail={
                    "code": "BOOKING_CONFLICT",
                    "message": (
                        "The booking conflicted with "
                        "another active booking."
                    ),
                },
            ) from exc

        except SQLAlchemyError:
            session.rollback()
            raise

        except Exception:
            session.rollback()
            raise


    def _require_active_cancellation_reason(self, code: str) -> None:
        """422 unless the code is an active row of appointment_cancellation_reasons."""
        from sqlalchemy import select

        from app.models.clinical_depth import AppointmentCancellationReason

        found = self.repository.session.scalar(
            select(AppointmentCancellationReason.id).where(
                AppointmentCancellationReason.code == code,
                AppointmentCancellationReason.is_active == True,  # noqa: E712
            )
        )
        if found is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "code": "INVALID_CANCELLATION_REASON",
                    "message": "Use an active code from GET /api/v1/appointment-cancellation-reasons.",
                },
            )

    def cancel_booking(
    self,
    *,
    provider_id: UUID,
    appointment_reference: str,
    data: AppointmentCancelRequest | StaffBookingCancel,
    idempotency_key: str | None = None,
    audit: Callable[[str, UUID], None] | None = None,
) -> AppointmentCancelResponse:

        session = self.repository.session

        try:
            # =====================================
            # 1. Resolve patient securely
            #    (staff are authorized by tenant and
            #    role, and don't prove the patient)
            # =====================================

            patient = (
                None
                if isinstance(data, StaffBookingCancel)
                else self
                ._resolve_patient_by_national_id(
                    provider_id=provider_id,
                    national_id=data.national_id,
                )
            )

            normalized_reference = (
                appointment_reference
                .strip()
                .upper()
            )

            # =====================================
            # 2. Idempotency
            # =====================================

            idempotency_record = None

            if idempotency_key:

                # Do NOT include raw national ID
                # inside the idempotency payload.
                idempotency_payload = (
                    data.model_dump(
                        mode="json",
                        exclude={
                            "national_id",
                        },
                    )
                )

                # Use internal patient UUID instead.
                if patient is not None:
                    idempotency_payload[
                        "patient_id"
                    ] = str(
                        patient.id
                    )

                # Reference is part of the operation.
                idempotency_payload[
                    "appointment_reference"
                ] = normalized_reference

                try:
                    idem = (
                        self.idempotency_service.begin(
                            session,
                            tenant_id=str(
                                provider_id
                            ),
                            operation=(
                                "cancel_booking"
                            ),
                            idempotency_key=(
                                idempotency_key
                            ),
                            payload=(
                                idempotency_payload
                            ),
                        )
                    )

                except (
                    IdempotencyConflictError
                ) as exc:

                    raise HTTPException(
                        status_code=(
                            status.HTTP_409_CONFLICT
                        ),
                        detail={
                            "code": (
                                "IDEMPOTENCY_CONFLICT"
                            ),
                            "message": (
                                "The Idempotency-Key "
                                "was already used with "
                                "different cancellation "
                                "data."
                            ),
                        },
                    ) from exc

                except (
                    IdempotencyInProgressError
                ) as exc:

                    raise HTTPException(
                        status_code=(
                            status.HTTP_409_CONFLICT
                        ),
                        detail={
                            "code": (
                                "IDEMPOTENCY_IN_PROGRESS"
                            ),
                            "message": (
                                "The cancellation "
                                "request is already "
                                "being processed."
                            ),
                        },
                    ) from exc

                except RuntimeError as exc:

                    raise HTTPException(
                        status_code=(
                            status
                            .HTTP_503_SERVICE_UNAVAILABLE
                        ),
                        detail={
                            "code": (
                                "IDEMPOTENCY_UNAVAILABLE"
                            ),
                            "message": (
                                "The cancellation "
                                "could not be safely "
                                "processed."
                            ),
                        },
                    ) from exc

                # =================================
                # Replay previous successful result
                # =================================

                if idem.is_replay:

                    cached_response = (
                        AppointmentCancelResponse
                        .model_validate(
                            idem.cached_response
                        )
                    )

                    # Releases SQL Server
                    # transaction-scoped applock
                    # immediately.
                    session.rollback()

                    return cached_response

                idempotency_record = (
                    idem.record
                )

            # =====================================
            # 3. Lock appointment
            # =====================================

            appointment = (
                self.repository
                .lock_appointment_by_reference(
                    provider_id=provider_id,
                    appointment_reference=normalized_reference,
                )
            )

            if appointment is None:

                raise HTTPException(
                    status_code=(
                        status.HTTP_404_NOT_FOUND
                    ),
                    detail={
                        "code": (
                            "APPOINTMENT_NOT_FOUND"
                        ),
                        "message": (
                            "The appointment was not "
                            "found for this provider."
                        ),
                    },
                )

            # =====================================
            # 4. Verify appointment belongs
            #    to this patient
            # =====================================

            if patient is not None:
                self._verify_appointment_patient(
                    appointment=appointment,
                    patient_id=patient.id,
                )

            previous_status = str(
                appointment["status"]
            )

            # =====================================
            # 5. Validate cancellation state
            # =====================================

            if previous_status == "cancelled":

                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": (
                            "APPOINTMENT_ALREADY_CANCELLED"
                        ),
                        "message": (
                            "The appointment is "
                            "already cancelled."
                        ),
                    },
                )

            if previous_status not in {
                "pending",
                "confirmed",
            }:

                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": (
                            "APPOINTMENT_NOT_CANCELLABLE"
                        ),
                        "message": (
                            "The appointment cannot "
                            "be cancelled in its "
                            "current status."
                        ),
                    },
                )

            appointment_id = UUID(
                str(
                    appointment["id"]
                )
            )

            slot_id = UUID(
                str(
                    appointment["slot_id"]
                )
            )

            # Optional coded reason (staff route only; additive, closure 2026-11-21).
            reason_code = getattr(data, "reason_code", None)
            if reason_code is not None:
                self._require_active_cancellation_reason(reason_code)

            # =====================================
            # 6. Cancel appointment
            # =====================================

            appointment_updated = (
                self.repository
                .mark_appointment_cancelled(
                    provider_id=provider_id,
                    appointment_id=(
                        appointment_id
                    ),
                    reason=data.reason,
                    # Passed only when given, so repositories without the
                    # parameter (test doubles) keep working unchanged.
                    **({"reason_code": reason_code} if reason_code is not None else {}),
                )
            )

            if not appointment_updated:

                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": (
                            "CANCELLATION_CONFLICT"
                        ),
                        "message": (
                            "The appointment status "
                            "changed during "
                            "cancellation."
                        ),
                    },
                )

            # =====================================
            # 7. Release appointment slot
            # =====================================

            slot_released = (
                self.repository
                .release_slot(
                    provider_id=provider_id,
                    slot_id=slot_id,
                )
            )

            if not slot_released:

                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": (
                            "SLOT_RELEASE_CONFLICT"
                        ),
                        "message": (
                            "The appointment was not "
                            "cancelled because its "
                            "slot could not be "
                            "released."
                        ),
                    },
                )

            # =====================================
            # 8. Save cancellation history
            # =====================================

            self.repository.insert_cancellation_history(
                provider_id=provider_id,
                appointment_id=appointment_id,
                slot_id=slot_id,
                previous_status=previous_status,
                changed_by=data.changed_by,
                actor_reference=(
                    data.actor_reference
                ),
                reason=data.reason,
            )

            # =====================================
            # 9. Read final result
            # =====================================

            result = (
                self.repository
                .get_cancellation_result(
                    provider_id=provider_id,
                    appointment_id=(
                        appointment_id
                    ),
                )
            )

            if result is None:

                raise RuntimeError(
                    "Cancellation succeeded but "
                    "the appointment could not "
                    "be read."
                )

            # =====================================
            # 10. Build response BEFORE commit
            # =====================================

            response = (
                AppointmentCancelResponse(
                    appointment_reference=(
                        result[
                            "appointment_reference"
                        ]
                    ),
                    previous_status=(
                        previous_status
                    ),
                    status=(
                        result["status"]
                    ),
                    slot_id=UUID(
                        str(
                            result["slot_id"]
                        )
                    ),
                    slot_status=(
                        result[
                            "slot_status"
                        ]
                    ),
                    cancelled_at=(
                        result[
                            "cancelled_at"
                        ]
                    ),
                    cancellation_reason=(
                        result[
                            "cancellation_reason"
                        ]
                    ),
                    cancellation_reason_code=reason_code,
                )
            )

            if audit is not None:
                audit(
                    str(appointment_id),
                    UUID(str(appointment["patient_id"])),
                )

            # =====================================
            # 11. Save idempotency result
            #     BEFORE commit
            # =====================================

            if idempotency_record is not None:

                idempotency_repository.mark_completed(
                    idempotency_record,
                    response=(
                        response.model_dump(
                            mode="json"
                        )
                    ),
                )

            # =====================================
            # 12. ONE atomic commit
            # =====================================

            session.commit()

            return response

        # =========================================
        # Error handling
        # =========================================

        except HTTPException:

            session.rollback()

            raise

        except IntegrityError as exc:

            session.rollback()

            raise HTTPException(
                status_code=(
                    status.HTTP_409_CONFLICT
                ),
                detail={
                    "code": (
                        "CANCELLATION_CONFLICT"
                    ),
                    "message": (
                        "The cancellation "
                        "conflicted with another "
                        "operation."
                    ),
                },
            ) from exc

        except SQLAlchemyError:

            session.rollback()

            raise

        except Exception:

            session.rollback()

            raise

    def confirm_booking(
        self,
        *,
        provider_id: UUID,
        appointment_reference: str,
        data: AppointmentConfirmRequest,
        audit: Callable[[str | None], None] | None = None,
    ) -> AppointmentConfirmResponse:
        """pending -> confirmed for the verified patient.

        Naturally idempotent: confirming an already-confirmed
        appointment changes nothing and returns its current state.

        ``audit`` (staff callers) is called with the appointment id
        just before the commit, so its row shares the transaction.
        """

        session = self.repository.session

        try:
            patient = (
                self
                ._resolve_patient_by_national_id(
                    provider_id=provider_id,
                    national_id=data.national_id,
                )
            )

            appointment = (
                self.repository
                .lock_appointment_by_reference(
                    provider_id=provider_id,
                    appointment_reference=(
                        appointment_reference
                        .strip()
                        .upper()
                    ),
                )
            )

            if appointment is None:

                raise HTTPException(
                    status_code=(
                        status.HTTP_404_NOT_FOUND
                    ),
                    detail={
                        "code": (
                            "APPOINTMENT_NOT_FOUND"
                        ),
                        "message": (
                            "The appointment was not "
                            "found for this provider."
                        ),
                    },
                )

            self._verify_appointment_patient(
                appointment=appointment,
                patient_id=patient.id,
            )

            previous_status = str(
                appointment["status"]
            )

            if previous_status not in {
                "pending",
                "confirmed",
            }:

                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": (
                            "APPOINTMENT_NOT_CONFIRMABLE"
                        ),
                        "message": (
                            "The appointment cannot "
                            "be confirmed in its "
                            "current status."
                        ),
                    },
                )

            appointment_id = UUID(
                str(
                    appointment["id"]
                )
            )

            if previous_status == "pending":

                confirmed = (
                    self.repository
                    .mark_appointment_confirmed(
                        provider_id=provider_id,
                        appointment_id=(
                            appointment_id
                        ),
                    )
                )

                if not confirmed:

                    raise HTTPException(
                        status_code=(
                            status.HTTP_409_CONFLICT
                        ),
                        detail={
                            "code": (
                                "CONFIRMATION_CONFLICT"
                            ),
                            "message": (
                                "The appointment status "
                                "changed during "
                                "confirmation."
                            ),
                        },
                    )

                self.repository.insert_confirmation_history(
                    provider_id=provider_id,
                    appointment_id=appointment_id,
                    slot_id=UUID(
                        str(
                            appointment["slot_id"]
                        )
                    ),
                    changed_by=data.changed_by,
                    actor_reference=(
                        data.actor_reference
                    ),
                )

            result = (
                self.repository
                .get_confirmation_result(
                    provider_id=provider_id,
                    appointment_id=appointment_id,
                )
            )

            if result is None:

                raise RuntimeError(
                    "Confirmation succeeded but "
                    "the appointment could not "
                    "be read."
                )

            response = AppointmentConfirmResponse(
                appointment_reference=(
                    result[
                        "appointment_reference"
                    ]
                ),
                previous_status=previous_status,
                status=result["status"],
                confirmed_at=(
                    result["confirmed_at"]
                ),
            )

            if audit is not None:
                audit(str(appointment_id))

            session.commit()

            return response

        except HTTPException:

            session.rollback()

            raise

        except IntegrityError as exc:

            session.rollback()

            raise HTTPException(
                status_code=(
                    status.HTTP_409_CONFLICT
                ),
                detail={
                    "code": (
                        "CONFIRMATION_CONFLICT"
                    ),
                    "message": (
                        "The confirmation "
                        "conflicted with another "
                        "operation."
                    ),
                },
            ) from exc

        except Exception:

            session.rollback()

            raise

    def reschedule_booking(
    self,
    *,
    provider_id: UUID,
    provider_timezone: str,
    appointment_reference: str,
    data: AppointmentRescheduleRequest | StaffBookingReschedule,
    idempotency_key: str | None = None,
    audit: Callable[[str, UUID], None] | None = None,
) -> AppointmentRescheduleResponse:
        session = self.repository.session

        try:
            # Staff don't prove the patient. Their target patient is
            # the appointment's, checked once it is locked below.
            patient = (
                None
                if isinstance(data, StaffBookingReschedule)
                else self
                ._resolve_patient_by_national_id(
                    provider_id=provider_id,
                    national_id=data.national_id,
                    inactive_profile_is_explicit=True,
                )
            )

            normalized_reference = (
                appointment_reference
                .strip()
                .upper()
            )

            idempotency_record = None

            if idempotency_key:

                idempotency_payload = (
                    data.model_dump(
                        mode="json",
                        exclude={
                            "national_id",
                        },
                    )
                )

                # Never use the raw national ID
                # as part of idempotency identity.
                if patient is not None:
                    idempotency_payload[
                        "patient_id"
                    ] = str(patient.id)

                idempotency_payload[
                    "appointment_reference"
                ] = normalized_reference

                try:
                    idem = (
                        self.idempotency_service.begin(
                            session,
                            tenant_id=str(provider_id),
                            operation="reschedule_booking",
                            idempotency_key=idempotency_key,
                            payload=idempotency_payload,
                        )
                    )

                except IdempotencyConflictError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail={
                            "code": "IDEMPOTENCY_CONFLICT",
                            "message": (
                                "The Idempotency-Key was already "
                                "used with different reschedule data."
                            ),
                        },
                    ) from exc

                except IdempotencyInProgressError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail={
                            "code": "IDEMPOTENCY_IN_PROGRESS",
                            "message": (
                                "The reschedule request is already "
                                "being processed."
                            ),
                        },
                    ) from exc

                except RuntimeError as exc:
                    raise HTTPException(
                        status_code=(
                            status.HTTP_503_SERVICE_UNAVAILABLE
                        ),
                        detail={
                            "code": "IDEMPOTENCY_UNAVAILABLE",
                            "message": (
                                "The reschedule request could "
                                "not be safely processed."
                            ),
                        },
                    ) from exc

                if idem.is_replay:
                    cached_response = (
                        AppointmentRescheduleResponse
                        .model_validate(
                            idem.cached_response
                        )
                    )

                    # sp_getapplock uses LockOwner=Transaction.
                    # Release the replay transaction immediately.
                    session.rollback()

                    return cached_response

                idempotency_record = idem.record
            # 1. Lock the appointment.
            appointment = (
                self.repository
                .lock_appointment_by_reference(
                    provider_id=provider_id,
                    appointment_reference=normalized_reference,
                )
            )

            if appointment is None:
                raise HTTPException(
                    status_code=(
                        status.HTTP_404_NOT_FOUND
                    ),
                    detail={
                        "code": (
                            "APPOINTMENT_NOT_FOUND"
                        ),
                        "message": (
                            "The appointment was not "
                            "found for this provider."
                        ),
                    },
                )

            if patient is None:
                self._resolve_patient_by_id(
                    provider_id=provider_id,
                    patient_id=UUID(
                        str(appointment["patient_id"])
                    ),
                )

            else:
                self._verify_appointment_patient(
                    appointment=appointment,
                    patient_id=patient.id,
                )

            previous_status = str(
                appointment["status"]
            )

            if previous_status == "cancelled":
                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": (
                            "CANCELLED_APPOINTMENT"
                        ),
                        "message": (
                            "A cancelled appointment "
                            "cannot be rescheduled."
                        ),
                    },
                )

            if previous_status not in {
                "pending",
                "confirmed",
            }:
                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": (
                            "APPOINTMENT_NOT_"
                            "RESCHEDULABLE"
                        ),
                        "message": (
                            "The appointment cannot "
                            "be rescheduled in its "
                            "current status."
                        ),
                    },
                )

            appointment_id = UUID(
                str(appointment["id"])
            )

            old_slot_id = UUID(
                str(appointment["slot_id"])
            )

            if data.new_slot_id == old_slot_id:
                raise HTTPException(
                    status_code=(
                        status
                        .HTTP_422_UNPROCESSABLE_ENTITY
                    ),
                    detail={
                        "code": "SAME_SLOT",
                        "message": (
                            "The new slot must be "
                            "different from the "
                            "current slot."
                        ),
                    },
                )

            service_id_value = appointment[
                "service_id"
            ]

            if service_id_value is None:
                raise HTTPException(
                    status_code=(
                        status
                        .HTTP_422_UNPROCESSABLE_ENTITY
                    ),
                    detail={
                        "code": (
                            "APPOINTMENT_SERVICE_MISSING"
                        ),
                        "message": (
                            "The appointment has no "
                            "service to validate."
                        ),
                    },
                )

            service_id = UUID(
                str(service_id_value)
            )

            # 2. Lock the new slot.
            new_slot = self.repository.lock_slot(
                provider_id=provider_id,
                slot_id=data.new_slot_id,
            )

            if new_slot is None:
                raise HTTPException(
                    status_code=(
                        status.HTTP_404_NOT_FOUND
                    ),
                    detail={
                        "code": "NEW_SLOT_NOT_FOUND",
                        "message": (
                            "The new slot was not "
                            "found for this provider."
                        ),
                    },
                )

            # OD-8: moving to another branch needs prior registration there.
            # Shared by every channel. Runs before any write, and creates nothing.
            if UUID(str(new_slot["branch_id"])) != UUID(
                str(appointment["branch_id"])
            ):
                self.branch_profile_service.require_active_registration(
                    provider_id=provider_id,
                    branch_id=UUID(str(new_slot["branch_id"])),
                    patient_id=UUID(str(appointment["patient_id"])),
                )

            if new_slot["status"] != "available":
                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": (
                            "NEW_SLOT_UNAVAILABLE"
                        ),
                        "message": (
                            "The selected new slot "
                            "is no longer available."
                        ),
                    },
                )

            provider_zone = ZoneInfo(
                provider_timezone
            )

            new_slot_start = datetime.combine(
                new_slot["slot_date"],
                new_slot["start_time"],
                tzinfo=provider_zone,
            )

            if new_slot_start <= datetime.now(
                provider_zone
            ):
                raise HTTPException(
                    status_code=(
                        status
                        .HTTP_422_UNPROCESSABLE_ENTITY
                    ),
                    detail={
                        "code": "PAST_NEW_SLOT",
                        "message": (
                            "The new slot must be "
                            "in the future."
                        ),
                    },
                )

            # NULL doctor = branch-level lab slot.
            new_doctor_id = (
                UUID(str(new_slot["doctor_id"]))
                if new_slot["doctor_id"] is not None
                else None
            )

            new_branch_id = UUID(
                str(new_slot["branch_id"])
            )

            # 3. Validate doctor and branch
            # (lab slot: branch + diagnostic service).
            if new_doctor_id is None:
                self._ensure_lab_slot_service(
                    provider_id=provider_id,
                    branch_id=new_branch_id,
                    service_id=service_id,
                )

            doctor_branch_valid = (
                new_doctor_id is None
                or self.repository
                .doctor_branch_is_valid(
                    provider_id=provider_id,
                    doctor_id=new_doctor_id,
                    branch_id=new_branch_id,
                )
            )

            if not doctor_branch_valid:
                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": (
                            "DOCTOR_BRANCH_MISMATCH"
                        ),
                        "message": (
                            "The new slot doctor is "
                            "not active at its branch."
                        ),
                    },
                )

            if new_doctor_id is not None:
                self._ensure_doctor_bookable(
                    provider_id=provider_id,
                    doctor_id=new_doctor_id,
                )

            # 4. Validate existing service
            # against the new doctor.
            doctor_service_valid = (
                new_doctor_id is None
                or self.repository
                .doctor_service_is_valid(
                    provider_id=provider_id,
                    doctor_id=new_doctor_id,
                    service_id=service_id,
                )
            )

            if not doctor_service_valid:
                raise HTTPException(
                    status_code=(
                        status
                        .HTTP_422_UNPROCESSABLE_ENTITY
                    ),
                    detail={
                        "code": (
                            "DOCTOR_SERVICE_MISMATCH"
                        ),
                        "message": (
                            "The new slot doctor does "
                            "not provide the current "
                            "appointment service."
                        ),
                    },
                )

            # 5. Release the old slot.
            old_slot_released = (
                self.repository.release_slot(
                    provider_id=provider_id,
                    slot_id=old_slot_id,
                )
            )

            if not old_slot_released:
                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": (
                            "OLD_SLOT_RELEASE_CONFLICT"
                        ),
                        "message": (
                            "The current slot could "
                            "not be released."
                        ),
                    },
                )

            # 6. Mark new slot as booked.
            new_slot_booked = (
                self.repository.mark_slot_booked(
                    provider_id=provider_id,
                    slot_id=data.new_slot_id,
                )
            )

            if not new_slot_booked:
                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": (
                            "NEW_SLOT_UNAVAILABLE"
                        ),
                        "message": (
                            "The new slot became "
                            "unavailable."
                        ),
                    },
                )

            # 7. Update the existing appointment.
            appointment_updated = (
                self.repository
                .update_appointment_for_reschedule(
                    provider_id=provider_id,
                    appointment_id=(
                        appointment_id
                    ),
                    old_slot_id=old_slot_id,
                    new_slot_id=(
                        data.new_slot_id
                    ),
                    doctor_id=new_doctor_id,
                    branch_id=new_branch_id,
                    scheduled_date=(
                        new_slot["slot_date"]
                    ),
                    start_time=(
                        new_slot["start_time"]
                    ),
                    end_time=(
                        new_slot["end_time"]
                    ),
                )
            )

            if not appointment_updated:
                raise HTTPException(
                    status_code=(
                        status.HTTP_409_CONFLICT
                    ),
                    detail={
                        "code": (
                            "RESCHEDULE_UPDATE_CONFLICT"
                        ),
                        "message": (
                            "The appointment changed "
                            "during rescheduling."
                        ),
                    },
                )

            # 8. Save the audit history.
            self.repository.insert_reschedule_history(
                provider_id=provider_id,
                appointment_id=appointment_id,
                old_slot_id=old_slot_id,
                new_slot_id=data.new_slot_id,
                previous_status=previous_status,
                changed_by=data.changed_by,
                actor_reference=(
                    data.actor_reference
                ),
                reason=data.reason,
            )

            result = (
                self.repository
                .get_reschedule_result(
                    provider_id=provider_id,
                    appointment_id=(
                        appointment_id
                    ),
                    old_slot_id=old_slot_id,
                )
            )

            if result is None:
                raise RuntimeError(
                    "Reschedule succeeded but "
                    "the result could not be read."
                )

            # 9. All changes are committed together.
            response = AppointmentRescheduleResponse(
                appointment_reference=(
                    result["appointment_reference"]
                ),
                previous_status=previous_status,
                status=result["status"],
                old_slot_id=old_slot_id,
                new_slot_id=UUID(
                    str(result["new_slot_id"])
                ),
                doctor_id=(
                    UUID(str(result["doctor_id"]))
                    if result["doctor_id"]
                    else None
                ),
                branch_id=UUID(
                    str(result["branch_id"])
                ),
                service_id=(
                    UUID(
                        str(result["service_id"])
                    )
                    if result["service_id"]
                    else None
                ),
                scheduled_date=(
                    result["scheduled_date"]
                ),
                start_time=(
                    result["start_time"]
                ),
                end_time=result["end_time"],
                old_slot_status=(
                    result["old_slot_status"]
                ),
                new_slot_status=(
                    result["new_slot_status"]
                ),
                reschedule_count=(
                    result["reschedule_count"]
                ),
                updated_at=result["updated_at"],
            )

            if audit is not None:
                audit(
                    str(appointment_id),
                    UUID(str(appointment["patient_id"])),
                )

            if idempotency_record is not None:
                idempotency_repository.mark_completed(
                    idempotency_record,
                    response=(
                        response.model_dump(
                            mode="json"
                        )
                    ),
                )

            # Appointment changes, slot changes, history,
            # and the idempotency receipt commit atomically.
            session.commit()

            return response
                
        except HTTPException:
            session.rollback()
            raise

        except IntegrityError as exc:
            session.rollback()

            raise HTTPException(
                status_code=(
                    status.HTTP_409_CONFLICT
                ),
                detail={
                    "code": (
                        "RESCHEDULE_CONFLICT"
                    ),
                    "message": (
                        "The reschedule conflicted "
                        "with another operation."
                    ),
                },
            ) from exc

        except SQLAlchemyError:
            session.rollback()
            raise

        except Exception:
            session.rollback()
            raise

    def record_booking_attempt(
        self,
        *,
        provider_id: UUID,
        channel: str | None,
        outcome: str,
        error_code: str | None = None,
    ) -> None:
        """Count one create-booking attempt for GET /analytics/booking-success.

        Best effort and PHI-free: a problem here is logged and never changes
        the result the caller gets.
        """
        session = self.repository.session

        try:
            session.add(
                BookingAttempt(
                    id=uuid4(),
                    provider_id=provider_id,
                    channel=channel,
                    outcome=outcome,
                    error_code=(error_code or None) and error_code[:100],
                )
            )
            session.commit()

        except Exception:
            session.rollback()
            logging.getLogger("uvicorn.error").warning(
                "booking_attempt_record_failed"
            )

    def _ensure_doctor_bookable(
        self,
        *,
        provider_id: UUID,
        doctor_id: UUID,
    ) -> None:
        """
        Once DOCTOR_VERIFICATION_ENFORCED is on, only a verified doctor can
        be booked or rescheduled onto, whatever the catalog showed (direct
        API and MCP calls included). Runs before any write.
        """

        if not doctor_verification_enforced():
            return

        if not self.repository.doctor_is_verified(
            provider_id=provider_id,
            doctor_id=doctor_id,
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "DOCTOR_NOT_BOOKABLE",
                    "message": (
                        "This doctor cannot be booked yet."
                    ),
                },
            )

    def _ensure_lab_slot_service(
        self,
        *,
        provider_id: UUID,
        branch_id: UUID,
        service_id: UUID,
    ) -> None:
        """
        A slot without a doctor is a branch-level lab slot. It is
        bookable only by a diagnostic lab, for one of its own active
        diagnostic tests, at an active branch. Clinics and hospitals
        therefore can never book a doctor-less slot.
        """
        if not (
            self.repository
            .lab_slot_service_is_valid(
                provider_id=provider_id,
                branch_id=branch_id,
                service_id=service_id,
            )
        ):
            raise HTTPException(
                status_code=(
                    status
                    .HTTP_422_UNPROCESSABLE_ENTITY
                ),
                detail={
                    "code": (
                        "LAB_SLOT_SERVICE_MISMATCH"
                    ),
                    "message": (
                        "This slot has no doctor. It can "
                        "only be booked for an active lab "
                        "test of this diagnostic lab."
                    ),
                },
            )

    @staticmethod
    def _generate_reference(
        provider_timezone: str,
    ) -> str:
        local_now = datetime.now(
            ZoneInfo(provider_timezone)
        )

        random_part = (
            uuid4().hex[:8].upper()
        )

        return (
            f"APT-"
            f"{local_now:%y%m%d}-"
            f"{random_part}"
        )


    def get_booking_by_reference(
        self,
        *,
        provider_id: UUID,
        appointment_reference: str,
    ) -> AppointmentDetails:
        normalized_reference = (
            appointment_reference
            .strip()
            .upper()
        )

        appointment = (
            self.repository
            .get_appointment_by_reference(
                provider_id=provider_id,
                appointment_reference=(
                    normalized_reference
                ),
            )
        )

        if appointment is None:
            raise HTTPException(
                status_code=(
                    status.HTTP_404_NOT_FOUND
                ),
                detail={
                    "code": "APPOINTMENT_NOT_FOUND",
                    "message": (
                        "The appointment was not "
                        "found for this provider."
                    ),
                },
            )

        return AppointmentDetails(
            **appointment
        )

    # ========================================================
    # STAFF READS (role / doctor / lab scope enforced here)
    # ========================================================

    def _staff_read_scope(
        self,
        staff: StaffContext,
    ) -> dict[str, Any]:
        """Repository filters for one staff member's appointment reads.

        provider_admin: the whole provider.
        receptionist: the whole provider, or only the assigned branches (WP-0 §1 / NC-2;
        STAFF_BRANCH_SCOPE_MODE decides for unassigned staff, see branch_scope.py).
        doctor: only appointments assigned to their doctor identity.
        lab_staff: only appointments for lab (diagnostic) services, and the same branch rule.
        """
        from app.security.branch_scope import staff_branch_scope

        branch_scope: dict[str, Any] = {}
        if staff.role in ("receptionist", "lab_staff"):
            branches = staff_branch_scope(getattr(self.repository, "session", None), staff)
            if branches is not None:
                # Passed only when restricting, so callers without branch support are unchanged.
                branch_scope = {"scope_branch_ids": branches}
        if staff.role == "provider_admin":
            return {}
        if staff.role == "receptionist":
            return branch_scope
        if staff.role == "doctor" and staff.doctor_id is not None:
            return {"scope_doctor_id": staff.doctor_id}
        if staff.role == "lab_staff":
            return {"scope_service_type": LAB_SERVICE_TYPE, **branch_scope}
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "STAFF_PERMISSION_DENIED",
                "message": (
                    "This staff role is not allowed "
                    "to read appointments."
                ),
            },
        )

    def get_booking_by_reference_for_staff(
        self,
        *,
        staff: StaffContext,
        appointment_reference: str,
    ) -> AppointmentDetails:
        scope = self._staff_read_scope(staff)
        appointment = (
            self.repository
            .get_appointment_by_reference(
                provider_id=staff.provider_id,
                appointment_reference=(
                    appointment_reference
                    .strip()
                    .upper()
                ),
                **scope,
            )
        )
        if appointment is None:
            # Out-of-scope appointments are reported exactly like missing ones.
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "code": "APPOINTMENT_NOT_FOUND",
                    "message": (
                        "The appointment was not "
                        "found for this provider."
                    ),
                },
            )
        return AppointmentDetails(**appointment)

    def list_patient_bookings_for_staff(
        self,
        *,
        staff: StaffContext,
        patient_id: UUID,
        include_cancelled: bool,
        limit: int,
    ) -> PatientAppointmentsResponse:
        scope = self._staff_read_scope(staff)
        patient = (
            self.repository
            .get_patient_for_provider(
                provider_id=staff.provider_id,
                patient_id=patient_id,
            )
        )
        if patient is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "code": (
                        "PATIENT_NOT_FOUND_FOR_PROVIDER"
                    ),
                    "message": (
                        "The active patient or "
                        "provider profile was not found."
                    ),
                },
            )
        rows = (
            self.repository
            .list_appointments_by_patient(
                provider_id=staff.provider_id,
                patient_id=patient_id,
                include_cancelled=include_cancelled,
                limit=limit,
                **scope,
            )
        )
        appointments = [
            AppointmentDetails(**row)
            for row in rows
        ]
        return PatientAppointmentsResponse(
            patient_id=patient_id,
            count=len(appointments),
            appointments=appointments,
        )

    def list_patient_bookings(
        self,
        *,
        provider_id: UUID,
        patient_id: UUID,
        include_cancelled: bool,
        limit: int,
    ) -> PatientAppointmentsResponse:
        patient = (
            self.repository
            .get_patient_for_provider(
                provider_id=provider_id,
                patient_id=patient_id,
            )
        )

        if patient is None:
            raise HTTPException(
                status_code=(
                    status.HTTP_404_NOT_FOUND
                ),
                detail={
                    "code": (
                        "PATIENT_NOT_FOUND_FOR_PROVIDER"
                    ),
                    "message": (
                        "The active patient or "
                        "provider profile was not found."
                    ),
                },
            )

        rows = (
            self.repository
            .list_appointments_by_patient(
                provider_id=provider_id,
                patient_id=patient_id,
                include_cancelled=(
                    include_cancelled
                ),
                limit=limit,
            )
        )

        appointments = [
            AppointmentDetails(**row)
            for row in rows
        ]

        return PatientAppointmentsResponse(
            patient_id=patient_id,
            count=len(appointments),
            appointments=appointments,
        )        

    def _resolve_patient_by_national_id(
        self,
        *,
        provider_id: UUID,
        national_id: str,
        inactive_profile_is_explicit: bool = False,
        missing_registration_hands_off: bool = False,
    ):
        try:
            national_id_hash = (
                self.identity_protector
                .hash_national_id(
                    national_id
                )
            )

        except ValueError as exc:
            raise HTTPException(
                status_code=(
                    status
                    .HTTP_422_UNPROCESSABLE_ENTITY
                ),
                detail={
                    "code": (
                        "INVALID_NATIONAL_ID"
                    ),
                    "message": str(exc),
                },
            ) from exc

        patient = (
            self.patient_repository
            .get_active_by_national_id_hash(
                national_id_hash
            )
        )

        provider_profile = (
            self.patient_repository
            .get_provider_profile(
                patient_id=patient.id,
                provider_id=provider_id,
            )
            if patient is not None
            else None
        )

        if (
            inactive_profile_is_explicit
            and provider_profile is not None
            and not provider_profile.is_active
        ):
            self._refuse_inactive_provider_profile()

        # An unknown patient and one registered only elsewhere get one
        # answer, so this can't show that someone is a patient elsewhere.
        if (
            provider_profile is None
            or not provider_profile.is_active
        ):
            if missing_registration_hands_off:
                raise front_desk_handoff()

            self._refuse_unknown_patient()

        return patient

    def _resolve_patient_by_id(
        self,
        *,
        provider_id: UUID,
        patient_id: UUID,
    ):
        """An active patient with an active profile at this provider.

        Another provider's patient is reported exactly like a missing one.
        """
        patient = (
            self.patient_repository
            .get_active_by_id(
                patient_id
            )
        )

        provider_profile = (
            self.patient_repository
            .get_provider_profile(
                patient_id=patient_id,
                provider_id=provider_id,
            )
            if patient is not None
            else None
        )

        if (
            provider_profile is not None
            and not provider_profile.is_active
        ):
            self._refuse_inactive_provider_profile()

        if provider_profile is None:
            self._refuse_unknown_patient()

        return patient

    @staticmethod
    def _refuse_unknown_patient() -> None:
        """The same answer for an unknown patient, another provider's patient,
        and failed identity checks, so none of them can be told apart."""
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "PATIENT_NOT_FOUND_FOR_PROVIDER",
                "message": (
                    "The active patient or "
                    "provider profile was not found."
                ),
            },
        )

    @staticmethod
    def _refuse_inactive_provider_profile() -> None:
        """R3: never reactivated, replaced or given a new MRN here."""
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "PROVIDER_PROFILE_INACTIVE",
                "message": (
                    "This patient's registration with this provider is "
                    "inactive. Registration reactivation is required."
                ),
            },
        )

    def _resolve_staff_booking_patient(
        self,
        *,
        provider_id: UUID,
        data: StaffBookingCreate,
        registration_audit: Callable[[UUID, UUID, str], None] | None,
        identity_throttle: Any,
    ):
        """(patient, registration to apply or None). A bare patient_id never
        reaches a patient with no profile here (OD-7, R1)."""
        registration = data.first_visit_registration

        patient = self.patient_repository.get_active_by_id(data.patient_id)

        provider_profile = (
            self.patient_repository.get_provider_profile(
                patient_id=data.patient_id,
                provider_id=provider_id,
            )
            if patient is not None
            else None
        )

        if provider_profile is not None:
            if not provider_profile.is_active:
                self._refuse_inactive_provider_profile()

            return patient, None

        if registration is None:
            self._refuse_unknown_patient()

        if registration_audit is None or identity_throttle is None:
            raise RuntimeError("First-visit registration needs its audit and throttle.")

        self._verify_first_visit_identity(
            provider_id=provider_id,
            patient=patient,
            registration=registration,
            identity_throttle=identity_throttle,
        )

        return patient, registration

    def _verify_first_visit_identity(
        self,
        *,
        provider_id: UUID,
        patient: Any,
        registration: Any,
        identity_throttle: Any,
    ) -> None:
        """The same rule as /patient-identity/verify: national ID and phone must
        both match, and failures are throttled, so this can't be used for guessing."""
        try:
            national_id_hash = self.identity_protector.hash_national_id(registration.national_id)
            # The raw national ID is never kept as the throttle key.
            key = identity_throttle_key(provider_id, registration.national_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "code": "INVALID_NATIONAL_ID",
                    "message": "The national ID format is not valid.",
                },
            ) from exc

        retry_after = identity_throttle.retry_after(key)
        if retry_after is not None:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={
                    "code": "IDENTITY_VERIFY_THROTTLED",
                    "message": "Too many failed identity checks. Try again later.",
                },
                headers={"Retry-After": str(retry_after)},
            )

        identified = self.patient_repository.get_active_by_national_id_hash(national_id_hash)

        verified = False
        if patient is not None and identified is not None and identified.id == patient.id:
            try:
                verified = (
                    PatientService._normalize_phone(registration.phone)
                    == PatientService._normalize_phone(identified.phone)
                )
            except HTTPException:
                verified = False

        if not verified:
            identity_throttle.register_failure(key)
            self._refuse_unknown_patient()

        identity_throttle.reset(key)

    def _register_at_provider(
        self,
        *,
        provider_id: UUID,
        patient_id: UUID,
        registration: Any,
    ) -> bool:
        """True if a provider profile was created. Looks again first: another
        booking may have registered this patient since the first check."""
        existing = self.patient_repository.get_provider_profile(
            patient_id=patient_id,
            provider_id=provider_id,
        )

        if existing is not None:
            if not existing.is_active:
                self._refuse_inactive_provider_profile()

            return False

        try:
            self.patient_repository.create_provider_profile(
                patient_id=patient_id,
                provider_id=provider_id,
                preferred_channel=FIRST_VISIT_PREFERRED_CHANNEL,
                consent_status="granted",
                consent_timestamp=registration.consent_obtained_at,
            )
        except IntegrityError as exc:
            # UQ_patient_provider_profiles_patient_provider, in the models.
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "PROFILE_CREATE_CONFLICT",
                    "message": "Provider profile could not be created.",
                },
            ) from exc

        return True

    def search_bookings_by_national_id(
        self,
        *,
        provider_id: UUID,
        provider_timezone: str,
        data: AppointmentSearchByNationalIdRequest,
    ) -> AppointmentsByNationalIdResponse:

        patient = (
            self
            ._resolve_patient_by_national_id(
                provider_id=provider_id,
                national_id=data.national_id,
            )
        )

        cutoff_date = None
        cutoff_time = None

        if data.future_only:
            local_now = datetime.now(
                ZoneInfo(provider_timezone)
            )

            cutoff_date = local_now.date()

            cutoff_time = (
                local_now
                .time()
                .replace(tzinfo=None)
            )

        rows = (
            self.repository
            .list_appointments_by_patient(
                provider_id=provider_id,
                patient_id=patient.id,
                include_cancelled=(
                    data.include_cancelled
                ),
                limit=data.limit,
                future_only=data.future_only,
                cutoff_date=cutoff_date,
                cutoff_time=cutoff_time,
            )
        )

        appointments = [
            AppointmentSearchItem(
                appointment_reference=(
                    row[
                        "appointment_reference"
                    ]
                ),
                patient_name=(
                    row["patient_name"]
                ),
                branch_medical_record_number=(
                    row.get(
                        "branch_medical_record_number"
                    )
                ),
                scheduled_date=(
                    row["scheduled_date"]
                ),
                start_time=(
                    row["start_time"]
                ),
                end_time=(
                    row["end_time"]
                ),
                status=row["status"],
                channel=row["channel"],
                notes=row["notes"],
                reschedule_count=(
                    row["reschedule_count"]
                ),
                cancellation_reason=(
                    row[
                        "cancellation_reason"
                    ]
                ),
                confirmed_at=(
                    row["confirmed_at"]
                ),
                cancelled_at=(
                    row["cancelled_at"]
                ),

                doctor_name=row.get(
                    "doctor_name"
                ),

                service_name=row.get(
                    "service_name"
                ),

                specialty_name=row.get(
                    "specialty_name"
                ),

                branch_name=row.get(
                    "branch_name"
                ),
            )
            for row in rows
        ]

        return AppointmentsByNationalIdResponse(
            patient_code=(
                patient.patient_code
            ),
            patient_name=(
                patient.full_name_ar
            ),
            count=len(appointments),
            appointments=appointments,
            
        )


    def _verify_appointment_patient(
        self,
        *,
        appointment: dict,
        patient_id: UUID,
    ) -> None:
        appointment_patient_id = UUID(
            str(
                appointment[
                    "patient_id"
                ]
            )
        )

        if appointment_patient_id != patient_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "code": "APPOINTMENT_NOT_FOUND",
                    "message": (
                        "No appointment was found "
                        "for this patient."
                    ),
                },
            )  

    def lookup_booking_for_patient(
    self,
    *,
    provider_id: UUID,
    data: AppointmentLookupRequest,
) -> AppointmentLookupResponse:

        patient = (
            self
            ._resolve_patient_by_national_id(
                provider_id=provider_id,
                national_id=data.national_id,
            )
        )

        reference = (
            data.appointment_reference
            .strip()
            .upper()
        )

        appointment = (
            self.repository
            .get_appointment_by_reference(
                provider_id=provider_id,
                appointment_reference=reference,
            )
        )

        if appointment is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "code": "APPOINTMENT_NOT_FOUND",
                    "message": (
                        "No appointment was found "
                        "for this patient."
                    ),
                },
            )

        self._verify_appointment_patient(
            appointment=appointment,
            patient_id=patient.id,
        )

        return AppointmentLookupResponse(
            appointment_reference=(
                appointment[
                    "appointment_reference"
                ]
            ),

            patient_code=(
                patient.patient_code
            ),

            patient_name=(
                appointment[
                    "patient_name"
                ]
            ),

            branch_medical_record_number=(
                appointment.get(
                    "branch_medical_record_number"
                )
            ),

            # ----------------------------------------------------
            # Trusted internal IDs
            # ----------------------------------------------------

            doctor_id=(
                appointment[
                    "doctor_id"
                ]
            ),

            branch_id=(
                appointment[
                    "branch_id"
                ]
            ),

            service_id=(
                appointment.get(
                    "service_id"
                )
            ),

            slot_id=(
                appointment[
                    "slot_id"
                ]
            ),

            # ----------------------------------------------------
            # Display values
            # ----------------------------------------------------

            doctor_name=(
                appointment.get(
                    "doctor_name"
                )
            ),

            specialty_name=(
                appointment.get(
                    "specialty_name"
                )
            ),

            service_name=(
                appointment.get(
                    "service_name"
                )
            ),

            branch_name=(
                appointment.get(
                    "branch_name"
                )
            ),

            scheduled_date=(
                appointment[
                    "scheduled_date"
                ]
            ),

            start_time=(
                appointment[
                    "start_time"
                ]
            ),

            end_time=(
                appointment[
                    "end_time"
                ]
            ),

            status=(
                appointment[
                    "status"
                ]
            ),

            channel=(
                appointment[
                    "channel"
                ]
            ),

            notes=(
                appointment[
                    "notes"
                ]
            ),

            reschedule_count=(
                appointment[
                    "reschedule_count"
                ]
            ),

            confirmed_at=(
                appointment[
                    "confirmed_at"
                ]
            ),

            cancellation_reason=(
                appointment[
                    "cancellation_reason"
                ]
            ),

            cancelled_at=(
                appointment[
                    "cancelled_at"
                ]
            ),
        )