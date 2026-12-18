"""Routers added by the clinical-network work (P0.1 to P1), mounted under /api/v1 by app/main.py.

Kept in one list so the application and the tests mount exactly the same set. Order matters:
the /patients/me/* routes are registered before /patients/{patient_id}/* so "me" is never
parsed as a patient id.
"""

from __future__ import annotations


def clinical_network_routers() -> list:
    from app.api.routers import (
        clinical_depth,
        clinical_orders,
        compliance,
        diagnostic_reports,
        fhir,
        identity_access,
        operations,
        patient_auth,
        patient_portal,
    )
    from app.api.routers import blueprint_contract

    return [
        patient_portal.router,
        compliance.router,
        patient_portal.notifications_router,
        patient_portal.webhooks_router,
        patient_auth.router,
        identity_access.router,
        clinical_orders.router,
        diagnostic_reports.router,
        clinical_depth.router,
        fhir.router,
        operations.router,
        # Last on purpose: its /patients/{patient_id}/... paths must not shadow /patients/me/...
        blueprint_contract.router,
    ]


def root_routers() -> list:
    """Routers mounted WITHOUT the /api/v1 prefix: the blueprint serves FHIR at /fhir."""
    from app.api.routers import fhir

    return [fhir.router]
