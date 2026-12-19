import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from portal.auth.models import AdminAccount, AdminSession, AuthBase
from portal.auth.service import AdminAlreadyExists, AdminAuth, provision_admin
from portal.main import create_app


@pytest.fixture
def db_factory() -> Iterator[sessionmaker]:
    # A randomly named schema isolates each test in the disposable test DB.
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    schema = f"test_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    isolated_engine = engine.execution_options(schema_translate_map={None: schema})
    AuthBase.metadata.create_all(isolated_engine)
    try:
        yield sessionmaker(bind=isolated_engine)
    finally:
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        engine.dispose()


@pytest.fixture
def client(db_factory: sessionmaker) -> Iterator[TestClient]:
    provision_admin(db_factory, "admin@example.com", "correct horse battery staple")
    app = create_app(
        db_factory=db_factory,
        allowed_origin="https://portal.example",
        secure_cookie=True,
    )
    with TestClient(app, base_url="https://portal.example") as test_client:
        yield test_client


def login(client: TestClient, password: str) -> object:
    return client.post(
        "/api/v1/auth/login",
        headers={"Origin": "https://portal.example"},
        json={"email": "admin@example.com", "password": password},
    )


@pytest.mark.integration
def test_only_one_admin_can_be_provisioned(db_factory: sessionmaker) -> None:
    provision_admin(db_factory, "admin@example.com", "correct horse battery staple")
    with pytest.raises(AdminAlreadyExists):
        provision_admin(db_factory, "another@example.com", "another secure passphrase")


@pytest.mark.integration
def test_admin_can_sign_in_and_sign_out(client: TestClient) -> None:
    assert client.get("/api/v1/auth/me").status_code == 401
    response = login(client, "correct horse battery staple")
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "ADMIN"
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "secure" in cookie
    assert "samesite=lax" in cookie
    assert client.get("/api/v1/auth/me").json()["user"]["email"] == "admin@example.com"
    assert (
        client.post(
            "/api/v1/auth/logout", headers={"Origin": "https://portal.example"}
        ).status_code
        == 200
    )
    assert client.get("/api/v1/auth/me").status_code == 401


@pytest.mark.integration
def test_wrong_password_and_unknown_email_are_indistinguishable(
    client: TestClient,
) -> None:
    wrong_password = login(client, "wrong password")
    unknown_email = client.post(
        "/api/v1/auth/login",
        headers={"Origin": "https://portal.example"},
        json={"email": "nobody@example.com", "password": "wrong password"},
    )
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


@pytest.mark.integration
def test_cross_origin_requests_cannot_log_in_or_log_out(client: TestClient) -> None:
    assert (
        client.post(
            "/api/v1/auth/login",
            headers={"Origin": "https://attacker.example"},
            json={
                "email": "admin@example.com",
                "password": "correct horse battery staple",
            },
        ).status_code
        == 403
    )
    assert login(client, "correct horse battery staple").status_code == 200
    assert (
        client.post(
            "/api/v1/auth/logout", headers={"Origin": "https://attacker.example"}
        ).status_code
        == 403
    )
    assert client.get("/api/v1/auth/me").status_code == 200


@pytest.mark.integration
def test_login_attempts_are_rate_limited(client: TestClient) -> None:
    for _ in range(10):
        assert login(client, "wrong password").status_code == 401
    assert login(client, "wrong password").status_code == 429


@pytest.mark.integration
def test_session_secrets_are_hashed_and_logout_revokes_stolen_token(
    client: TestClient, db_factory: sessionmaker
) -> None:
    assert login(client, "correct horse battery staple").status_code == 200
    token = client.cookies.get("portal_session")
    assert token is not None
    with db_factory() as db:
        account = db.get(AdminAccount, 1)
        stored_session = db.scalar(select(AdminSession))
        assert (
            account is not None
            and account.password_hash != "correct horse battery staple"
        )
        assert stored_session is not None and stored_session.token_digest != token
    assert (
        client.post(
            "/api/v1/auth/logout", headers={"Origin": "https://portal.example"}
        ).status_code
        == 200
    )
    client.cookies.set("portal_session", token, domain="portal.example", path="/")
    assert client.get("/api/v1/auth/me").status_code == 401


@pytest.mark.integration
def test_expired_sessions_cannot_authenticate(
    client: TestClient, db_factory: sessionmaker
) -> None:
    assert login(client, "correct horse battery staple").status_code == 200
    with db_factory.begin() as db:
        db.execute(
            update(AdminSession).values(
                expires_at=datetime.now(UTC) - timedelta(seconds=1)
            )
        )
    assert client.get("/api/v1/auth/me").status_code == 401


@pytest.mark.integration
def test_concurrent_login_attempt_limit_is_shared(db_factory: sessionmaker) -> None:
    service = AdminAuth(db_factory)
    with ThreadPoolExecutor(max_workers=20) as executor:
        outcomes = list(executor.map(service.allow_login_attempt, ["192.0.2.1"] * 20))
    assert outcomes.count(True) == 10
    assert outcomes.count(False) == 10


@pytest.mark.integration
def test_concurrent_admin_provisioning_creates_only_one_account(
    db_factory: sessionmaker,
) -> None:
    def attempt(email: str) -> str:
        try:
            provision_admin(db_factory, email, "correct horse battery staple")
            return "created"
        except AdminAlreadyExists:
            return "exists"

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(attempt, ["one@example.com", "two@example.com"]))
    assert sorted(outcomes) == ["created", "exists"]


@pytest.mark.integration
def test_setup_command_reads_password_without_echoing_it(
    db_factory: sessionmaker,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    import sys

    from portal import setup_admin

    answers = iter(["correct horse battery staple", "correct horse battery staple"])
    monkeypatch.setenv("DATABASE_URL", "configured-test-database")
    monkeypatch.setattr(sys, "argv", ["setup_admin", "--email", "admin@example.com"])
    monkeypatch.setattr(setup_admin.getpass, "getpass", lambda prompt: next(answers))
    monkeypatch.setattr(
        setup_admin, "create_engine", lambda url, **kwargs: db_factory.kw["bind"]
    )

    setup_admin.main()

    with db_factory() as db:
        assert db.get(AdminAccount, 1) is not None
    captured = capsys.readouterr()
    assert "correct horse battery staple" not in captured.out + captured.err


@pytest.mark.integration
def test_operator_can_reset_the_admin_password_and_end_sessions(
    client: TestClient, db_factory: sessionmaker, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    from portal import setup_admin

    assert login(client, "correct horse battery staple").status_code == 200
    answers = iter(["a brand new admin passphrase"] * 2)
    monkeypatch.setenv("DATABASE_URL", "configured-test-database")
    monkeypatch.setattr(sys, "argv", ["setup_admin", "--reset-password"])
    monkeypatch.setattr(setup_admin.getpass, "getpass", lambda prompt: next(answers))
    monkeypatch.setattr(
        setup_admin, "create_engine", lambda url, **kwargs: db_factory.kw["bind"]
    )

    setup_admin.main()

    assert client.get("/api/v1/auth/me").status_code == 401
    assert login(client, "correct horse battery staple").status_code == 401
    assert login(client, "a brand new admin passphrase").status_code == 200


@pytest.mark.integration
def test_session_endpoint_reports_optional_identity(client: TestClient) -> None:
    anonymous = client.get("/api/v1/auth/session")
    assert anonymous.status_code == 200
    assert anonymous.json() == {"user": None}
    assert login(client, "correct horse battery staple").status_code == 200
    assert client.get("/api/v1/auth/session").json()["user"]["role"] == "ADMIN"
