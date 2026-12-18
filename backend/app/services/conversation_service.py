"""Persisted AI conversation records and human escalation.

The AI chat sessions themselves live in memory (ai_chat_session_registry.py).
A conversation row is a durable, PHI-free record of one such session so that a
human hand-off can be raised, read and reported on after the session is gone.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.models import ConversationSession, HumanEscalation
from app.repositories.conversation_repository import ConversationRepository
from app.schemas.conversation import (
    ConversationOut,
    EscalationOut,
    EscalationRequest,
)
from app.services.ai_chat_session_registry import AIChatSessionRegistry


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def hash_session_id(session_id: str) -> str:
    """The raw session id is a bearer secret: only its SHA-256 is stored."""
    return hashlib.sha256(session_id.encode("utf-8")).hexdigest()


class ConversationService:
    def __init__(self, repository: ConversationRepository) -> None:
        self.repository = repository

    @staticmethod
    def not_found() -> HTTPException:
        return _error(
            status.HTTP_404_NOT_FOUND,
            "CONVERSATION_NOT_FOUND",
            "The conversation was not found.",
        )

    def _to_out(self, row: ConversationSession) -> ConversationOut:
        escalations = self.repository.list_escalations(
            provider_id=row.provider_id, conversation_id=row.id
        )
        return ConversationOut(
            id=row.id,
            provider_id=row.provider_id,
            channel=row.channel,
            status=row.status,
            started_at=row.started_at,
            escalated_at=row.escalated_at,
            closed_at=row.closed_at,
            escalations=[EscalationOut.model_validate(e) for e in escalations],
        )

    def register(
        self,
        *,
        provider_id: UUID,
        service_name: str,
        session_id: str,
        registry: AIChatSessionRegistry,
    ) -> tuple[ConversationOut, bool]:
        """Record a live AI session. Idempotent: the same session returns the same row."""
        live = registry.resolve(
            session_id=session_id,
            provider_id=provider_id,
            service_name=service_name,
            channel=None,
        )
        if live is None:
            # Same answer as the AI routes for unknown, expired and foreign sessions.
            raise _error(
                status.HTTP_404_NOT_FOUND,
                "CHAT_SESSION_NOT_FOUND",
                "The chat session was not found or has expired.",
            )

        session = self.repository.session
        session_hash = hash_session_id(session_id)
        try:
            existing = self.repository.get_by_session_hash(
                provider_id=provider_id, session_hash=session_hash
            )
            if existing is not None:
                return self._to_out(existing), False

            row = ConversationSession(
                id=uuid4(),
                provider_id=provider_id,
                ai_session_hash=session_hash,
                service_name=service_name,
                channel=live.channel,
                status="active",
                started_at=datetime.now(timezone.utc),
            )
            self.repository.add(row)
            session.commit()
            return self._to_out(row), True
        except IntegrityError:
            session.rollback()
            existing = self.repository.get_by_session_hash(
                provider_id=provider_id, session_hash=session_hash
            )
            if existing is None:
                raise
            return self._to_out(existing), False
        except Exception:
            session.rollback()
            raise

    def get(
        self,
        *,
        provider_id: UUID,
        conversation_id: UUID,
        service_name: str | None = None,
    ) -> ConversationOut:
        """service_name set: only the gateway that registered it may read it."""
        row = self.repository.get(provider_id=provider_id, conversation_id=conversation_id)
        if row is None or (service_name is not None and row.service_name != service_name):
            raise self.not_found()
        return self._to_out(row)

    def escalate(
        self,
        *,
        provider_id: UUID,
        conversation_id: UUID,
        service_name: str,
        data: EscalationRequest,
    ) -> tuple[ConversationOut, bool]:
        """Raise a human hand-off. One open escalation per conversation: asking again returns it."""
        session = self.repository.session
        try:
            row = self.repository.get(provider_id=provider_id, conversation_id=conversation_id)
            if row is None or row.service_name != service_name:
                raise self.not_found()

            if row.status == "closed":
                raise _error(
                    status.HTTP_409_CONFLICT,
                    "CONVERSATION_CLOSED",
                    "A closed conversation cannot be escalated.",
                )

            if self.repository.get_open_escalation(
                provider_id=provider_id, conversation_id=row.id
            ) is not None:
                return self._to_out(row), False

            now = datetime.now(timezone.utc)
            self.repository.add(
                HumanEscalation(
                    id=uuid4(),
                    provider_id=provider_id,
                    conversation_id=row.id,
                    reason=data.reason,
                    priority=data.priority,
                    status="open",
                    note=data.note,
                    requested_by_service=service_name,
                    created_at=now,
                )
            )
            row.status = "escalated"
            row.escalated_at = now
            session.commit()
            return self._to_out(row), True
        except HTTPException:
            session.rollback()
            raise
        except Exception:
            session.rollback()
            raise
