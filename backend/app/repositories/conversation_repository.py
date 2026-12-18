from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ConversationSession, HumanEscalation


class ConversationRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_by_session_hash(self, *, provider_id: UUID, session_hash: str) -> ConversationSession | None:
        return self.session.scalar(
            select(ConversationSession).where(
                ConversationSession.provider_id == provider_id,
                ConversationSession.ai_session_hash == session_hash,
            )
        )

    def get(self, *, provider_id: UUID, conversation_id: UUID) -> ConversationSession | None:
        return self.session.scalar(
            select(ConversationSession).where(
                ConversationSession.id == conversation_id,
                ConversationSession.provider_id == provider_id,
            )
        )

    def add(self, row):
        self.session.add(row)
        self.session.flush()
        return row

    def list_escalations(self, *, provider_id: UUID, conversation_id: UUID) -> list[HumanEscalation]:
        return list(
            self.session.scalars(
                select(HumanEscalation)
                .where(
                    HumanEscalation.provider_id == provider_id,
                    HumanEscalation.conversation_id == conversation_id,
                )
                .order_by(HumanEscalation.created_at)
            ).all()
        )

    def get_open_escalation(self, *, provider_id: UUID, conversation_id: UUID) -> HumanEscalation | None:
        return self.session.scalar(
            select(HumanEscalation).where(
                HumanEscalation.provider_id == provider_id,
                HumanEscalation.conversation_id == conversation_id,
                HumanEscalation.status == "open",
            )
        )
