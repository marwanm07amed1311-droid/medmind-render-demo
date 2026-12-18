"""Central authorization for the legacy diagnostic result writes (audit D-33, closure 2026-11-21).

POST /diagnostics/pathology-results and /diagnostics/radiology-results persist AI-extracted
results into the record of the patient an attachment is bound to. Before, only the role and the
tenant were checked. The production adapters now call this authorizer right after resolving the
tenant-scoped attachment, before anything is written:

- unbound attachment (no patient): nothing patient-level to authorize; unchanged behaviour;
- bound attachment: AuthorizationEngine.require(staff, patient, REPORT, purpose) — lab staff of
  the provider pass (own provider, WP-0 §1); a doctor needs a care relationship; other providers'
  attachments never resolve (tenant-scoped lookup). Denials are audited and answer the uniform 404.

The AI pipeline contract (request/response schemas, gateway uploads, idempotency) is unchanged.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.security.authorization import REPORT, Actor, AuthorizationEngine, ResourceRef
from app.security.staff_context import StaffContext


class DiagnosticResultWriteAuthorizer:
    def __init__(self, session: Session, staff: StaffContext, *, action: str) -> None:
        self.session = session
        self.staff = staff
        self.action = action

    def __call__(self, attachment) -> None:
        if attachment.patient_id is None:
            return
        AuthorizationEngine(self.session).require(
            Actor.from_staff(self.staff),
            attachment.patient_id,
            ResourceRef(category=REPORT, owner_provider_id=attachment.provider_id,
                        resource_type="diagnostic_attachment", resource_id=attachment.id),
            "lab_processing" if self.staff.role == "lab_staff" else "treatment",
            action=self.action,
        )
