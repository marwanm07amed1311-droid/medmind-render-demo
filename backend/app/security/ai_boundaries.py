"""Server-side AI boundary: no service identity (AI receptionist, clinical-note agent, voice,
MCP, WhatsApp) may sign a clinical note or release a report (gap analysis 5.6, 6).

Staff routes already require a staff bearer token, which a service never holds. This
dependency adds an explicit, audited refusal when a request presents a service
credential on a sign or release route, and the clinical_ai_audit_events CHECK
(CK_clinical_ai_audit_events_never_signs) makes "allowed" impossible to record.
"""

from __future__ import annotations

from uuid import uuid4

from fastapi import HTTPException, Request, status

from app.models.clinical_depth import ClinicalAIAuditEvent

SERVICE_HEADERS = ("x-medmind-service-token", "x-medmind-service-name")


def presents_service_identity(request: Request) -> bool:
    return any(request.headers.get(name) for name in SERVICE_HEADERS)


def deny_ai_operation(session, *, provider_id, operation: str, service_name: str | None) -> HTTPException:
    session.add(ClinicalAIAuditEvent(
        id=uuid4(), provider_id=provider_id, service_name=(service_name or "unknown_service")[:50],
        operation=operation, decision="denied", reason_code="SERVICE_IDENTITY_CANNOT_" + ("SIGN" if operation == "sign_attempt" else "RELEASE"),
    ))
    session.commit()
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={"code": "AI_IDENTITY_NOT_ALLOWED", "message": "Only an authorized human clinician can sign or release clinical records."},
    )


def _guard(operation: str):
    def dependency(request: Request) -> None:
        # No database work at all for ordinary (human) requests.
        if not presents_service_identity(request):
            return
        from sqlalchemy import select

        from app.db.session import get_db_session
        from app.models.provider import Provider

        factory = request.app.dependency_overrides.get(get_db_session, get_db_session)
        generator = factory()
        session = next(generator)
        try:
            tenant = (request.headers.get("x-tenant-id") or "").strip()
            provider_id = session.scalar(select(Provider.id).where(Provider.tenant_key == tenant)) if tenant else None
            if provider_id is None:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail={"code": "AI_IDENTITY_NOT_ALLOWED", "message": "Only an authorized human clinician can sign or release clinical records."},
                )
            raise deny_ai_operation(session, provider_id=provider_id, operation=operation, service_name=request.headers.get("x-medmind-service-name"))
        finally:
            generator.close()

    return dependency


reject_service_signing = _guard("sign_attempt")
reject_service_release = _guard("release_attempt")
