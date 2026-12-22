from email.parser import BytesParser
from email.policy import default

import pytest

from portal.notifications.delivery import make_message
from portal.notifications.models import OutboxMessage


@pytest.mark.parametrize(
    ("event_type", "payload", "subject", "body"),
    [
        (
            "CUSTOMER_INVITED",
            {"token": "invitation-token"},
            "הזמנה לפורטל הלקוחות",
            (
                "מנהל המערכת הזמין אותך לפורטל הלקוחות.\n\n"
                "ליצירת סיסמה:\nhttps://portal.example/#invite=invitation-token\n"
            ),
        ),
        (
            "PASSWORD_RESET",
            {"token": "reset-token"},
            "איפוס הסיסמה שלך",
            (
                "יש לפתוח את הקישור הבא כדי להמשיך:\n"
                "https://portal.example/#reset=reset-token\n"
            ),
        ),
        (
            "ADMIN_EMAIL_CHANGE",
            {"token": "verification-token"},
            "אימות כתובת האימייל החדשה שלך",
            (
                "יש לפתוח את הקישור הבא כדי להמשיך:\n"
                "https://portal.example/#verifyEmail=verification-token\n"
            ),
        ),
        (
            "CUSTOMER_DOCUMENTS_REQUESTED",
            {},
            "בקשה למסמכים חדשים",
            (
                "מנהל המערכת ביקש מסמכים. יש להיכנס לפורטל כדי לצפות בבקשה.\n\n"
                "לכניסה לפורטל:\nhttps://portal.example/\n"
            ),
        ),
        (
            "ADMIN_DOCUMENTS_SUBMITTED",
            {},
            "לקוח הגיש מסמכים",
            (
                "לקוח הגיש מסמכים. יש להיכנס לפורטל כדי לעיין בהם.\n\n"
                "לכניסה לפורטל:\nhttps://portal.example/\n"
            ),
        ),
        (
            "CUSTOMER_TASK_TABLE_PUBLISHED",
            {},
            "טבלת המשימות שלך מוכנה",
            (
                "מנהל המערכת פרסם את טבלת המשימות שלך. "
                "יש להיכנס לפורטל כדי לצפות בה.\n\n"
                "לכניסה לפורטל:\nhttps://portal.example/\n"
            ),
        ),
        (
            "CUSTOMER_TASKS_UPDATED",
            {},
            "טבלת המשימות שלך עודכנה",
            (
                "מנהל המערכת עדכן את טבלת המשימות שלך. "
                "יש להיכנס לפורטל כדי לצפות בה.\n\n"
                "לכניסה לפורטל:\nhttps://portal.example/\n"
            ),
        ),
    ],
)
def test_notification_templates_are_hebrew_and_preserve_links(
    event_type: str, payload: dict, subject: str, body: str
) -> None:
    item = OutboxMessage(
        event_type=event_type, recipient="recipient@example.com", payload=payload
    )

    message = make_message(item, "https://portal.example", "mail@example.com")
    serialized = message.as_bytes()
    received = BytesParser(policy=default).parsebytes(serialized)

    assert serialized.isascii()
    assert received["Subject"] == subject
    assert received.get_content() == body
    assert received["To"].addresses[0].addr_spec == "recipient@example.com"
    assert received["From"].addresses[0].display_name == "Ran Finance"
    assert received["From"].addresses[0].addr_spec == "mail@example.com"


@pytest.mark.parametrize(
    "sender_address", ["mail@example.com", "Previous Name <mail@example.com>"]
)
def test_sender_name_replaces_any_existing_name_without_changing_the_address(
    sender_address: str,
) -> None:
    item = OutboxMessage(
        event_type="CUSTOMER_TASKS_UPDATED", recipient="client@example.com", payload={}
    )

    message = make_message(item, "https://portal.example", sender_address)

    assert len(message["From"].addresses) == 1
    assert message["From"].addresses[0].display_name == "Ran Finance"
    assert message["From"].addresses[0].addr_spec == "mail@example.com"
