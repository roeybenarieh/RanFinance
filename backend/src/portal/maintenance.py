"""Delete expired operational records. Run on a schedule, for example daily.

Documents, submissions, the audit trail, and idempotency records are business
records and are deliberately NOT purged here: their retention is a policy
decision for the operator (see docs/OPERATIONS.md).
"""

import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine, delete, or_
from sqlalchemy.orm import sessionmaker

from portal.auth.models import AdminSession, LoginAttemptWindow, SecurityToken
from portal.customers.models import CustomerSession, Invitation
from portal.logging_config import configure_logging, log_event
from portal.notifications.models import OutboxMessage

TOKEN_GRACE = timedelta(days=30)
OUTBOX_RETENTION = timedelta(days=90)


def purge_expired(
    db_factory: sessionmaker, now: datetime | None = None
) -> dict[str, int]:
    now = now or datetime.now(UTC)
    old = now - TOKEN_GRACE
    counts: dict[str, int] = {}
    with db_factory.begin() as db:
        for name, statement in {
            "adminSessions": delete(AdminSession).where(AdminSession.expires_at <= now),
            "customerSessions": delete(CustomerSession).where(
                CustomerSession.expires_at <= now
            ),
            "loginWindows": delete(LoginAttemptWindow).where(
                LoginAttemptWindow.started_at <= now - timedelta(days=1)
            ),
            "invitations": delete(Invitation).where(
                or_(
                    Invitation.expires_at <= old,
                    Invitation.used_at <= old,
                    Invitation.revoked_at <= old,
                )
            ),
            "securityTokens": delete(SecurityToken).where(
                or_(
                    SecurityToken.expires_at <= old,
                    SecurityToken.used_at <= old,
                    SecurityToken.revoked_at <= old,
                )
            ),
            "emails": delete(OutboxMessage).where(
                OutboxMessage.status.in_(("SENT", "CANCELLED", "FAILED")),
                OutboxMessage.created_at <= now - OUTBOX_RETENTION,
            ),
        }.items():
            counts[name] = db.execute(statement).rowcount
    return counts


def main() -> None:
    configure_logging()
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise SystemExit("DATABASE_URL must be set.")
    engine = create_engine(database_url, hide_parameters=True)
    try:
        log_event("maintenance_completed", **purge_expired(sessionmaker(bind=engine)))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
