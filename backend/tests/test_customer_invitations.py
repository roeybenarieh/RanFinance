import pytest
from fastapi.testclient import TestClient
from helpers import ADMIN_PASSWORD, CUSTOMER_PASSWORD, ORIGIN, sign_in, sign_out
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from portal.customers.models import CustomerAccount, Invitation
from portal.notifications.models import OutboxMessage


@pytest.mark.integration
def test_admin_invites_customer_who_activates_and_signs_in(
    environment: tuple[TestClient, sessionmaker],
) -> None:
    client, factory = environment
    assert (
        client.post(
            "/api/v1/customers",
            headers={"Origin": ORIGIN},
            json={"name": "Jane Smith", "email": "jane@example.com"},
        ).status_code
        == 401
    )
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    response = client.post(
        "/api/v1/customers",
        headers={"Origin": ORIGIN},
        json={"name": "Jane Smith", "email": "jane@example.com"},
    )
    assert response.status_code == 201
    customer = response.json()
    assert customer["name"] == "Jane Smith"
    assert customer["accountStatus"] == "INVITED"
    assert "token" not in str(customer)

    with factory() as db:
        invitation = db.scalar(select(Invitation))
        email = db.scalar(select(OutboxMessage))
        assert invitation is not None and email is not None
        assert invitation.token_digest != email.payload["token"]
        token = email.payload["token"]
        assert db.scalar(select(CustomerAccount)).status == "INVITED"

    sign_out(client)
    accepted = client.post(
        "/api/v1/auth/invitations/accept",
        headers={"Origin": ORIGIN},
        json={"token": token, "password": CUSTOMER_PASSWORD},
    )
    assert accepted.status_code == 200
    assert (
        client.post(
            "/api/v1/auth/invitations/accept",
            headers={"Origin": ORIGIN},
            json={"token": token, "password": CUSTOMER_PASSWORD},
        ).status_code
        == 409
    )
    sign_in(client, "jane@example.com", CUSTOMER_PASSWORD)
    identity = client.get("/api/v1/auth/me").json()["user"]
    assert identity["role"] == "CUSTOMER"
    assert identity["id"] == customer["id"]
    assert client.get("/api/v1/customers").status_code == 403


@pytest.mark.integration
def test_duplicate_email_and_old_invitation_are_rejected(
    environment: tuple[TestClient, sessionmaker],
) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    created = client.post(
        "/api/v1/customers",
        headers={"Origin": ORIGIN},
        json={"name": "Jane Smith", "email": "jane@example.com"},
    )
    assert created.status_code == 201
    customer_id = created.json()["id"]
    with factory() as db:
        old_token = db.scalar(select(OutboxMessage)).payload["token"]
    duplicate = client.post(
        "/api/v1/customers",
        headers={"Origin": ORIGIN},
        json={"name": "Someone else", "email": "JANE@example.com"},
    )
    assert duplicate.status_code == 409
    assert (
        client.post(
            f"/api/v1/customers/{customer_id}/invitations",
            headers={"Origin": ORIGIN},
        ).status_code
        == 201
    )
    sign_out(client)
    assert (
        client.post(
            "/api/v1/auth/invitations/accept",
            headers={"Origin": ORIGIN},
            json={"token": old_token, "password": CUSTOMER_PASSWORD},
        ).status_code
        == 409
    )


@pytest.mark.integration
def test_notification_outbox_delivers_and_clears_invitation_secret(
    environment: tuple[TestClient, sessionmaker],
) -> None:
    from portal.notifications.delivery import deliver_one

    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    assert (
        client.post(
            "/api/v1/customers",
            headers={"Origin": ORIGIN},
            json={"name": "Jane Smith", "email": "jane@example.com"},
        ).status_code
        == 201
    )
    sent = []
    assert deliver_one(
        factory, sent.append, "https://portal.example", "mail@example.com"
    )
    assert len(sent) == 1
    assert sent[0]["To"] == "jane@example.com"
    assert "#invite=" in sent[0].get_content()
    with factory() as db:
        email = db.scalar(select(OutboxMessage))
        assert email.status == "SENT"
        assert email.payload == {}
    assert not deliver_one(
        factory, sent.append, "https://portal.example", "mail@example.com"
    )


@pytest.mark.integration
def test_failed_notification_is_retried_without_exposing_error_details(
    environment: tuple[TestClient, sessionmaker],
) -> None:
    from portal.notifications.delivery import deliver_one

    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    client.post(
        "/api/v1/customers",
        headers={"Origin": ORIGIN},
        json={"name": "Jane", "email": "jane@example.com"},
    )

    def fail(message):
        raise OSError("sensitive provider details")

    assert deliver_one(factory, fail, "https://portal.example", "mail@example.com")
    with factory() as db:
        email = db.scalar(select(OutboxMessage))
        assert email.status == "PENDING" and email.attempts == 1
        assert email.next_attempt_at > email.created_at


@pytest.mark.integration
def test_task_table_publication_permissions_and_preserved_actions(
    environment: tuple[TestClient, sessionmaker],
) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    customer = client.post(
        "/api/v1/customers",
        headers={"Origin": ORIGIN},
        json={"name": "Jane", "email": "jane@example.com"},
    ).json()
    cid = customer["id"]
    with factory() as db:
        token = db.scalar(select(OutboxMessage)).payload["token"]
    assert (
        client.post(
            f"/api/v1/customers/{cid}/task-table", headers={"Origin": ORIGIN}
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/customers/{cid}/task-table", headers={"Origin": ORIGIN}
        ).status_code
        == 409
    )
    task = client.post(
        f"/api/v1/customers/{cid}/task-table/tasks",
        headers={"Origin": ORIGIN},
        json={"name": "Call bank", "schedule": "Monthly", "status": "NOT_STARTED"},
    ).json()
    tid = task["id"]
    sign_out(client)
    assert (
        client.post(
            "/api/v1/auth/invitations/accept",
            headers={"Origin": ORIGIN},
            json={"token": token, "password": CUSTOMER_PASSWORD},
        ).status_code
        == 200
    )
    sign_in(client, "jane@example.com", CUSTOMER_PASSWORD)
    assert client.get(f"/api/v1/customers/{cid}/task-table").status_code == 404
    sign_out(client)
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    headers = {"Origin": ORIGIN, "Idempotency-Key": "publish-one"}
    assert (
        client.post(
            f"/api/v1/customers/{cid}/task-table/publications", headers=headers
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/customers/{cid}/task-table/publications", headers=headers
        ).status_code
        == 200
    )
    with factory() as db:
        assert (
            len(
                db.scalars(
                    select(OutboxMessage).where(
                        OutboxMessage.event_type == "CUSTOMER_TASK_TABLE_PUBLISHED"
                    )
                ).all()
            )
            == 1
        )
    sign_out(client)
    sign_in(client, "jane@example.com", CUSTOMER_PASSWORD)
    assert (
        client.get(f"/api/v1/customers/{cid}/task-table").json()["tasks"][0]["name"]
        == "Call bank"
    )
    url = f"/api/v1/customers/{cid}/task-table/tasks/{tid}"
    assert (
        client.patch(
            url, headers={"Origin": ORIGIN}, json={"name": "Changed"}
        ).status_code
        == 403
    )
    assert (
        client.patch(
            url, headers={"Origin": ORIGIN}, json={"actionsTaken": "called"}
        ).status_code
        == 422
    )
    assert (
        client.patch(
            url,
            headers={"Origin": ORIGIN},
            json={"status": "DONE", "actionsTaken": "called"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            url, headers={"Origin": ORIGIN}, json={"status": "IN_PROGRESS"}
        ).json()["actionsTaken"]
        == "called"
    )
    assert (
        client.patch(url, headers={"Origin": ORIGIN}, json={"status": "DONE"}).json()[
            "actionsTaken"
        ]
        == "called"
    )


@pytest.mark.integration
def test_document_submission_replacement_and_access_controls(
    environment: tuple[TestClient, sessionmaker],
) -> None:
    client, factory = environment
    client.app.state.document_scanner = lambda content: True
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    cid = client.post(
        "/api/v1/customers",
        headers={"Origin": ORIGIN},
        json={"name": "Jane", "email": "jane@example.com"},
    ).json()["id"]
    request_id = client.post(
        f"/api/v1/customers/{cid}/document-requests",
        headers={"Origin": ORIGIN},
        json={"name": "Statement", "isRequired": True},
    ).json()["id"]
    with factory() as db:
        token = db.scalar(select(OutboxMessage)).payload["token"]
    sign_out(client)
    client.post(
        "/api/v1/auth/invitations/accept",
        headers={"Origin": ORIGIN},
        json={"token": token, "password": CUSTOMER_PASSWORD},
    )
    sign_in(client, "jane@example.com", CUSTOMER_PASSWORD)
    submission = f"/api/v1/customers/{cid}/document-submissions"
    assert (
        client.post(
            submission, headers={"Origin": ORIGIN, "Idempotency-Key": "empty"}
        ).status_code
        == 409
    )
    upload = f"/api/v1/customers/{cid}/document-requests/{request_id}/documents"
    first = client.post(
        upload,
        headers={"Origin": ORIGIN},
        files={"file": ("statement.pdf", b"%PDF-1.4\\nold\\n%%EOF", "application/pdf")},
    )
    assert first.status_code == 201
    first_id = first.json()["id"]
    headers = {"Origin": ORIGIN, "Idempotency-Key": "first"}
    assert client.post(submission, headers=headers).status_code == 201
    assert client.post(submission, headers=headers).status_code == 201
    second = client.post(
        upload,
        headers={"Origin": ORIGIN},
        data={"replacesDocumentId": first_id},
        files={"file": ("new.pdf", b"%PDF-1.4\\nnew\\n%%EOF", "application/pdf")},
    )
    assert second.status_code == 201
    assert (
        client.get(f"/api/v1/customers/{cid}/documents/{first_id}/download").status_code
        == 200
    )
    assert (
        client.post(
            submission, headers={"Origin": ORIGIN, "Idempotency-Key": "second"}
        ).status_code
        == 201
    )
    assert (
        client.get(f"/api/v1/customers/{cid}/documents/{first_id}/download").status_code
        == 404
    )
    assert client.get(
        f"/api/v1/customers/{cid}/documents/{second.json()['id']}/download"
    ).content.endswith(b"new\\n%%EOF")
    with factory() as db:
        assert (
            len(
                db.scalars(
                    select(OutboxMessage).where(
                        OutboxMessage.event_type == "ADMIN_DOCUMENTS_SUBMITTED"
                    )
                ).all()
            )
            == 2
        )


@pytest.mark.integration
def test_upload_rejects_unapproved_types_and_scanner_failure(
    environment: tuple[TestClient, sessionmaker],
) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    cid = client.post(
        "/api/v1/customers",
        headers={"Origin": ORIGIN},
        json={"name": "Jane", "email": "jane@example.com"},
    ).json()["id"]
    rid = client.post(
        f"/api/v1/customers/{cid}/document-requests",
        headers={"Origin": ORIGIN},
        json={"name": "Statement", "isRequired": True},
    ).json()["id"]
    with factory() as db:
        token = db.scalar(select(OutboxMessage)).payload["token"]
    sign_out(client)
    client.post(
        "/api/v1/auth/invitations/accept",
        headers={"Origin": ORIGIN},
        json={"token": token, "password": CUSTOMER_PASSWORD},
    )
    sign_in(client, "jane@example.com", CUSTOMER_PASSWORD)
    upload = f"/api/v1/customers/{cid}/document-requests/{rid}/documents"
    client.app.state.document_scanner = lambda content: True
    assert (
        client.post(
            upload,
            headers={"Origin": ORIGIN},
            files={"file": ("bad.exe", b"bad", "application/octet-stream")},
        ).status_code
        == 422
    )
    assert (
        client.post(
            upload,
            headers={"Origin": ORIGIN},
            files={"file": ("bad.pdf", b"not a pdf", "application/pdf")},
        ).status_code
        == 422
    )
    client.app.state.document_scanner = None
    assert (
        client.post(
            upload,
            headers={"Origin": ORIGIN},
            files={"file": ("ok.pdf", b"%PDF-1.4\\nx\\n%%EOF", "application/pdf")},
        ).status_code
        == 503
    )


@pytest.mark.integration
def test_password_reset_does_not_reveal_accounts_and_revokes_sessions(
    environment: tuple[TestClient, sessionmaker],
) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    unknown = client.post(
        "/api/v1/auth/password-resets",
        headers={"Origin": ORIGIN},
        json={"email": "nobody@example.com"},
    )
    known = client.post(
        "/api/v1/auth/password-resets",
        headers={"Origin": ORIGIN},
        json={"email": "admin@example.com"},
    )
    assert unknown.status_code == known.status_code == 200
    assert unknown.json() == known.json()
    with factory() as db:
        token = db.scalar(
            select(OutboxMessage).where(OutboxMessage.event_type == "PASSWORD_RESET")
        ).payload["token"]
    changed = client.post(
        "/api/v1/auth/password-resets/confirm",
        headers={"Origin": ORIGIN},
        json={"token": token, "password": "new secure admin password"},
    )
    assert changed.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401
    assert (
        client.post(
            "/api/v1/auth/password-resets/confirm",
            headers={"Origin": ORIGIN},
            json={"token": token, "password": "new secure admin password"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            headers={"Origin": ORIGIN},
            json={"email": "admin@example.com", "password": ADMIN_PASSWORD},
        ).status_code
        == 401
    )
    sign_in(client, "admin@example.com", "new secure admin password")


@pytest.mark.integration
def test_admin_email_changes_only_after_verified_link(
    environment: tuple[TestClient, sessionmaker],
) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    assert (
        client.patch(
            "/api/v1/admin/settings",
            headers={"Origin": ORIGIN},
            json={
                "notificationEmail": "new@example.com",
                "currentPassword": ADMIN_PASSWORD,
            },
        ).status_code
        == 200
    )
    assert (
        client.get("/api/v1/admin/settings").json()["notificationEmail"]
        == "admin@example.com"
    )
    with factory() as db:
        token = db.scalar(
            select(OutboxMessage).where(
                OutboxMessage.event_type == "ADMIN_EMAIL_CHANGE"
            )
        ).payload["token"]
    assert (
        client.post(
            "/api/v1/admin/email-changes/confirm",
            headers={"Origin": ORIGIN},
            json={"token": token},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/auth/me").status_code == 401
    sign_in(client, "new@example.com", ADMIN_PASSWORD)


@pytest.mark.integration
def test_password_reset_email_can_be_delivered(
    environment: tuple[TestClient, sessionmaker],
) -> None:
    from portal.notifications.delivery import deliver_one

    client, factory = environment
    client.post(
        "/api/v1/auth/password-resets",
        headers={"Origin": ORIGIN},
        json={"email": "admin@example.com"},
    )
    sent = []
    assert deliver_one(factory, sent.append, ORIGIN, "mail@example.com")
    assert len(sent) == 1 and "#reset=" in sent[0].get_content()
