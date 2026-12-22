from concurrent.futures import ThreadPoolExecutor, TimeoutError
from threading import Event
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from helpers import (
    ADMIN_PASSWORD,
    CUSTOMER_PASSWORD,
    ORIGIN,
    create_active_customer,
    sign_in,
    sign_out,
)
from sqlalchemy import event, select

from portal.audit import AuditEvent
from portal.auth import recovery
from portal.auth import service as auth_service
from portal.auth.models import SecurityToken
from portal.customers import service as customer_service
from portal.customers.models import CustomerAccount, CustomerSession, Invitation
from portal.customers.service import CustomerModel, Customers
from portal.notifications.models import OutboxMessage
from portal.workflows import documents, tasks
from portal.workflows.models import (
    Document,
    DocumentRequest,
    DocumentSubmission,
    IdempotencyRecord,
    Task,
    TaskTable,
)

PDF = b"%PDF-1.4\nstatement\n%%EOF"


def run_during_deletion(client, customer_id, started, resume, operation, monkeypatch):
    """Start deletion while a customer operation holds its transaction open."""
    deletion_started = Event()
    original_delete = Customers.delete

    def mark_deletion(*args, **kwargs):
        deletion_started.set()
        return original_delete(*args, **kwargs)

    monkeypatch.setattr(Customers, "delete", mark_deletion)
    with ThreadPoolExecutor(max_workers=2) as pool:
        active = pool.submit(operation)
        try:
            assert started.wait(10)
            deletion = pool.submit(
                client.delete,
                f"/api/v1/customers/{customer_id}",
                headers={"Origin": ORIGIN},
            )
            assert deletion_started.wait(10)
            try:
                deletion.result(timeout=0.5)
            except TimeoutError:
                pass
        finally:
            resume.set()
        response = active.result(timeout=10)
        assert deletion.result(timeout=10).status_code == 200
        return response


@pytest.mark.integration
def test_admin_removes_submitted_document_without_losing_pending_replacement(
    environment,
) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    customer_id = create_active_customer(client, factory, "Alice", "alice@example.com")
    other_id = create_active_customer(client, factory, "Bob", "bob@example.com")
    request_id = client.post(
        f"/api/v1/customers/{customer_id}/document-requests",
        headers={"Origin": ORIGIN},
        json={"name": "Statement"},
    ).json()["id"]
    upload_url = (
        f"/api/v1/customers/{customer_id}/document-requests/{request_id}/documents"
    )
    submission_url = f"/api/v1/customers/{customer_id}/document-submissions"
    sign_out(client)
    sign_in(client, "alice@example.com", CUSTOMER_PASSWORD)

    def upload(replaces_id: str | None = None) -> str:
        response = client.post(
            upload_url,
            headers={"Origin": ORIGIN},
            data={"replacesDocumentId": replaces_id} if replaces_id else {},
            files={"file": ("statement.pdf", PDF, "application/pdf")},
        )
        assert response.status_code == 201
        return response.json()["id"]

    old_id = upload()
    assert (
        client.post(
            submission_url,
            headers={"Origin": ORIGIN, "Idempotency-Key": "first"},
        ).status_code
        == 201
    )
    current_id = upload(old_id)
    assert (
        client.post(
            submission_url,
            headers={"Origin": ORIGIN, "Idempotency-Key": "second"},
        ).status_code
        == 201
    )
    pending_id = upload(current_id)
    current_url = f"/api/v1/customers/{customer_id}/documents/{current_id}"
    assert client.delete(current_url, headers={"Origin": ORIGIN}).status_code == 404

    sign_out(client)
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    for url in (
        f"/api/v1/customers/{customer_id}/documents/{old_id}",
        f"/api/v1/customers/{customer_id}/documents/{pending_id}",
        f"/api/v1/customers/{other_id}/documents/{current_id}",
    ):
        assert client.delete(url, headers={"Origin": ORIGIN}).status_code == 404
    assert client.delete(current_url).status_code == 403
    assert client.delete(current_url, headers={"Origin": ORIGIN}).status_code == 200
    assert client.get(f"{current_url}/download").status_code == 404
    assert client.delete(current_url, headers={"Origin": ORIGIN}).status_code == 404

    with factory() as db:
        assert db.get(Document, UUID(current_id)) is None
        assert db.get(Document, UUID(old_id)) is not None
        event = db.scalar(
            select(AuditEvent).where(
                AuditEvent.action == "document.deleted",
                AuditEvent.subject_id == current_id,
            )
        )
        assert event is not None and event.actor_role == "ADMIN"

    sign_out(client)
    sign_in(client, "alice@example.com", CUSTOMER_PASSWORD)
    documents = client.get(f"/api/v1/customers/{customer_id}/document-requests").json()[
        "data"
    ][0]["documents"]
    assert [document["id"] for document in documents] == [pending_id]
    assert documents[0]["replacesDocumentId"] is None
    assert (
        client.post(
            submission_url,
            headers={"Origin": ORIGIN, "Idempotency-Key": "third"},
        ).status_code
        == 201
    )
    assert (
        client.get(
            f"/api/v1/customers/{customer_id}/documents/{pending_id}/download"
        ).content
        == PDF
    )


@pytest.mark.integration
def test_admin_deletes_customer_and_all_associated_live_data(environment) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    customer_id = create_active_customer(client, factory, "Alice", "alice@example.com")
    other_id = create_active_customer(client, factory, "Bob", "bob@example.com")
    customer_uuid = UUID(customer_id)
    base = f"/api/v1/customers/{customer_id}"
    other_base = f"/api/v1/customers/{other_id}"
    request_id = client.post(
        f"{base}/document-requests",
        headers={"Origin": ORIGIN},
        json={"name": "Statement"},
    ).json()["id"]
    assert (
        client.post(f"{base}/task-table", headers={"Origin": ORIGIN}).status_code == 201
    )
    task_id = client.post(
        f"{base}/task-table/tasks",
        headers={"Origin": ORIGIN},
        json={"name": "Call bank", "schedule": "Monthly"},
    ).json()["id"]
    assert (
        client.post(
            f"{base}/task-table/publications",
            headers={"Origin": ORIGIN, "Idempotency-Key": "publish"},
        ).status_code
        == 200
    )
    other_request_id = client.post(
        f"{other_base}/document-requests",
        headers={"Origin": ORIGIN},
        json={"name": "Other statement"},
    ).json()["id"]
    assert (
        client.post(f"{other_base}/task-table", headers={"Origin": ORIGIN}).status_code
        == 201
    )
    other_task_id = client.post(
        f"{other_base}/task-table/tasks",
        headers={"Origin": ORIGIN},
        json={"name": "Other task", "schedule": "Monthly"},
    ).json()["id"]
    assert (
        client.post(
            f"{other_base}/task-table/publications",
            headers={"Origin": ORIGIN, "Idempotency-Key": "publish"},
        ).status_code
        == 200
    )
    with TestClient(client.app, base_url=ORIGIN) as other:
        sign_in(other, "bob@example.com", CUSTOMER_PASSWORD)
        other_document_id = other.post(
            f"{other_base}/document-requests/{other_request_id}/documents",
            headers={"Origin": ORIGIN},
            files={"file": ("other.pdf", PDF, "application/pdf")},
        ).json()["id"]

    with TestClient(client.app, base_url=ORIGIN) as customer:
        assert customer.delete(base, headers={"Origin": ORIGIN}).status_code == 401
        sign_in(customer, "alice@example.com", CUSTOMER_PASSWORD)
        upload_url = f"{base}/document-requests/{request_id}/documents"
        first_id = customer.post(
            upload_url,
            headers={"Origin": ORIGIN},
            files={"file": ("first.pdf", PDF, "application/pdf")},
        ).json()["id"]
        assert (
            customer.post(
                f"{base}/document-submissions",
                headers={"Origin": ORIGIN, "Idempotency-Key": "submit"},
            ).status_code
            == 201
        )
        current_id = customer.post(
            upload_url,
            headers={"Origin": ORIGIN},
            data={"replacesDocumentId": first_id},
            files={"file": ("current.pdf", PDF, "application/pdf")},
        ).json()["id"]
        assert (
            customer.post(
                f"{base}/document-submissions",
                headers={"Origin": ORIGIN, "Idempotency-Key": "submit-second"},
            ).status_code
            == 201
        )
        pending_id = customer.post(
            upload_url,
            headers={"Origin": ORIGIN},
            data={"replacesDocumentId": current_id},
            files={"file": ("pending.pdf", PDF, "application/pdf")},
        ).json()["id"]
        assert (
            client.post(
                "/api/v1/auth/password-resets",
                headers={"Origin": ORIGIN},
                json={"email": "alice@example.com"},
            ).status_code
            == 200
        )
        with factory() as db:
            invitation = db.scalar(
                select(OutboxMessage).where(
                    OutboxMessage.subject_id == customer_id,
                    OutboxMessage.event_type == "CUSTOMER_INVITED",
                )
            )
            invitation_token = invitation.payload["token"]
            reset = db.scalar(
                select(OutboxMessage).where(
                    OutboxMessage.subject_id == customer_id,
                    OutboxMessage.event_type == "PASSWORD_RESET",
                )
            )
            reset_token = reset.payload["token"]
        assert customer.delete(base, headers={"Origin": ORIGIN}).status_code == 403
        assert client.delete(base).status_code == 403
        assert client.delete(base, headers={"Origin": ORIGIN}).status_code == 200
        assert client.delete(base, headers={"Origin": ORIGIN}).status_code == 404
        assert customer.get("/api/v1/auth/session").json()["user"] is None
        assert (
            customer.post(
                "/api/v1/auth/password-resets/confirm",
                headers={"Origin": ORIGIN},
                json={"token": reset_token, "password": CUSTOMER_PASSWORD},
            ).status_code
            == 409
        )
        assert (
            customer.post(
                "/api/v1/auth/invitations/accept",
                headers={"Origin": ORIGIN},
                json={"token": invitation_token, "password": CUSTOMER_PASSWORD},
            ).status_code
            == 409
        )

    with factory() as db:
        assert db.get(CustomerModel, customer_uuid) is None
        assert db.get(CustomerAccount, customer_uuid) is None
        assert db.get(CustomerAccount, UUID(other_id)) is not None
        assert (
            db.scalar(
                select(CustomerSession).where(
                    CustomerSession.customer_id == customer_uuid
                )
            )
            is None
        )
        assert (
            db.scalar(select(Invitation).where(Invitation.customer_id == customer_uuid))
            is None
        )
        assert (
            db.scalar(
                select(SecurityToken).where(
                    SecurityToken.account_role == "CUSTOMER",
                    SecurityToken.account_id == customer_id,
                )
            )
            is None
        )
        assert (
            db.scalar(
                select(OutboxMessage).where(OutboxMessage.subject_id == customer_id)
            )
            is None
        )
        assert (
            db.scalar(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.operation.in_(
                        [f"publish:{customer_id}", f"submit:{customer_id}"]
                    )
                )
            )
            is None
        )
        assert (
            db.scalar(select(TaskTable).where(TaskTable.customer_id == customer_uuid))
            is None
        )
        assert db.get(Task, UUID(task_id)) is None
        assert db.get(DocumentRequest, UUID(request_id)) is None
        assert db.get(Document, UUID(first_id)) is None
        assert db.get(Document, UUID(current_id)) is None
        assert db.get(Document, UUID(pending_id)) is None
        assert db.get(Task, UUID(other_task_id)) is not None
        assert db.get(Document, UUID(other_document_id)) is not None
        assert (
            db.scalar(select(OutboxMessage).where(OutboxMessage.subject_id == other_id))
            is not None
        )
        assert (
            db.scalar(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.operation == f"publish:{other_id}"
                )
            )
            is not None
        )
        assert (
            db.scalar(
                select(DocumentSubmission).where(
                    DocumentSubmission.customer_id == customer_uuid
                )
            )
            is None
        )
        event = db.scalar(
            select(AuditEvent).where(
                AuditEvent.action == "customer.deleted",
                AuditEvent.subject_id == customer_id,
            )
        )
        assert event is not None and event.actor_role == "ADMIN"

    assert client.get(f"/api/v1/customers/{other_id}").status_code == 200
    assert (
        client.post(
            f"{base}/task-table/publications",
            headers={"Origin": ORIGIN, "Idempotency-Key": "publish"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"{other_base}/task-table/publications",
            headers={"Origin": ORIGIN, "Idempotency-Key": "publish"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/customers",
            headers={"Origin": ORIGIN},
            json={"name": "Alice again", "email": "alice@example.com"},
        ).status_code
        == 201
    )


@pytest.mark.integration
def test_deleting_invited_customer_invalidates_unused_invitation(environment) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    customer_id = client.post(
        "/api/v1/customers",
        headers={"Origin": ORIGIN},
        json={"name": "Alice", "email": "alice@example.com"},
    ).json()["id"]
    with factory() as db:
        message = db.scalar(
            select(OutboxMessage).where(OutboxMessage.subject_id == customer_id)
        )
        token = message.payload["token"]

    assert (
        client.delete(
            f"/api/v1/customers/{customer_id}", headers={"Origin": ORIGIN}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/auth/invitations/accept",
            headers={"Origin": ORIGIN},
            json={"token": token, "password": CUSTOMER_PASSWORD},
        ).status_code
        == 409
    )
    with factory() as db:
        assert db.get(CustomerAccount, UUID(customer_id)) is None
        assert (
            db.scalar(
                select(OutboxMessage).where(OutboxMessage.subject_id == customer_id)
            )
            is None
        )


@pytest.mark.integration
def test_customer_deletion_serializes_with_password_reset_request(
    environment, monkeypatch
) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    customer_id = create_active_customer(client, factory, "Alice", "alice@example.com")
    reset_started, resume_reset = Event(), Event()
    original_issue = recovery.issue_token

    def pause_reset(*args, **kwargs):
        reset_started.set()
        assert resume_reset.wait(10)
        return original_issue(*args, **kwargs)

    monkeypatch.setattr(recovery, "issue_token", pause_reset)
    with TestClient(client.app, base_url=ORIGIN) as requester:
        response = run_during_deletion(
            client,
            customer_id,
            reset_started,
            resume_reset,
            lambda: requester.post(
                "/api/v1/auth/password-resets",
                headers={"Origin": ORIGIN},
                json={"email": "alice@example.com"},
            ),
            monkeypatch,
        )
        assert response.status_code == 200

    with factory() as db:
        assert (
            db.scalar(
                select(SecurityToken).where(SecurityToken.account_id == customer_id)
            )
            is None
        )
        assert (
            db.scalar(
                select(OutboxMessage).where(OutboxMessage.subject_id == customer_id)
            )
            is None
        )


@pytest.mark.integration
def test_customer_deletion_serializes_with_document_submission(
    environment, monkeypatch
):
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    customer_id = create_active_customer(client, factory, "Alice", "alice@example.com")
    base = f"/api/v1/customers/{customer_id}"
    request_id = client.post(
        f"{base}/document-requests",
        headers={"Origin": ORIGIN},
        json={"name": "Statement"},
    ).json()["id"]
    submission_started, resume_submission = Event(), Event()
    original_claim = documents.claim

    def pause_submission(*args, **kwargs):
        result = original_claim(*args, **kwargs)
        submission_started.set()
        assert resume_submission.wait(10)
        return result

    with TestClient(client.app, base_url=ORIGIN) as customer:
        sign_in(customer, "alice@example.com", CUSTOMER_PASSWORD)
        assert (
            customer.post(
                f"{base}/document-requests/{request_id}/documents",
                headers={"Origin": ORIGIN},
                files={"file": ("statement.pdf", PDF, "application/pdf")},
            ).status_code
            == 201
        )
        monkeypatch.setattr(documents, "claim", pause_submission)
        response = run_during_deletion(
            client,
            customer_id,
            submission_started,
            resume_submission,
            lambda: customer.post(
                f"{base}/document-submissions",
                headers={"Origin": ORIGIN, "Idempotency-Key": "submit"},
            ),
            monkeypatch,
        )
        assert response.status_code == 201

    with factory() as db:
        assert db.get(CustomerAccount, UUID(customer_id)) is None
        assert (
            db.scalar(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.operation == f"submit:{customer_id}"
                )
            )
            is None
        )
        assert (
            db.scalar(
                select(OutboxMessage).where(OutboxMessage.subject_id == customer_id)
            )
            is None
        )


@pytest.mark.integration
@pytest.mark.parametrize(
    ("endpoint", "module"),
    [
        ("task-table/publications", tasks),
        ("task-table/notifications", tasks),
        ("document-requests/notifications", documents),
    ],
)
def test_customer_deletion_serializes_with_admin_notifications(
    environment, monkeypatch, endpoint, module
):
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    customer_id = create_active_customer(client, factory, "Alice", "alice@example.com")
    base = f"/api/v1/customers/{customer_id}"
    client.post(
        f"{base}/document-requests",
        headers={"Origin": ORIGIN},
        json={"name": "Statement"},
    )
    client.post(f"{base}/task-table", headers={"Origin": ORIGIN})
    client.post(
        f"{base}/task-table/tasks",
        headers={"Origin": ORIGIN},
        json={"name": "Call bank", "schedule": "Monthly"},
    )
    if endpoint == "task-table/notifications":
        assert (
            client.post(
                f"{base}/task-table/publications",
                headers={"Origin": ORIGIN, "Idempotency-Key": "publish"},
            ).status_code
            == 200
        )

    notification_started, resume_notification = Event(), Event()
    original_claim = module.claim

    def pause_notification(*args, **kwargs):
        result = original_claim(*args, **kwargs)
        notification_started.set()
        assert resume_notification.wait(10)
        return result

    monkeypatch.setattr(module, "claim", pause_notification)
    with TestClient(client.app, base_url=ORIGIN) as admin:
        admin.cookies.update(client.cookies)
        response = run_during_deletion(
            client,
            customer_id,
            notification_started,
            resume_notification,
            lambda: admin.post(
                f"{base}/{endpoint}",
                headers={"Origin": ORIGIN, "Idempotency-Key": "concurrent"},
            ),
            monkeypatch,
        )
        assert response.status_code == 200

    with factory() as db:
        assert (
            db.scalar(
                select(OutboxMessage).where(OutboxMessage.subject_id == customer_id)
            )
            is None
        )
        assert (
            db.scalar(
                select(IdempotencyRecord).where(IdempotencyRecord.key == "concurrent")
            )
            is None
        )


@pytest.mark.integration
def test_customer_deletion_serializes_with_password_reset_confirmation(
    environment, monkeypatch
) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    customer_id = create_active_customer(client, factory, "Alice", "alice@example.com")
    client.post(
        "/api/v1/auth/password-resets",
        headers={"Origin": ORIGIN},
        json={"email": "alice@example.com"},
    )
    with factory() as db:
        message = db.scalar(
            select(OutboxMessage).where(
                OutboxMessage.subject_id == customer_id,
                OutboxMessage.event_type == "PASSWORD_RESET",
            )
        )
        token = message.payload["token"]
    confirmation_started, resume_confirmation = Event(), Event()
    original_token = recovery.token_or_conflict

    def pause_confirmation(*args, **kwargs):
        result = original_token(*args, **kwargs)
        confirmation_started.set()
        assert resume_confirmation.wait(10)
        return result

    monkeypatch.setattr(recovery, "token_or_conflict", pause_confirmation)
    with TestClient(client.app, base_url=ORIGIN) as requester:
        response = run_during_deletion(
            client,
            customer_id,
            confirmation_started,
            resume_confirmation,
            lambda: requester.post(
                "/api/v1/auth/password-resets/confirm",
                headers={"Origin": ORIGIN},
                json={"token": token, "password": CUSTOMER_PASSWORD},
            ),
            monkeypatch,
        )
        assert response.status_code == 200

    with factory() as db:
        assert db.get(CustomerAccount, UUID(customer_id)) is None
        assert (
            db.scalar(
                select(SecurityToken).where(SecurityToken.account_id == customer_id)
            )
            is None
        )


@pytest.mark.integration
def test_customer_deletion_serializes_with_invitation_acceptance(
    environment, monkeypatch
) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    customer_id = client.post(
        "/api/v1/customers",
        headers={"Origin": ORIGIN},
        json={"name": "Alice", "email": "alice@example.com"},
    ).json()["id"]
    with factory() as db:
        invitation = db.scalar(
            select(OutboxMessage).where(OutboxMessage.subject_id == customer_id)
        )
        token = invitation.payload["token"]

    invitation_locked, resume_invitation = Event(), Event()

    def pause_invitation(conn, cursor, statement, parameters, context, executemany):
        if "customer_invitations" in statement and "FOR UPDATE" in statement:
            invitation_locked.set()
            assert resume_invitation.wait(10)

    engine = factory.kw["bind"]
    event.listen(engine, "after_cursor_execute", pause_invitation)
    try:
        with TestClient(client.app, base_url=ORIGIN) as requester:
            response = run_during_deletion(
                client,
                customer_id,
                invitation_locked,
                resume_invitation,
                lambda: requester.post(
                    "/api/v1/auth/invitations/accept",
                    headers={"Origin": ORIGIN},
                    json={"token": token, "password": CUSTOMER_PASSWORD},
                ),
                monkeypatch,
            )
            assert response.status_code == 200
    finally:
        event.remove(engine, "after_cursor_execute", pause_invitation)

    with factory() as db:
        assert db.get(CustomerAccount, UUID(customer_id)) is None
        assert (
            db.scalar(
                select(Invitation).where(Invitation.customer_id == UUID(customer_id))
            )
            is None
        )


@pytest.mark.integration
def test_customer_deletion_serializes_with_sign_in(environment, monkeypatch) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    customer_id = create_active_customer(client, factory, "Alice", "alice@example.com")
    sign_in_started, resume_sign_in = Event(), Event()
    original_verify = auth_service.password_hash.verify_and_update

    def pause_sign_in(*args, **kwargs):
        sign_in_started.set()
        assert resume_sign_in.wait(10)
        return original_verify(*args, **kwargs)

    monkeypatch.setattr(auth_service.password_hash, "verify_and_update", pause_sign_in)
    with TestClient(client.app, base_url=ORIGIN) as customer:
        response = run_during_deletion(
            client,
            customer_id,
            sign_in_started,
            resume_sign_in,
            lambda: customer.post(
                "/api/v1/auth/login",
                headers={"Origin": ORIGIN},
                json={"email": "alice@example.com", "password": CUSTOMER_PASSWORD},
            ),
            monkeypatch,
        )
        assert response.status_code == 200
        assert customer.get("/api/v1/auth/session").json()["user"] is None

    with factory() as db:
        assert (
            db.scalar(
                select(CustomerSession).where(
                    CustomerSession.customer_id == UUID(customer_id)
                )
            )
            is None
        )


@pytest.mark.integration
def test_existing_task_deletion_is_admin_only_and_customer_scoped(environment) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    customer_id = create_active_customer(client, factory, "Alice", "alice@example.com")
    other_id = create_active_customer(client, factory, "Bob", "bob@example.com")
    base = f"/api/v1/customers/{customer_id}/task-table"
    assert client.post(base, headers={"Origin": ORIGIN}).status_code == 201
    task_id = client.post(
        f"{base}/tasks",
        headers={"Origin": ORIGIN},
        json={"name": "Call bank", "schedule": "Monthly"},
    ).json()["id"]
    url = f"{base}/tasks/{task_id}"
    with TestClient(client.app, base_url=ORIGIN) as customer:
        assert customer.delete(url, headers={"Origin": ORIGIN}).status_code == 401
        sign_in(customer, "alice@example.com", CUSTOMER_PASSWORD)
        assert customer.delete(url, headers={"Origin": ORIGIN}).status_code == 403
    assert (
        client.delete(
            f"/api/v1/customers/{other_id}/task-table/tasks/{task_id}",
            headers={"Origin": ORIGIN},
        ).status_code
        == 404
    )
    assert client.delete(url).status_code == 403
    assert client.delete(url, headers={"Origin": ORIGIN}).status_code == 200
    assert client.delete(url, headers={"Origin": ORIGIN}).status_code == 404
    assert client.get(base).json()["tasks"] == []
    with factory() as db:
        assert db.get(Task, UUID(task_id)) is None
        event_record = db.scalar(
            select(AuditEvent).where(
                AuditEvent.action == "task.deleted", AuditEvent.subject_id == task_id
            )
        )
        assert event_record is not None and event_record.actor_role == "ADMIN"


@pytest.mark.integration
def test_customer_can_still_remove_their_pending_upload(environment) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    customer_id = create_active_customer(client, factory, "Alice", "alice@example.com")
    base = f"/api/v1/customers/{customer_id}"
    request_id = client.post(
        f"{base}/document-requests",
        headers={"Origin": ORIGIN},
        json={"name": "Statement"},
    ).json()["id"]
    with TestClient(client.app, base_url=ORIGIN) as customer:
        sign_in(customer, "alice@example.com", CUSTOMER_PASSWORD)
        document_id = customer.post(
            f"{base}/document-requests/{request_id}/documents",
            headers={"Origin": ORIGIN},
            files={"file": ("statement.pdf", PDF, "application/pdf")},
        ).json()["id"]
        url = f"{base}/documents/{document_id}"
        assert client.delete(url, headers={"Origin": ORIGIN}).status_code == 404
        response = customer.delete(url, headers={"Origin": ORIGIN})
        assert response.status_code == 200
        assert response.json() == {"message": "Pending document removed."}
    with factory() as db:
        assert db.get(Document, UUID(document_id)) is None
        event_record = db.scalar(
            select(AuditEvent).where(
                AuditEvent.action == "document.pending_removed",
                AuditEvent.subject_id == document_id,
            )
        )
        assert event_record is not None and event_record.actor_role == "CUSTOMER"


@pytest.mark.integration
@pytest.mark.parametrize(
    "endpoint",
    [
        "task-table/publications",
        "task-table/notifications",
        "document-requests/notifications",
    ],
)
@pytest.mark.parametrize("key", [None, "x" * 129])
def test_admin_workflows_validate_idempotency_key_before_missing_customer(
    environment, endpoint, key
):
    client, _ = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    missing_id = "00000000-0000-4000-8000-000000000001"
    headers = {"Origin": ORIGIN}
    if key is not None:
        headers["Idempotency-Key"] = key
    response = client.post(
        f"/api/v1/customers/{missing_id}/{endpoint}", headers=headers
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"


@pytest.mark.integration
def test_failed_customer_deletion_rolls_back_every_change(environment, monkeypatch):
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    customer_id = create_active_customer(client, factory, "Alice", "alice@example.com")
    base = f"/api/v1/customers/{customer_id}"
    request_id = client.post(
        f"{base}/document-requests",
        headers={"Origin": ORIGIN},
        json={"name": "Statement"},
    ).json()["id"]
    with TestClient(client.app, base_url=ORIGIN) as customer:
        sign_in(customer, "alice@example.com", CUSTOMER_PASSWORD)
        document_id = customer.post(
            f"{base}/document-requests/{request_id}/documents",
            headers={"Origin": ORIGIN},
            files={"file": ("statement.pdf", PDF, "application/pdf")},
        ).json()["id"]

        original_record = customer_service.audit.record

        def fail_deletion_audit(db, actor_role, actor_id, action, *args):
            if action == "customer.deleted":
                raise RuntimeError("injected audit failure")
            return original_record(db, actor_role, actor_id, action, *args)

        monkeypatch.setattr(customer_service.audit, "record", fail_deletion_audit)
        with pytest.raises(RuntimeError, match="injected audit failure"):
            client.delete(base, headers={"Origin": ORIGIN})
        assert customer.get("/api/v1/auth/session").json()["user"] is not None

    with factory() as db:
        assert db.get(CustomerModel, UUID(customer_id)) is not None
        assert db.get(CustomerAccount, UUID(customer_id)) is not None
        assert db.get(Document, UUID(document_id)) is not None
        assert (
            db.scalar(
                select(OutboxMessage).where(OutboxMessage.subject_id == customer_id)
            )
            is not None
        )
        assert (
            db.scalar(
                select(AuditEvent).where(
                    AuditEvent.action == "customer.deleted",
                    AuditEvent.subject_id == customer_id,
                )
            )
            is None
        )
