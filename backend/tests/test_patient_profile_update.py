"""Owner decision: only authorized staff may change global patient name and phone.

No policy yet grants any staff role that, so the service has no write path at all. The refusal over
HTTP, and the checks that nothing else writes these fields, are in tests/stage0_1/test_global_patient_data.py.
"""

from app.services.patient_service import PatientService


def test_the_service_has_no_method_that_updates_a_patient_profile():
    assert not hasattr(PatientService, "update_profile")
