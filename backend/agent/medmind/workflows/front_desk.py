"""The agent's side of the Front Desk handoff (owner decision Q4).

No approved mechanism exists to prove that an AI caller is the patient, so the workflows stop
before asking for a national ID. The backend refuses these operations as well, so this isn't the
only control: it means callers get a clear answer and aren't asked for data that can't be used.

The workflow code behind this gate is kept for the day a mechanism is approved. Changing that takes
a reviewed code change to the constant below. It's never read from a setting or a request.
"""

from __future__ import annotations

from medmind.state.models import SessionState
from medmind.understanding.types import NLUResult
from medmind.workflows.types import WorkflowResult

AI_PATIENT_IDENTITY_MECHANISM_APPROVED = False

# The backend's handoff code (app/core/front_desk_handoff.py).
FRONT_DESK_HANDOFF_CODE = "FRONT_DESK_HANDOFF_REQUIRED"


def ai_patient_identity_approved() -> bool:
    return AI_PATIENT_IDENTITY_MECHANISM_APPROVED


def front_desk_handoff_result(
    state: SessionState,
) -> WorkflowResult:
    """One answer for every reason, so the caller can't tell whether the patient
    exists anywhere. Nothing was booked, changed, held or registered."""
    state.reset_operation(
        preserve_patient=False,
    )

    return WorkflowResult(
        reply=(
            "I can't complete this request here. "
            "Please contact the front desk directly. "
            "Nothing was booked or changed."
            if state.language == "en"
            else
            "مش هقدر أكمل الطلب ده من هنا. "
            "من فضلك تواصل مع موظف الاستقبال مباشرة. "
            "متعملش أي حجز أو تغيير."
        ),
        response_type="front_desk_handoff",
        data={
            "handoff": {
                "required": True,
                "next_actor": "front_desk",
                "booking_created": False,
                "slot_consumed_or_held": False,
                "registration_created": False,
                "consent_recorded": False,
            },
        },
    )


class FrontDeskHandoffWorkflow:
    """For patient-specific requests that have no workflow of their own,
    such as searching for or looking up a patient's appointments."""

    async def handle(
        self,
        *,
        state: SessionState,
        nlu: NLUResult,
        user_message: str = "",
    ) -> WorkflowResult:
        return front_desk_handoff_result(state)
