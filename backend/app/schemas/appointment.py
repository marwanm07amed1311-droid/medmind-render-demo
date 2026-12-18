from datetime import date, datetime, time, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

class AppointmentCreateRequest(BaseModel):
    national_id: str = Field(
        min_length=14,
        max_length=14,
    )

    slot_id: UUID
    service_id: UUID

    channel: Literal[
        "web",
        "mobile",
        "voice",
        "whatsapp",
    ] 

    notes: str | None = Field(
        default=None,
        max_length=2000,
    )

    created_by_type: Literal[
        "patient",
        "ai_agent",
        "staff",
        "system",
    ] = "ai_agent"

    created_by_reference: str | None = Field(
        default=None,
        max_length=100,
    )

class AppointmentCreateResponse(BaseModel):
    appointment_reference: str

    patient_code: str
    patient_name: str

    branch_medical_record_number: str

    doctor_name: str | None = None
    service_name: str | None = None
    specialty_name: str | None = None
    branch_name: str | None = None

    scheduled_date: date
    start_time: time
    end_time: time

    channel: str
    status: str

    notes: str | None = None

    confirmed_at: datetime | None = None

    reschedule_count: int

class AppointmentSearchByNationalIdRequest(
    BaseModel
):
    national_id: str = Field(
        min_length=14,
        max_length=14,
    )

    include_cancelled: bool = False

    future_only: bool = False

    limit: int = Field(
        default=20,
        ge=1,
        le=100,
    )

class AppointmentSearchItem(BaseModel):
    appointment_reference: str

    patient_name: str

    branch_medical_record_number: (
        str | None
    ) = None

    doctor_name: str | None = None
    service_name: str | None = None
    specialty_name: str | None = None
    branch_name: str | None = None

    scheduled_date: date
    start_time: time
    end_time: time

    status: str
    channel: str

    notes: str | None = None

    reschedule_count: int

    cancellation_reason: str | None = None

    confirmed_at: datetime | None = None
    cancelled_at: datetime | None = None

class AppointmentsByNationalIdResponse(BaseModel):
    patient_code: str
    patient_name: str

    count: int

    appointments: list[
        AppointmentSearchItem
    ]        

class AppointmentRead(BaseModel):
    id: UUID
    provider_id: UUID
    appointment_reference: str

    patient_id: UUID
    patient_name: str
    phone: str
    preferred_language: str | None = None

    slot_id: UUID
    doctor_id: UUID | None = None
    branch_id: UUID
    branch_medical_record_number: str | None = None
    doctor_name: str | None = None
    service_name: str | None = None
    specialty_name: str | None = None
    branch_name: str | None = None
    service_id: UUID | None

    scheduled_date: date
    start_time: time
    end_time: time

    channel: str
    status: str
    notes: str | None

    confirmed_at: datetime | None
    created_at: datetime
    updated_at: datetime

    created_by_type: str
    created_by_reference: str | None

    reschedule_count: int

class AppointmentCancelRequest(BaseModel):
    national_id: str = Field(
        min_length=14,
        max_length=14,
    )

    reason: str | None = Field(
        default=None,
        max_length=500,
    )

    changed_by: Literal[
        "patient",
        "ai_agent",
        "staff",
        "system",
    ] = "ai_agent"

    actor_reference: str | None = Field(
        default=None,
        max_length=100,
    )

class AppointmentConfirmRequest(BaseModel):
    national_id: str = Field(
        min_length=14,
        max_length=14,
    )

    changed_by: Literal[
        "patient",
        "ai_agent",
        "staff",
        "system",
    ] = "ai_agent"

    actor_reference: str | None = Field(
        default=None,
        max_length=100,
    )

class AppointmentConfirmResponse(BaseModel):
    appointment_reference: str
    previous_status: str
    status: str

    confirmed_at: datetime | None

class AppointmentCancelResponse(BaseModel):
    appointment_reference: str
    previous_status: str
    status: str

    slot_id: UUID
    slot_status: str

    cancelled_at: datetime
    cancellation_reason: str | None
    # Set only when the cancel request carried a reason code (staff route).
    cancellation_reason_code: str | None = None

class AppointmentRescheduleRequest(BaseModel):
    national_id: str = Field(
        min_length=14,
        max_length=14,
    )

    new_slot_id: UUID

    reason: str | None = Field(
        default=None,
        max_length=500,
    )

    changed_by: Literal[
        "patient",
        "ai_agent",
        "staff",
        "system",
    ] = "ai_agent"

    actor_reference: str | None = Field(
        default=None,
        max_length=100,
    )

class AppointmentLookupRequest(BaseModel):
    national_id: str = Field(
        min_length=14,
        max_length=14,
    )

    appointment_reference: str = Field(
        min_length=5,
        max_length=40,
    )    


class AppointmentLookupResponse(BaseModel):
    appointment_reference: str

    patient_code: str
    patient_name: str

    branch_medical_record_number: (
        str
        | None
    ) = None

    # --------------------------------------------------------
    # Trusted internal IDs
    # --------------------------------------------------------

    doctor_id: UUID | None = None
    branch_id: UUID

    service_id: (
        UUID
        | None
    ) = None

    slot_id: UUID

    # --------------------------------------------------------
    # Display values
    # --------------------------------------------------------

    doctor_name: (
        str
        | None
    ) = None

    specialty_name: (
        str
        | None
    ) = None

    service_name: (
        str
        | None
    ) = None

    branch_name: (
        str
        | None
    ) = None

    # --------------------------------------------------------
    # Schedule
    # --------------------------------------------------------

    scheduled_date: date

    start_time: time

    end_time: time

    # --------------------------------------------------------
    # Appointment status
    # --------------------------------------------------------

    status: str
    channel: str

    notes: (
        str
        | None
    ) = None

    reschedule_count: int

    confirmed_at: (
        datetime
        | None
    ) = None

    cancellation_reason: (
        str
        | None
    ) = None

    cancelled_at: (
        datetime
        | None
    ) = None

class AppointmentRescheduleResponse(BaseModel):
    appointment_reference: str

    previous_status: str
    status: str

    old_slot_id: UUID
    new_slot_id: UUID

    doctor_id: UUID | None = None
    branch_id: UUID
    service_id: UUID | None

    scheduled_date: date
    start_time: time
    end_time: time

    old_slot_status: str
    new_slot_status: str

    reschedule_count: int
    updated_at: datetime   

class AppointmentDetails(AppointmentRead):
    cancellation_reason: str | None = None
    cancelled_at: datetime | None = None


class PatientAppointmentsResponse(BaseModel):
    patient_id: UUID
    count: int
    appointments: list[AppointmentDetails]


# OD-7: what staff must present to book a patient with no profile at this
# provider. A bare patient_id never proves identity, and a booking request never
# implies consent, so every field here is required. repr=False keeps the national
# ID and phone out of any log of this object.
class StaffFirstVisitRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    national_id: str = Field(min_length=14, max_length=14, repr=False)
    phone: str = Field(min_length=1, max_length=30, repr=False)

    consent_granted: Literal[True]
    # Only what this route can vouch for: an authenticated staff member saying
    # the patient agreed in front of them. No patient-facing channel exists to
    # back a claim that consent came from a voice call or an app (S0-03).
    consent_source: Literal["staff"]
    consent_obtained_at: datetime

    @field_validator("consent_obtained_at")
    @classmethod
    def _consent_time_is_real(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("consent_obtained_at needs a time zone.")
        if value > datetime.now(timezone.utc):
            raise ValueError("consent_obtained_at cannot be in the future.")
        return value


# Staff requests. Unknown fields are refused, so a client cannot claim a
# channel or an actor: the route sets those from the staff access token.
class StaffAppointmentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    patient_id: UUID
    slot_id: UUID
    service_id: UUID

    # A walk-in or phone origin goes here: appointments.channel allows neither.
    notes: str | None = Field(
        default=None,
        max_length=2000,
    )

    # Only for a patient with no profile at this provider yet (OD-7).
    first_visit_registration: StaffFirstVisitRegistration | None = None


class StaffAppointmentCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(
        default=None,
        max_length=500,
    )

    # Optional, additive: a code from GET /appointment-cancellation-reasons (active codes only).
    reason_code: str | None = Field(
        default=None,
        min_length=1,
        max_length=40,
    )


class StaffAppointmentRescheduleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_slot_id: UUID

    reason: str | None = Field(
        default=None,
        max_length=500,
    )


# What the route passes to AppointmentService: the request plus the actor.
# Their type is what tells the service the caller is staff.
class StaffBookingCreate(StaffAppointmentCreateRequest):
    channel: Literal["staff"] = "staff"
    created_by_type: Literal["staff"] = "staff"
    created_by_reference: str = Field(max_length=100)


class StaffBookingCancel(StaffAppointmentCancelRequest):
    changed_by: Literal["staff"] = "staff"
    actor_reference: str = Field(max_length=100)


class StaffBookingReschedule(StaffAppointmentRescheduleRequest):
    changed_by: Literal["staff"] = "staff"
    actor_reference: str = Field(max_length=100)
