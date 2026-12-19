from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from portal.notifications.models import OutboxMessage

ORIGIN = "https://portal.example"
ADMIN_PASSWORD = "correct horse battery staple"
CUSTOMER_PASSWORD = "customer password long enough"


def sign_in(client: TestClient, email: str, password: str) -> None:
    response = client.post(
        "/api/v1/auth/login",
        headers={"Origin": ORIGIN},
        json={"email": email, "password": password},
    )
    assert response.status_code == 200


def sign_out(client: TestClient) -> None:
    response = client.post("/api/v1/auth/logout", headers={"Origin": ORIGIN})
    assert response.status_code == 200


def create_active_customer(
    client: TestClient, factory: sessionmaker, name: str, email: str
) -> str:
    """As the signed-in admin: create a customer and activate their account."""
    created = client.post(
        "/api/v1/customers",
        headers={"Origin": ORIGIN},
        json={"name": name, "email": email},
    )
    assert created.status_code == 201
    with factory() as db:
        token = db.scalars(
            select(OutboxMessage)
            .where(
                OutboxMessage.recipient == email,
                OutboxMessage.event_type == "CUSTOMER_INVITED",
            )
            .order_by(OutboxMessage.created_at.desc())
        ).first()
        assert token is not None
        invitation_token = token.payload["token"]
    accepted = client.post(
        "/api/v1/auth/invitations/accept",
        headers={"Origin": ORIGIN},
        json={"token": invitation_token, "password": CUSTOMER_PASSWORD},
    )
    assert accepted.status_code == 200
    return created.json()["id"]
