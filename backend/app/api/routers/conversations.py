"""Persisted AI conversations and human escalation (API Blueprint).

POST /conversations                  register a live AI session   (trusted gateway)
GET  /conversations/{id}             read it                      (the gateway that registered it, or provider staff)
POST /conversations/{id}/escalate    request a human hand-off     (the gateway that registered it)

Only metadata is stored (no message text, no raw session id).
"""

from fastapi import APIRouter, Depends, Request, Response, status
from uuid import UUID

from app.api.dependencies import (
    ConversationServiceDependency,
    CurrentProvider,
    StaffAuditServiceDependency,
)
from app.core.config import get_settings
from app.schemas.conversation import (
    ConversationOut,
    ConversationRegisterRequest,
    EscalationRequest,
)
from app.security.conversation_auth import (
    ConversationReader,
    require_conversation_credentials,
)
from app.security.service_auth import (
    AuthorizedService,
    ServiceContext,
    require_gateway_service,
)
from app.services.ai_chat_session_registry import get_session_registry

router = APIRouter(prefix="/conversations", tags=["conversations"])


def _registry(request: Request):
    return get_session_registry(
        request.app.state,
        idle_timeout_seconds=get_settings().ai_chat_session_idle_minutes * 60,
    )


@router.post(
    "",
    response_model=ConversationOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_gateway_service)],
)
def register_conversation(
    data: ConversationRegisterRequest,
    request: Request,
    response: Response,
    provider: CurrentProvider,
    caller: AuthorizedService,
    service: ConversationServiceDependency,
) -> ConversationOut:
    conversation, created = service.register(
        provider_id=provider.id,
        service_name=caller.name,
        session_id=data.session_id,
        registry=_registry(request),
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return conversation


@router.get(
    "/{conversation_id}",
    response_model=ConversationOut,
    dependencies=[Depends(require_conversation_credentials)],
)
def get_conversation(
    conversation_id: UUID,
    provider: CurrentProvider,
    caller: ConversationReader,
    service: ConversationServiceDependency,
    audit: StaffAuditServiceDependency,
) -> ConversationOut:
    is_service = isinstance(caller, ServiceContext)

    conversation = service.get(
        provider_id=provider.id,
        conversation_id=conversation_id,
        service_name=caller.name if is_service else None,
    )

    if not is_service:
        audit.record(
            provider_id=caller.provider_id,
            user_id=caller.user_id,
            membership_id=caller.membership_id,
            action="conversation.read",
            resource_type="conversation",
            resource_id=str(conversation.id),
            outcome="success",
        )

    return conversation


@router.post(
    "/{conversation_id}/escalate",
    response_model=ConversationOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_gateway_service)],
)
def escalate_conversation(
    conversation_id: UUID,
    data: EscalationRequest,
    response: Response,
    provider: CurrentProvider,
    caller: AuthorizedService,
    service: ConversationServiceDependency,
) -> ConversationOut:
    """201 when a new hand-off is opened; 200 with the existing one when asked again."""
    conversation, created = service.escalate(
        provider_id=provider.id,
        conversation_id=conversation_id,
        service_name=caller.name,
        data=data,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return conversation
