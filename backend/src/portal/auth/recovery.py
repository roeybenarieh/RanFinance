"""Single-use password and administrator email verification flows."""

import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import delete, select, update

from portal import audit
from portal.auth.models import AdminAccount, AdminSession, SecurityToken
from portal.auth.routes import auth_service
from portal.auth.service import _digest, normalize_email, password_hash
from portal.customers.models import CustomerAccount, CustomerSession
from portal.customers.routes import customer_service, require_admin
from portal.errors import PortalError
from portal.notifications.models import OutboxMessage

router = APIRouter(prefix="/api/v1", tags=["account recovery"])


class ResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr


class TokenInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=256)


class ResetConfirm(TokenInput):
    password: str = Field(min_length=12, max_length=256)


class EmailChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notification_email: EmailStr = Field(alias="notificationEmail")
    current_password: str = Field(min_length=1, max_length=256, alias="currentPassword")


def rate_limit(request: Request) -> None:
    service = auth_service(request)
    address = request.client.host if request.client else "unknown"
    if not service.allow_login_attempt(address):
        raise PortalError(429, "RATE_LIMITED", "Too many attempts. Try again later.")


def issue_token(
    db,
    role: str,
    account_id: str,
    recipient: str,
    purpose: str,
    target_email: str | None = None,
) -> None:
    now = datetime.now(UTC)
    db.execute(
        update(SecurityToken)
        .where(
            SecurityToken.account_role == role,
            SecurityToken.account_id == account_id,
            SecurityToken.purpose == purpose,
            SecurityToken.used_at.is_(None),
            SecurityToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    db.execute(
        update(OutboxMessage)
        .where(
            OutboxMessage.event_type == purpose,
            OutboxMessage.subject_id == account_id,
            OutboxMessage.status == "PENDING",
        )
        .values(status="CANCELLED", payload={})
    )
    token = secrets.token_urlsafe(32)
    token_id = uuid4()
    db.add(
        SecurityToken(
            id=token_id,
            token_digest=_digest(token),
            purpose=purpose,
            account_role=role,
            account_id=account_id,
            target_email=target_email,
            expires_at=now + timedelta(hours=1 if purpose == "PASSWORD_RESET" else 24),
        )
    )
    db.add(
        OutboxMessage(
            event_type=purpose,
            recipient=recipient,
            subject_id=account_id,
            payload={"token": token, "securityTokenId": str(token_id)},
        )
    )


def token_or_conflict(db, token: str, purpose: str) -> SecurityToken:
    item = db.scalar(
        select(SecurityToken)
        .where(SecurityToken.token_digest == _digest(token))
        .with_for_update()
    )
    if (
        item is None
        or item.purpose != purpose
        or item.used_at is not None
        or item.revoked_at is not None
        or item.expires_at <= datetime.now(UTC)
    ):
        raise PortalError(409, "INVALID_TOKEN", "The link is invalid or expired.")
    return item


@router.post("/auth/password-resets")
def request_password_reset(body: ResetRequest, request: Request) -> dict:
    rate_limit(request)
    email = normalize_email(str(body.email))
    with customer_service(request).db_factory.begin() as db:
        admin = db.scalar(select(AdminAccount).where(AdminAccount.email == email))
        customer = (
            None
            if admin
            else db.scalar(
                select(CustomerAccount)
                .where(
                    CustomerAccount.email == email, CustomerAccount.status == "ACTIVE"
                )
                .with_for_update()
            )
        )
        if admin:
            issue_token(db, "ADMIN", str(admin.id), admin.email, "PASSWORD_RESET")
        elif customer:
            issue_token(
                db, "CUSTOMER", str(customer.id), customer.email, "PASSWORD_RESET"
            )
    return {"message": "If the account exists, a reset email has been queued."}


@router.post("/auth/password-resets/confirm")
def confirm_password_reset(body: ResetConfirm, request: Request) -> dict:
    rate_limit(request)
    encoded = password_hash.hash(body.password)
    with customer_service(request).db_factory.begin() as db:
        # Identify the account without locking the token so deletion uses the same
        # account-before-token lock order.
        owner = db.execute(
            select(SecurityToken.account_role, SecurityToken.account_id).where(
                SecurityToken.token_digest == _digest(body.token)
            )
        ).first()
        customer = None
        if owner is not None and owner.account_role == "CUSTOMER":
            customer = db.scalar(
                select(CustomerAccount)
                .where(CustomerAccount.id == UUID(owner.account_id))
                .with_for_update()
            )
        token = token_or_conflict(db, body.token, "PASSWORD_RESET")
        if token.account_role == "ADMIN" and token.account_id == "1":
            account = db.scalar(
                select(AdminAccount).where(AdminAccount.id == 1).with_for_update()
            )
            if account is None:
                raise PortalError(
                    409, "INVALID_TOKEN", "The link is invalid or expired."
                )
            account.password_hash = encoded
            db.execute(delete(AdminSession).where(AdminSession.admin_id == 1))
        elif token.account_role == "CUSTOMER":
            account_id = UUID(token.account_id)
            if customer is None or customer.status != "ACTIVE":
                raise PortalError(
                    409, "INVALID_TOKEN", "The link is invalid or expired."
                )
            customer.password_hash = encoded
            db.execute(
                delete(CustomerSession).where(CustomerSession.customer_id == account_id)
            )
        else:
            raise PortalError(409, "INVALID_TOKEN", "The link is invalid or expired.")
        token.used_at = datetime.now(UTC)
        audit.record(
            db,
            token.account_role,
            token.account_id,
            "password.reset",
            "account",
            token.account_id,
        )
    return {"message": "Password updated. Please sign in."}


@router.get("/admin/settings")
def get_settings(request: Request) -> dict:
    require_admin(request)
    with customer_service(request).db_factory() as db:
        return {"notificationEmail": db.get(AdminAccount, 1).email}


@router.patch("/admin/settings")
def change_admin_email(body: EmailChange, request: Request) -> dict:
    user = require_admin(request)
    rate_limit(request)
    new_email = normalize_email(str(body.notification_email))
    with customer_service(request).db_factory.begin() as db:
        admin = db.scalar(
            select(AdminAccount).where(AdminAccount.id == 1).with_for_update()
        )
        if not password_hash.verify(body.current_password, admin.password_hash):
            raise PortalError(401, "INVALID_CREDENTIALS", "Invalid email or password.")
        if admin.email == new_email or db.scalar(
            select(CustomerAccount.id).where(CustomerAccount.email == new_email)
        ):
            raise PortalError(409, "EMAIL_IN_USE", "This email is already in use.")
        issue_token(
            db, "ADMIN", "1", new_email, "ADMIN_EMAIL_CHANGE", target_email=new_email
        )
        audit.record(
            db, "ADMIN", user.id, "admin.email_change_requested", "account", user.id
        )
    return {"message": "Verification email queued."}


@router.post("/admin/email-changes/confirm")
def confirm_admin_email(body: TokenInput, request: Request) -> dict:
    user = require_admin(request)
    rate_limit(request)
    with customer_service(request).db_factory.begin() as db:
        token = token_or_conflict(db, body.token, "ADMIN_EMAIL_CHANGE")
        if (
            token.account_role != "ADMIN"
            or token.account_id != "1"
            or not token.target_email
        ):
            raise PortalError(409, "INVALID_TOKEN", "The link is invalid or expired.")
        admin = db.scalar(
            select(AdminAccount).where(AdminAccount.id == 1).with_for_update()
        )
        if db.scalar(
            select(CustomerAccount.id).where(
                CustomerAccount.email == token.target_email
            )
        ):
            raise PortalError(409, "EMAIL_IN_USE", "This email is already in use.")
        admin.email = token.target_email
        token.used_at = datetime.now(UTC)
        audit.record(db, "ADMIN", user.id, "admin.email_changed", "account", user.id)
        db.execute(delete(AdminSession).where(AdminSession.admin_id == 1))
        db.execute(
            update(OutboxMessage)
            .where(
                OutboxMessage.status == "PENDING",
                OutboxMessage.event_type == "ADMIN_DOCUMENTS_SUBMITTED",
            )
            .values(recipient=admin.email)
        )
    return {"message": "Email updated. Please sign in again."}
