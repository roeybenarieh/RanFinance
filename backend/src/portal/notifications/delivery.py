"""Deliver queued emails after the business transaction has committed."""

import json
import logging
import smtplib
import ssl
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.headerregistry import Address
from email.message import EmailMessage
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from portal.auth.models import SecurityToken
from portal.customers.models import Invitation
from portal.notifications.models import OutboxMessage

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 8

EMAIL_TEXT = {
    "CUSTOMER_DOCUMENTS_REQUESTED": (
        "בקשה למסמכים חדשים",
        "מנהל המערכת ביקש מסמכים. יש להיכנס לפורטל כדי לצפות בבקשה.",
    ),
    "ADMIN_DOCUMENTS_SUBMITTED": (
        "לקוח הגיש מסמכים",
        "לקוח הגיש מסמכים. יש להיכנס לפורטל כדי לעיין בהם.",
    ),
    "CUSTOMER_TASK_TABLE_PUBLISHED": (
        "טבלת המשימות שלך מוכנה",
        "מנהל המערכת פרסם את טבלת המשימות שלך. יש להיכנס לפורטל כדי לצפות בה.",
    ),
    "CUSTOMER_TASKS_UPDATED": (
        "טבלת המשימות שלך עודכנה",
        "מנהל המערכת עדכן את טבלת המשימות שלך. יש להיכנס לפורטל כדי לצפות בה.",
    ),
}


def make_message(
    item: OutboxMessage, portal_origin: str, sender_address: str
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = sender_address
    sender = message["From"].addresses[0]
    message.replace_header(
        "From", Address("Ran Finance", username=sender.username, domain=sender.domain)
    )
    message["To"] = item.recipient
    if item.event_type == "CUSTOMER_INVITED":
        message["Subject"] = "הזמנה לפורטל הלקוחות"
        link = f"{portal_origin}/#invite={item.payload['token']}"
        text = f"מנהל המערכת הזמין אותך לפורטל הלקוחות.\n\nליצירת סיסמה:\n{link}"
    elif item.event_type in {"PASSWORD_RESET", "ADMIN_EMAIL_CHANGE"}:
        is_reset = item.event_type == "PASSWORD_RESET"
        message["Subject"] = (
            "איפוס הסיסמה שלך" if is_reset else "אימות כתובת האימייל החדשה שלך"
        )
        fragment = "reset" if is_reset else "verifyEmail"
        link = f"{portal_origin}/#{fragment}={item.payload['token']}"
        text = f"יש לפתוח את הקישור הבא כדי להמשיך:\n{link}"
    else:
        subject, text = EMAIL_TEXT[item.event_type]
        message["Subject"] = subject
        text = f"{text}\n\nלכניסה לפורטל:\n{portal_origin}/"
    message.set_content(text, cte="quoted-printable")
    return message


def deliver_one(
    db_factory: sessionmaker,
    send: Callable[[EmailMessage], None],
    portal_origin: str,
    sender_address: str,
) -> bool:
    """Attempt one message, returning False only when no message is due."""
    with db_factory.begin() as db:
        now = datetime.now(UTC)
        item = db.scalar(
            select(OutboxMessage)
            .where(
                OutboxMessage.status == "PENDING", OutboxMessage.next_attempt_at <= now
            )
            .order_by(OutboxMessage.created_at, OutboxMessage.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if item is None:
            return False

        if item.event_type in {"PASSWORD_RESET", "ADMIN_EMAIL_CHANGE"}:
            security_token = db.get(
                SecurityToken, UUID(item.payload["securityTokenId"])
            )
            if (
                security_token is None
                or security_token.used_at is not None
                or security_token.revoked_at is not None
                or security_token.expires_at <= now
            ):
                item.status = "CANCELLED"
                item.payload = {}
                return True
        elif item.event_type == "CUSTOMER_INVITED":
            invitation = db.get(Invitation, UUID(item.payload["invitationId"]))
            if (
                invitation is None
                or invitation.used_at is not None
                or invitation.revoked_at is not None
                or invitation.expires_at <= now
            ):
                item.status = "CANCELLED"
                item.payload = {}
                return True

        item.attempts += 1
        try:
            send(make_message(item, portal_origin, sender_address))
        except Exception:  # noqa: BLE001 - any transport failure must be retried, never lost
            item.status = "FAILED" if item.attempts >= MAX_ATTEMPTS else "PENDING"
            item.next_attempt_at = now + timedelta(
                seconds=min(60 * 2 ** (item.attempts - 1), 3600)
            )
            logger.warning(
                json.dumps(
                    {
                        "event": "email_delivery_failed",
                        "messageId": str(item.id),
                        "attempt": item.attempts,
                    }
                )
            )
        else:
            item.status = "SENT"
            item.sent_at = now
            item.payload = {}
            logger.info(
                json.dumps({"event": "email_delivery_sent", "messageId": str(item.id)})
            )
        return True


class SmtpSender:
    """SMTP transport requiring STARTTLS before authentication and delivery."""

    def __init__(self, host: str, port: int, username: str, password: str) -> None:
        self.host = host
        self.port = port
        self.username = username
        self.password = password

    def __call__(self, message: EmailMessage) -> None:
        with smtplib.SMTP(self.host, self.port, timeout=15) as smtp:
            smtp.ehlo()
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
            if self.username:
                smtp.login(self.username, self.password)
            refused = smtp.send_message(message)
            if refused:
                raise smtplib.SMTPException("The server refused a recipient.")
