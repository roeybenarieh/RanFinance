"""Admin authentication with persistent sessions and login throttling."""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from pwdlib import PasswordHash
from pydantic import EmailStr, TypeAdapter
from sqlalchemy import case, delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from portal import audit
from portal.auth.models import AdminAccount, AdminSession, LoginAttemptWindow
from portal.customers.models import CustomerAccount, CustomerSession

SESSION_LIFETIME = timedelta(hours=8)
LOGIN_WINDOW = timedelta(minutes=15)
MAX_LOGIN_ATTEMPTS = 10

password_hash = PasswordHash.recommended()
_dummy_hash = password_hash.hash(secrets.token_urlsafe(32))
_email_adapter = TypeAdapter(EmailStr)


class AdminAlreadyExists(Exception):
    pass


@dataclass(frozen=True)
class AdminIdentity:
    id: str
    email: str
    role: str = "ADMIN"


def normalize_email(email: str) -> str:
    return str(_email_adapter.validate_python(email)).casefold()


def provision_admin(db_factory: sessionmaker, email: str, password: str) -> None:
    if not 12 <= len(password) <= 256:
        raise ValueError("The admin password must be between 12 and 256 characters.")
    account = AdminAccount(
        id=1,
        email=normalize_email(email),
        password_hash=password_hash.hash(password),
    )
    try:
        with db_factory.begin() as db:
            db.add(account)
    except IntegrityError as exc:
        raise AdminAlreadyExists(
            "The admin account has already been provisioned."
        ) from exc


def reset_admin_password(db_factory: sessionmaker, password: str) -> None:
    """Operator recovery: set a new admin password and end every admin session."""
    if not 12 <= len(password) <= 256:
        raise ValueError("The admin password must be between 12 and 256 characters.")
    with db_factory.begin() as db:
        admin = db.get(AdminAccount, 1)
        if admin is None:
            raise ValueError("The admin account has not been provisioned yet.")
        admin.password_hash = password_hash.hash(password)
        db.execute(delete(AdminSession).where(AdminSession.admin_id == 1))
        audit.record(
            db,
            "OPERATOR",
            "console",
            "admin.password_reset_by_operator",
            "account",
            "1",
        )


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AdminAuth:
    def __init__(self, db_factory: sessionmaker) -> None:
        self._db_factory = db_factory

    def allow_login_attempt(self, client_address: str) -> bool:
        now = datetime.now(UTC)
        expired = LoginAttemptWindow.started_at <= now - LOGIN_WINDOW
        statement = insert(LoginAttemptWindow).values(
            client_address=client_address, started_at=now, attempts=1
        )
        statement = statement.on_conflict_do_update(
            index_elements=[LoginAttemptWindow.client_address],
            set_={
                "started_at": case((expired, now), else_=LoginAttemptWindow.started_at),
                "attempts": case((expired, 1), else_=LoginAttemptWindow.attempts + 1),
            },
        ).returning(LoginAttemptWindow.attempts)
        with self._db_factory.begin() as db:
            attempts = db.execute(statement).scalar_one()
        return attempts <= MAX_LOGIN_ATTEMPTS

    def login(self, email: str, password: str) -> tuple[AdminIdentity, str] | None:
        with self._db_factory.begin() as db:
            normalized = normalize_email(email)
            admin = db.scalar(
                select(AdminAccount).where(AdminAccount.email == normalized)
            )
            customer = (
                None
                if admin
                else db.scalar(
                    select(CustomerAccount)
                    .where(CustomerAccount.email == normalized)
                    .with_for_update()
                )
            )
            stored_hash = (
                admin.password_hash
                if admin
                else (
                    customer.password_hash
                    if customer and customer.password_hash
                    else _dummy_hash
                )
            )
            valid, new_hash = password_hash.verify_and_update(password, stored_hash)
            if not valid or (
                admin is None and (customer is None or customer.status != "ACTIVE")
            ):
                return None
            token = secrets.token_urlsafe(32)
            expires_at = datetime.now(UTC) + SESSION_LIFETIME
            if admin is not None:
                if new_hash:
                    admin.password_hash = new_hash
                db.add(
                    AdminSession(
                        token_digest=_digest(token),
                        admin_id=admin.id,
                        expires_at=expires_at,
                    )
                )
                user = AdminIdentity(id=str(admin.id), email=admin.email)
            else:
                assert customer is not None
                if new_hash:
                    customer.password_hash = new_hash
                db.add(
                    CustomerSession(
                        token_digest=_digest(token),
                        customer_id=customer.id,
                        expires_at=expires_at,
                    )
                )
                user = AdminIdentity(
                    id=str(customer.id), email=customer.email, role="CUSTOMER"
                )
            audit.record(db, user.role, user.id, "auth.signed_in", "account", user.id)
            return user, token

    def current_user(self, token: str | None) -> AdminIdentity | None:
        if not token:
            return None
        with self._db_factory() as db:
            now = datetime.now(UTC)
            digest = _digest(token)
            account = db.scalar(
                select(AdminAccount)
                .join(AdminSession, AdminSession.admin_id == AdminAccount.id)
                .where(
                    AdminSession.token_digest == digest, AdminSession.expires_at > now
                )
            )
            if account is not None:
                return AdminIdentity(id=str(account.id), email=account.email)
            customer = db.scalar(
                select(CustomerAccount)
                .join(
                    CustomerSession, CustomerSession.customer_id == CustomerAccount.id
                )
                .where(
                    CustomerSession.token_digest == digest,
                    CustomerSession.expires_at > now,
                    CustomerAccount.status == "ACTIVE",
                )
            )
            if customer is None:
                return None
            return AdminIdentity(
                id=str(customer.id), email=customer.email, role="CUSTOMER"
            )

    def logout(self, token: str) -> None:
        with self._db_factory.begin() as db:
            digest = _digest(token)
            db.execute(delete(AdminSession).where(AdminSession.token_digest == digest))
            db.execute(
                delete(CustomerSession).where(CustomerSession.token_digest == digest)
            )
