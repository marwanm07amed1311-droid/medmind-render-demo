"""The Front Desk handoff: one refusal for patient work this channel can't prove it may do.

Owner decision Q4: no approved way exists to prove that an AI caller is the patient. A national
ID, a phone number, caller ID, a service token or a flag in a request isn't proof, so AI patient
operations are refused here before any patient record is read.

The answer never says why in a way that shows whether a patient exists, is registered, or has an
inactive registration. It also doesn't promise that the front desk can finish the work inside the
application: registration at the front desk is Stage 2.
"""

from __future__ import annotations

from fastapi import HTTPException, status

FRONT_DESK_HANDOFF_CODE = "FRONT_DESK_HANDOFF_REQUIRED"

REASON_PATIENT_VERIFICATION_REQUIRED = "patient_verification_required"
REASON_PATIENT_DATA_CHANGE = "patient_data_change"

_MESSAGES = {
    REASON_PATIENT_VERIFICATION_REQUIRED: (
        "This request can't be completed through this channel. "
        "Please contact the front desk directly. Nothing was booked, changed or registered."
    ),
    REASON_PATIENT_DATA_CHANGE: (
        "Patient details can't be changed through this channel. "
        "Please contact the front desk directly. Nothing was changed."
    ),
}


def front_desk_handoff(
    reason_category: str = REASON_PATIENT_VERIFICATION_REQUIRED,
) -> HTTPException:
    """Fixed values by design: this is only raised before anything has been written."""
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "code": FRONT_DESK_HANDOFF_CODE,
            "message": _MESSAGES[reason_category],
            "handoff": {
                "required": True,
                "reason_category": reason_category,
                "next_actor": "front_desk",
                "booking_created": False,
                "slot_consumed_or_held": False,
                "registration_created": False,
                "consent_recorded": False,
            },
        },
    )
