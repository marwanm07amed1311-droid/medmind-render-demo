"""P1 read-only FHIR R4 MVP (gap analysis 5.8).

GET /fhir/metadata                                   CapabilityStatement (public)
GET /fhir/Patient/{id}, /fhir/Encounter/{id}
GET /fhir/{Observation|DiagnosticReport|DocumentReference|Condition|AllergyIntolerance|MedicationRequest|Specimen}?patient={id}

- Same authorization engine as every other read (staff: fhir.read permission;
  patients: their own released records). No blanket cross-tenant search: a
  search needs ?patient= and returns only records the engine allows for that
  patient (own provider, or another provider's released reports with a grant).
- Errors are OperationOutcome resources; searches are paged Bundles
  (_count <= 100, _offset); meta.versionId comes from fhir_resource_mappings.
"""

from __future__ import annotations

import json
from urllib.parse import urlencode
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select

from app.api.dependencies import DatabaseSession, staff_bearer_scheme
from app.models.auth import ProviderMembership, UserAccount
from app.models.clinical_depth import MedicationOrder, VitalSign
from app.models.clinical_orders import Specimen
from app.models.compliance import FhirResourceMapping
from app.models.diagnostic_reports import DiagnosticReport, MedicalDocument, ReportRevision
from app.models.ehr_encounter import EHREncounter
from app.models.patient import Patient
from app.models.patient_allergy import PatientAllergy
from app.models.patient_condition import PatientCondition
from app.models.provider import Provider
from app.security.authorization import HISTORY, ORDER, REPORT, Actor, AuthorizationEngine, ResourceRef
from app.security.permissions import has_permission
from app.security.staff_context import StaffContext
from app.security.tokens import TokenError, decode_access_token, decode_patient_access_token
from app.services.session_service import SessionService

FHIR_JSON = "application/fhir+json"


def operation_outcome(status_code: int, code: str, diagnostics: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        media_type=FHIR_JSON,
        content={"resourceType": "OperationOutcome", "issue": [{"severity": "error", "code": code, "diagnostics": diagnostics}]},
    )


_FHIR_CODES = {400: "invalid", 401: "login", 403: "forbidden", 404: "not-found", 422: "invalid"}


class FhirRoute(APIRoute):
    """Every error on this router is a FHIR OperationOutcome."""

    def get_route_handler(self) -> Callable:
        original = super().get_route_handler()

        async def handler(request: Request):
            try:
                return await original(request)
            except HTTPException as exc:
                message = exc.detail.get("message") if isinstance(exc.detail, dict) else str(exc.detail)
                return operation_outcome(exc.status_code, _FHIR_CODES.get(exc.status_code, "exception"), message or "error")
            except RequestValidationError:
                return operation_outcome(400, "invalid", "The request parameters are invalid.")

        return handler


router = APIRouter(prefix="/fhir", tags=["FHIR R4"], route_class=FhirRoute)


class FhirActor:
    def __init__(self, actor: Actor, staff: StaffContext | None) -> None:
        self.actor, self.staff = actor, staff


def get_fhir_actor(
    request: Request,
    session: DatabaseSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(staff_bearer_scheme)],
) -> FhirActor:
    unauthorized = HTTPException(status_code=401, detail={"message": "A valid access token is required."})
    if credentials is None:
        raise unauthorized
    sessions = SessionService(session)
    try:
        claims = decode_patient_access_token(credentials.credentials)
    except TokenError:
        claims = None
    if claims is not None:
        if not sessions.access_token_active(jti=claims.jti, session_id=claims.session_id):
            raise unauthorized
        return FhirActor(Actor.patient(patient_account_id=claims.patient_account_id, patient_id=claims.patient_id), None)
    try:
        staff_claims = decode_access_token(credentials.credentials)
    except TokenError as exc:
        raise unauthorized from exc
    tenant = (request.headers.get("X-Tenant-ID") or "").strip()
    provider = session.scalar(select(Provider).where(Provider.tenant_key == tenant)) if tenant else None
    if provider is None or provider.id != staff_claims.provider_id:
        raise HTTPException(status_code=403, detail={"message": "The access token does not belong to this provider."})
    if not sessions.access_token_active(jti=staff_claims.jti, session_id=staff_claims.session_id):
        raise unauthorized
    membership = session.get(ProviderMembership, staff_claims.membership_id)
    user = session.get(UserAccount, staff_claims.user_id)
    if membership is None or not membership.is_active or user is None or not user.is_active or membership.provider_id != provider.id:
        raise unauthorized
    staff = StaffContext(user_id=user.id, membership_id=membership.id, provider_id=provider.id, role=membership.role, doctor_id=membership.doctor_id)
    if not has_permission(session, staff.user_id, staff.provider_id, staff.role, "fhir.read"):
        raise HTTPException(status_code=403, detail={"message": "This role may not use the FHIR API."})
    return FhirActor(Actor.from_staff(staff), staff)


Caller = Annotated[FhirActor, Depends(get_fhir_actor)]
Count = Annotated[int, Query(alias="_count", ge=1, le=100)]
Offset = Annotated[int, Query(alias="_offset", ge=0, le=10_000)]


# ---------------------------------------------------------------- helpers


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()
    return value.isoformat()


def _meta(session, *, local_type: str, local_id: UUID, provider_id: UUID, fhir_type: str, version: int, last_updated) -> dict:
    mapping = session.scalar(select(FhirResourceMapping).where(FhirResourceMapping.local_type == local_type, FhirResourceMapping.local_id == local_id))
    if mapping is None:
        mapping = FhirResourceMapping(id=uuid4(), provider_id=provider_id, local_type=local_type, local_id=local_id,
                                      fhir_type=fhir_type, fhir_id=str(local_id), version_id=version)
        session.add(mapping)
        session.flush()
    elif mapping.version_id < version:
        mapping.version_id = version
    return {"versionId": str(mapping.version_id), "lastUpdated": _iso(last_updated)}


def _authorize(session, caller: FhirActor, patient_id: UUID, owner: UUID, category: str, *, released: bool = False, report_id: UUID | None = None, resource_type: str = "fhir") -> bool:
    engine = AuthorizationEngine(session)
    purpose = "patient_access" if caller.actor.kind == "patient" else "treatment"
    ref = ResourceRef(category=category, owner_provider_id=owner, resource_type=resource_type, resource_id=report_id,
                      diagnostic_report_id=report_id, released=released)
    return engine.authorize(caller.actor, patient_id, ref, purpose).allowed


def _require(session, caller: FhirActor, patient_id: UUID, owner: UUID, category: str, **kwargs) -> None:
    engine = AuthorizationEngine(session)
    purpose = "patient_access" if caller.actor.kind == "patient" else "treatment"
    engine.require(caller.actor, patient_id, ResourceRef(category=category, owner_provider_id=owner, resource_type=kwargs.pop("resource_type", "fhir"), **kwargs), purpose, action="fhir.read")


def _home(caller: FhirActor, session, patient_id: UUID) -> UUID:
    if caller.staff is not None:
        return caller.staff.provider_id
    from app.models.patient_provider_profile import PatientProviderProfile

    owner = session.scalar(select(PatientProviderProfile.provider_id).where(PatientProviderProfile.patient_id == patient_id))
    if owner is None:
        raise HTTPException(status_code=404, detail={"message": "Resource not found."})
    return owner


def _number(value: Any) -> float | None:
    """A FHIR decimal, or None when the stored value is not a number (e.g. "positive")."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and number not in (float("inf"), float("-inf")) else None


def _observation_value(item: dict) -> dict:
    """valueQuantity for numbers, valueString otherwise; never a null element (audit D-20/D-21)."""
    number = _number(item.get("value"))
    if number is not None:
        quantity = {"value": number}
        if item.get("unit"):
            quantity["unit"] = item["unit"]
        return {"valueQuantity": quantity}
    if item.get("value") not in (None, ""):
        return {"valueString": str(item["value"])}
    return {}


def _reference_range(item: dict) -> dict:
    low, high = _number(item.get("reference_min")), _number(item.get("reference_max"))
    bounds = {**({"low": {"value": low}} if low is not None else {}), **({"high": {"value": high}} if high is not None else {})}
    if bounds:
        return {"referenceRange": [bounds]}
    if item.get("reference_text"):
        return {"referenceRange": [{"text": str(item["reference_text"])}]}
    return {}


def _bundle(request: Request, entries: list[dict], *, total: int, count: int, offset: int) -> JSONResponse:
    base = str(request.url).split("?")[0]
    params = dict(request.query_params)
    links = [{"relation": "self", "url": str(request.url)}]
    if offset + count < total:
        params.update({"_offset": str(offset + count), "_count": str(count)})
        links.append({"relation": "next", "url": base + "?" + urlencode(params)})
    return JSONResponse(media_type=FHIR_JSON, content={
        "resourceType": "Bundle", "type": "searchset", "total": total, "link": links,
        "entry": [{"fullUrl": f"{base}/{e['id']}", "resource": e, "search": {"mode": "match"}} for e in entries[offset: offset + count]],
    })


# ---------------------------------------------------------------- metadata


@router.get("/metadata")
def metadata() -> JSONResponse:
    search = [{"name": "patient", "type": "reference"}, {"name": "_count", "type": "number"}, {"name": "_offset", "type": "number"}]
    resources = [{"type": t, "interaction": [{"code": "read"}]} for t in ("Patient", "Encounter")] + [
        {"type": t, "interaction": [{"code": "search-type"}], "searchParam": search}
        for t in ("Observation", "DiagnosticReport", "DocumentReference", "Condition", "AllergyIntolerance", "MedicationRequest", "Specimen")
    ]
    return JSONResponse(media_type=FHIR_JSON, content={
        "resourceType": "CapabilityStatement", "status": "active", "date": "2026-11-21", "kind": "instance",
        "fhirVersion": "4.0.1", "format": ["application/fhir+json"],
        "software": {"name": "MedMind", "version": "P1"},
        "rest": [{"mode": "server", "security": {"service": [{"text": "OAuth2 bearer (MedMind staff or patient token)"}]}, "resource": resources}],
    })


# ---------------------------------------------------------------- reads


@router.get("/Patient/{patient_id}")
def read_patient(patient_id: UUID, caller: Caller, session: DatabaseSession) -> JSONResponse:
    owner = _home(caller, session, patient_id)
    _require(session, caller, patient_id, owner, REPORT if caller.actor.kind == "patient" else HISTORY, released=True, resource_type="Patient")
    patient = session.get(Patient, patient_id)
    resource = {
        "resourceType": "Patient", "id": str(patient.id),
        "meta": _meta(session, local_type="patient", local_id=patient.id, provider_id=owner, fhir_type="Patient", version=1, last_updated=patient.updated_at),
        "identifier": [{"system": "urn:medmind:patient-code", "value": patient.patient_code}],
        "active": bool(patient.is_active),
        "name": [n for n in ({"text": patient.full_name_ar}, {"text": patient.full_name_en} if patient.full_name_en else None) if n],
        "gender": patient.gender or "unknown", "birthDate": _iso(patient.date_of_birth),
    }
    session.commit()
    return JSONResponse(media_type=FHIR_JSON, content=resource)


@router.get("/Encounter/{encounter_id}")
def read_encounter(encounter_id: UUID, caller: Caller, session: DatabaseSession) -> JSONResponse:
    encounter = session.get(EHREncounter, encounter_id)
    if encounter is None or caller.actor.kind == "patient":
        raise HTTPException(status_code=404, detail={"message": "Resource not found."})
    _require(session, caller, encounter.patient_id, encounter.provider_id, HISTORY, resource_type="Encounter", resource_id=encounter.id)
    resource = {
        "resourceType": "Encounter", "id": str(encounter.id),
        "meta": _meta(session, local_type="encounter", local_id=encounter.id, provider_id=encounter.provider_id, fhir_type="Encounter", version=1, last_updated=encounter.updated_at),
        "status": {"in_progress": "in-progress", "completed": "finished", "cancelled": "cancelled"}.get(encounter.status, "unknown"),
        "class": {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": "AMB"},
        "subject": {"reference": f"Patient/{encounter.patient_id}"},
        "serviceProvider": {"reference": f"Organization/{encounter.provider_id}"},
        "period": {"start": _iso(encounter.started_at), "end": _iso(encounter.ended_at)},
    }
    session.commit()
    return JSONResponse(media_type=FHIR_JSON, content=resource)


def _released_reports(session, caller: FhirActor, patient_id: UUID) -> list[tuple[DiagnosticReport, ReportRevision]]:
    """Released reports of this patient the caller may read: own provider's, or others' with a grant."""
    result = []
    rows = session.scalars(select(DiagnosticReport).where(DiagnosticReport.patient_id == patient_id, DiagnosticReport.released_revision_no.is_not(None)))
    for report in rows:
        if not _authorize(session, caller, patient_id, report.provider_id, REPORT, released=True, report_id=report.id):
            continue
        # Re-checked through require() so cross-provider and patient reads are audited with their purpose.
        _require(session, caller, patient_id, report.provider_id, REPORT, released=True, resource_type="DiagnosticReport",
                 resource_id=report.id, diagnostic_report_id=report.id)
        revision = session.scalar(select(ReportRevision).where(ReportRevision.diagnostic_report_id == report.id, ReportRevision.revision_no == report.released_revision_no))
        result.append((report, revision))
    return result


def _search(request: Request, session, caller: FhirActor, patient: UUID, count: int, offset: int, kind: str) -> JSONResponse:
    home = _home(caller, session, patient)
    # The search itself is authorized and audited once; nothing is returned without it.
    category = REPORT if kind in ("Observation", "DiagnosticReport", "DocumentReference") or caller.actor.kind == "patient" else HISTORY
    if kind == "Specimen":
        category = ORDER if caller.staff is not None and caller.staff.role == "lab_staff" else HISTORY
    if not (kind in ("Observation", "DiagnosticReport", "DocumentReference") and caller.staff is not None and caller.staff.role == "doctor"):
        _require(session, caller, patient, home, category, released=True, resource_type=f"{kind}?patient")
    entries: list[dict] = []
    if kind == "DiagnosticReport":
        for report, revision in _released_reports(session, caller, patient):
            entries.append({
                "resourceType": "DiagnosticReport", "id": str(report.id),
                "meta": _meta(session, local_type="diagnostic_report", local_id=report.id, provider_id=report.provider_id, fhir_type="DiagnosticReport", version=revision.revision_no, last_updated=revision.released_at),
                "status": "amended" if report.status == "amended" else "final",
                "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0074", "code": "LAB" if report.report_type == "lab" else "RAD"}]}],
                "code": {"text": report.title}, "subject": {"reference": f"Patient/{patient}"},
                "issued": _iso(revision.released_at), "performer": [{"reference": f"Organization/{report.provider_id}"}],
                "conclusion": json.loads(revision.content_json).get("impression"),
            })
    elif kind == "Observation":
        for report, revision in _released_reports(session, caller, patient):
            content = json.loads(revision.content_json)
            for index, item in enumerate(content.get("results", [])):
                # Id = report, released revision and result position: stable for a given released
                # revision; an amendment (new revision) publishes new ids.
                obs = {"resourceType": "Observation", "id": f"{report.id}-{revision.revision_no}-{index}", "status": "amended" if revision.revision_no > 1 else "final",
                       "code": {"text": item.get("name")}, "subject": {"reference": f"Patient/{patient}"}, "issued": _iso(revision.released_at),
                       "derivedFrom": [{"reference": f"DiagnosticReport/{report.id}"}],
                       **_observation_value(item), **_reference_range(item)}
                entries.append(obs)
        if caller.staff is not None and _authorize(session, caller, patient, caller.staff.provider_id, HISTORY):
            for vital in session.scalars(select(VitalSign).where(VitalSign.patient_id == patient, VitalSign.provider_id == caller.staff.provider_id)):
                entries.append({"resourceType": "Observation", "id": str(vital.id), "status": "final" if vital.status == "final" else "entered-in-error",
                                "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category", "code": "vital-signs"}]}],
                                "code": {"text": vital.observation_type, **({"coding": [{"system": "http://loinc.org", "code": vital.loinc_code}]} if vital.loinc_code else {})},
                                "subject": {"reference": f"Patient/{patient}"}, "effectiveDateTime": _iso(vital.recorded_at),
                                **_observation_value({"value": vital.value, "unit": vital.unit})})
    elif kind == "DocumentReference":
        for report, _ in _released_reports(session, caller, patient):
            for doc in session.scalars(select(MedicalDocument).where(MedicalDocument.diagnostic_report_id == report.id, MedicalDocument.release_status == "released", MedicalDocument.status == "active")):
                # The URL returns a short-lived signed link: the patient portal route for patients,
                # the staff route for staff (audit D-22). No "hash": null (invalid FHIR JSON, D-20).
                url = (f"/api/v1/patients/me/reports/{report.id}/documents/{doc.id}/download-url" if caller.actor.kind == "patient"
                       else f"/api/v1/medical-documents/{doc.id}/download-url")
                entries.append({"resourceType": "DocumentReference", "id": str(doc.id), "status": "current", "subject": {"reference": f"Patient/{patient}"},
                                "context": {"related": [{"reference": f"DiagnosticReport/{report.id}"}]},
                                "content": [{"attachment": {"contentType": doc.mime_type, "size": doc.size_bytes, "url": url}}]})
    elif caller.staff is not None:
        provider_id = caller.staff.provider_id
        if kind == "Condition":
            for c in session.scalars(select(PatientCondition).where(PatientCondition.patient_id == patient, PatientCondition.provider_id == provider_id)):
                entries.append({"resourceType": "Condition", "id": str(c.id), "subject": {"reference": f"Patient/{patient}"},
                                "clinicalStatus": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/condition-clinical", "code": c.clinical_status}]},
                                "code": {"text": c.condition_name, **({"coding": [{"system": "http://hl7.org/fhir/sid/icd-10", "code": c.icd10_code}]} if c.icd10_code else {})}})
        elif kind == "AllergyIntolerance":
            for a in session.scalars(select(PatientAllergy).where(PatientAllergy.patient_id == patient, PatientAllergy.provider_id == provider_id)):
                # FHIR categories: food | medication | environment | biologic. "other" has no FHIR
                # equivalent, so no category is sent rather than a guessed one (audit D-22).
                category = {"food": "food", "drug": "medication", "environmental": "environment"}.get(a.allergen_type)
                entries.append({"resourceType": "AllergyIntolerance", "id": str(a.id), "patient": {"reference": f"Patient/{patient}"},
                                **({"category": [category]} if category else {}),
                                "criticality": "high" if a.severity in ("severe", "life_threatening") else "low", "code": {"text": a.allergen}})
        elif kind == "MedicationRequest":
            for m in session.scalars(select(MedicationOrder).where(MedicationOrder.patient_id == patient, MedicationOrder.provider_id == provider_id)):
                entries.append({"resourceType": "MedicationRequest", "id": str(m.id), "subject": {"reference": f"Patient/{patient}"},
                                "status": {"draft": "draft", "finalized": "active", "cancelled": "cancelled"}[m.status], "intent": "order",
                                "medicationCodeableConcept": {"text": m.medication_name},
                                "dosageInstruction": [{"text": " ".join(x for x in (m.dose, m.route, m.frequency) if x)}]})
        elif kind == "Specimen":
            for s in session.scalars(select(Specimen).where(Specimen.patient_id == patient, Specimen.performing_provider_id == provider_id)):
                entries.append({"resourceType": "Specimen", "id": str(s.id), "subject": {"reference": f"Patient/{patient}"},
                                "status": "available" if s.status in ("collected", "received") else "unavailable",
                                "type": {"text": s.specimen_type}, "collection": {"collectedDateTime": _iso(s.collected_at)}})
    session.commit()
    return _bundle(request, entries, total=len(entries), count=count, offset=offset)


def _register_search(kind: str) -> None:
    def search(request: Request, caller: Caller, session: DatabaseSession, patient: Annotated[UUID, Query()], count: Count = 20, offset: Offset = 0) -> JSONResponse:
        return _search(request, session, caller, patient, count, offset, kind)

    search.__name__ = f"search_{kind}"
    router.add_api_route(f"/{kind}", search, methods=["GET"])


for _kind in ("Observation", "DiagnosticReport", "DocumentReference", "Condition", "AllergyIntolerance", "MedicationRequest", "Specimen"):
    _register_search(_kind)
