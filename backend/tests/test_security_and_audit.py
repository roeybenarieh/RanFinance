import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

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
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from portal.audit import AuditEvent
from portal.auth.models import AdminSession
from portal.maintenance import purge_expired
from portal.notifications.models import OutboxMessage

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF\n"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
Environment = tuple[TestClient, sessionmaker]


def post(client: TestClient, path: str, **kwargs):
    headers = {"Origin": ORIGIN, **kwargs.pop("headers", {})}
    return client.post(f"/api/v1{path}", headers=headers, **kwargs)


@pytest.mark.integration
def test_every_state_changing_route_rejects_foreign_and_missing_origin(
    environment: Environment,
) -> None:
    client, _ = environment
    operations = [
        (method.upper(), template)
        for template, methods in client.app.openapi()["paths"].items()
        for method in methods
        if method.upper() in UNSAFE_METHODS
    ]
    assert len(operations) >= 22
    for method, template in operations:
        path = re.sub(r"\{[^}]+\}", str(uuid4()), template)
        for headers in ({"Origin": "https://attacker.example"}, {}):
            response = client.request(method, path, headers=headers)
            assert response.status_code == 403, (method, template)
            assert response.json()["error"]["code"] == "INVALID_ORIGIN"


@pytest.mark.integration
def test_unexpected_errors_return_a_generic_message(environment: Environment) -> None:
    client, _ = environment

    @client.app.get("/api/v1/boom")
    def boom() -> None:
        raise RuntimeError("secret internal detail")

    quiet = TestClient(client.app, base_url=ORIGIN, raise_server_exceptions=False)
    response = quiet.get("/api/v1/boom")
    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "INTERNAL_ERROR", "message": "Something went wrong."}
    }
    assert "secret" not in response.text


@pytest.mark.integration
def test_customers_cannot_reach_each_others_data(environment: Environment) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    alice = create_active_customer(client, factory, "Alice", "alice@example.com")
    bob = create_active_customer(client, factory, "Bob", "bob@example.com")
    request_id = post(
        client, f"/customers/{bob}/document-requests", json={"name": "Statement"}
    ).json()["id"]
    assert post(client, f"/customers/{bob}/task-table").status_code == 201
    task_id = post(
        client,
        f"/customers/{bob}/task-table/tasks",
        json={"name": "Private task", "schedule": "Soon"},
    ).json()["id"]
    post(
        client,
        f"/customers/{bob}/task-table/publications",
        headers={"Idempotency-Key": "publish-bob"},
    )
    sign_out(client)

    sign_in(client, "bob@example.com", CUSTOMER_PASSWORD)
    upload = client.post(
        f"/api/v1/customers/{bob}/document-requests/{request_id}/documents",
        headers={"Origin": ORIGIN},
        files={"file": ("secret.pdf", PDF, "application/pdf")},
    )
    document_id = upload.json()["id"]
    sign_out(client)

    sign_in(client, "alice@example.com", CUSTOMER_PASSWORD)
    for path in (
        f"/customers/{bob}",
        f"/customers/{bob}/task-table",
        f"/customers/{bob}/document-requests",
        f"/customers/{bob}/document-submissions",
        f"/customers/{bob}/documents/{document_id}/download",
        f"/customers/{alice}/documents/{document_id}/download",
    ):
        assert client.get(f"/api/v1{path}").status_code == 404, path
    assert (
        client.patch(
            f"/api/v1/customers/{alice}/task-table/tasks/{task_id}",
            headers={"Origin": ORIGIN},
            json={"status": "DONE"},
        ).status_code
        == 404
    )
    for upload_path in (
        f"/customers/{bob}/document-requests/{request_id}/documents",
        f"/customers/{alice}/document-requests/{request_id}/documents",
    ):
        response = post(
            client,
            upload_path,
            files={"file": ("mine.pdf", PDF, "application/pdf")},
        )
        assert response.status_code == 404, upload_path
    assert client.get("/api/v1/customers").status_code == 403
    assert (
        post(
            client, "/customers", json={"name": "X", "email": "x@example.com"}
        ).status_code
        == 403
    )


@pytest.mark.integration
def test_audit_trail_records_key_actions_without_secrets(
    environment: Environment,
) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    cid = create_active_customer(client, factory, "Alice", "alice@example.com")
    request_id = post(
        client, f"/customers/{cid}/document-requests", json={"name": "Statement"}
    ).json()["id"]
    post(client, f"/customers/{cid}/task-table")
    task_id = post(
        client,
        f"/customers/{cid}/task-table/tasks",
        json={"name": "Call", "schedule": "Soon"},
    ).json()["id"]
    post(
        client,
        f"/customers/{cid}/task-table/publications",
        headers={"Idempotency-Key": "publish"},
    )
    sign_out(client)
    sign_in(client, "alice@example.com", CUSTOMER_PASSWORD)
    document_id = post(
        client,
        f"/customers/{cid}/document-requests/{request_id}/documents",
        files={"file": ("a.pdf", PDF, "application/pdf")},
    ).json()["id"]
    post(
        client,
        f"/customers/{cid}/document-submissions",
        headers={"Idempotency-Key": "s1"},
    )
    client.patch(
        f"/api/v1/customers/{cid}/task-table/tasks/{task_id}",
        headers={"Origin": ORIGIN},
        json={"status": "DONE"},
    )
    sign_out(client)
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    client.get(f"/api/v1/customers/{cid}/documents/{document_id}/download")

    with factory() as db:
        events = db.scalars(select(AuditEvent).order_by(AuditEvent.occurred_at)).all()
    actions = {event.action for event in events}
    assert {
        "customer.created",
        "customer.activated",
        "auth.signed_in",
        "document_request.created",
        "task_table.created",
        "task.created",
        "task_table.published",
        "document.uploaded",
        "documents.submitted",
        "task.updated",
        "document.downloaded",
    } <= actions
    downloaded = next(
        event for event in events if event.action == "document.downloaded"
    )
    assert (downloaded.actor_role, downloaded.subject_id) == ("ADMIN", document_id)
    stored = " ".join(str(vars(event)) for event in events)
    assert CUSTOMER_PASSWORD not in stored and "PDF" not in stored


@pytest.mark.integration
def test_concurrent_requests_cannot_create_a_second_task_table(
    environment: Environment,
) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    cid = create_active_customer(client, factory, "Alice", "alice@example.com")
    second = TestClient(client.app, base_url=ORIGIN)
    sign_in(second, "admin@example.com", ADMIN_PASSWORD)

    def create(session: TestClient) -> int:
        return post(session, f"/customers/{cid}/task-table").status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(create, [client, second]))
    assert statuses == [201, 409]


@pytest.mark.integration
def test_concurrent_submissions_create_one_record_and_one_email(
    environment: Environment,
) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    cid = create_active_customer(client, factory, "Alice", "alice@example.com")
    request_id = post(
        client, f"/customers/{cid}/document-requests", json={"name": "Statement"}
    ).json()["id"]
    sign_out(client)
    sign_in(client, "alice@example.com", CUSTOMER_PASSWORD)
    post(
        client,
        f"/customers/{cid}/document-requests/{request_id}/documents",
        files={"file": ("a.pdf", PDF, "application/pdf")},
    )
    second = TestClient(client.app, base_url=ORIGIN)
    sign_in(second, "alice@example.com", CUSTOMER_PASSWORD)

    def submit(args: tuple[TestClient, str]) -> int:
        session, key = args
        return post(
            session,
            f"/customers/{cid}/document-submissions",
            headers={"Idempotency-Key": key},
        ).status_code

    # The same intent retried concurrently is replayed; a different intent finds nothing new.
    with ThreadPoolExecutor(max_workers=2) as pool:
        same_key = sorted(pool.map(submit, [(client, "retry"), (second, "retry")]))
    assert same_key == [201, 201]
    assert submit((second, "another-intent")) == 409
    with factory() as db:
        emails = db.scalars(
            select(OutboxMessage).where(
                OutboxMessage.event_type == "ADMIN_DOCUMENTS_SUBMITTED"
            )
        ).all()
    assert len(emails) == 1


@pytest.mark.integration
def test_reusing_an_idempotency_key_for_a_different_request_is_rejected(
    environment: Environment,
) -> None:
    client, factory = environment
    sign_in(client, "admin@example.com", ADMIN_PASSWORD)
    first = create_active_customer(client, factory, "Alice", "alice@example.com")
    other = create_active_customer(client, factory, "Bob", "bob@example.com")
    for cid in (first, other):
        post(client, f"/customers/{cid}/task-table")
        post(
            client,
            f"/customers/{cid}/task-table/tasks",
            json={"name": "T", "schedule": ""},
        )
    headers = {"Idempotency-Key": "same-key"}
    assert (
        post(
            client, f"/customers/{first}/task-table/publications", headers=headers
        ).status_code
        == 200
    )
    # The key is scoped to the operation and customer, so another customer is a different intent.
    assert (
        post(
            client, f"/customers/{other}/task-table/publications", headers=headers
        ).status_code
        == 200
    )
    assert (
        post(client, f"/customers/{first}/task-table/publications").status_code == 422
    )


@pytest.mark.integration
def test_maintenance_removes_only_expired_operational_records(
    environment: Environment,
) -> None:
    _, factory = environment
    now = datetime.now(UTC)
    with factory.begin() as db:
        db.add_all(
            [
                AdminSession(
                    token_digest="a" * 64,
                    admin_id=1,
                    expires_at=now - timedelta(hours=1),
                ),
                AdminSession(
                    token_digest="b" * 64,
                    admin_id=1,
                    expires_at=now + timedelta(hours=1),
                ),
                OutboxMessage(
                    event_type="CUSTOMER_TASKS_UPDATED",
                    recipient="a@example.com",
                    payload={},
                    status="SENT",
                    created_at=now - timedelta(days=120),
                ),
                OutboxMessage(
                    event_type="CUSTOMER_TASKS_UPDATED",
                    recipient="b@example.com",
                    payload={},
                    status="PENDING",
                    created_at=now - timedelta(days=120),
                ),
            ]
        )
    counts = purge_expired(factory)
    assert counts["adminSessions"] == 1
    assert counts["emails"] == 1
    with factory() as db:
        assert db.scalar(
            select(AdminSession).where(AdminSession.token_digest == "b" * 64)
        )
        pending = db.scalars(select(OutboxMessage)).all()
        assert [item.status for item in pending] == ["PENDING"]
