"""
Patient display of a national ID, with a REAL Patient model instance (not a SimpleNamespace fake).

POST /patients/resolve no longer answers with patient data (owner decision Q4), so what it returns
is covered in tests/stage0_1/test_ai_patient_routes.py. Masking stays for staff-facing reads.
"""

from app.models.patient import Patient
from app.services.patient_service import PatientService


def test_masked_national_id_shows_only_last4():
    patient = Patient(national_id_last4="4567")

    assert patient.masked_national_id == "**********4567"


def test_the_service_has_no_way_to_resolve_or_create_a_patient_for_ai():
    assert not hasattr(PatientService, "resolve_for_booking")
