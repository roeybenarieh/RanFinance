"""Append-only audit trail written in the same transaction as the action."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Index, String, Uuid
from sqlalchemy.orm import Mapped, Session, mapped_column

from portal.auth.models import AuthBase


class AuditEvent(AuthBase):
    """Who did what to which record. It never stores secrets or document contents."""

    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_events_subject", "subject_type", "subject_id"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        index=True,
        nullable=False,
    )
    actor_role: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(36), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    subject_type: Mapped[str | None] = mapped_column(String(32))
    subject_id: Mapped[str | None] = mapped_column(String(36))


def record(
    db: Session,
    actor_role: str,
    actor_id: str,
    action: str,
    subject_type: str | None = None,
    subject_id: UUID | str | None = None,
) -> None:
    db.add(
        AuditEvent(
            actor_role=actor_role,
            actor_id=str(actor_id),
            action=action,
            subject_type=subject_type,
            subject_id=str(subject_id) if subject_id is not None else None,
        )
    )
