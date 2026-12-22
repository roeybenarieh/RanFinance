"""Customer onboarding using Hike and a transactional email outbox."""

import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from hike import UnitOfWork
from hike.persistence.providers.sqlalchemy import (
    SQLAlchemyDBContext,
    SQLAlchemyRepository,
)
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from portal import audit
from portal.auth.models import AdminAccount, SecurityToken
from portal.auth.service import _digest, normalize_email, password_hash
from portal.customers.models import CustomerAccount, Invitation
from portal.domain.customer import Customer, CustomerEmail, CustomerName
from portal.errors import PortalError
from portal.infrastructure.customer_store import customer_mapper
from portal.notifications.models import OutboxMessage
from portal.workflows.models import Document, DocumentRequest, IdempotencyRecord

INVITATION_LIFETIME = timedelta(days=2)
CustomerModel = customer_mapper.get_model(Customer)


def lock_customer(db, customer_id: UUID) -> CustomerAccount:
    """Serialize customer-scoped writes with customer deletion."""
    account = db.scalar(
        select(CustomerAccount)
        .where(CustomerAccount.id == customer_id)
        .with_for_update()
    )
    if account is None:
        raise PortalError(404, "NOT_FOUND", "Customer not found.")
    return account


def _customer_json(account: CustomerAccount, customer) -> dict:
    return {
        "id": str(account.id),
        "name": customer.name,
        "email": account.email,
        "accountStatus": account.status,
        "createdAt": account.created_at,
        "updatedAt": account.updated_at,
    }


def _queue_invitation(db, account: CustomerAccount) -> None:
    token = secrets.token_urlsafe(32)
    invitation_id = uuid4()
    db.add(
        Invitation(
            id=invitation_id,
            customer_id=account.id,
            token_digest=_digest(token),
            expires_at=datetime.now(UTC) + INVITATION_LIFETIME,
        )
    )
    db.add(
        OutboxMessage(
            event_type="CUSTOMER_INVITED",
            recipient=account.email,
            subject_id=str(account.id),
            payload={"token": token, "invitationId": str(invitation_id)},
        )
    )


class Customers:
    def __init__(self, db_factory: sessionmaker) -> None:
        self.db_factory = db_factory

    def create(self, actor_id: str, name: str, email: str) -> dict:
        try:
            customer = Customer(
                name=CustomerName(name), email=CustomerEmail(normalize_email(email))
            )
        except ValueError as exc:
            raise PortalError(
                422, "VALIDATION_ERROR", "Invalid customer details."
            ) from exc

        context = SQLAlchemyDBContext(self.db_factory)
        repository = SQLAlchemyRepository(Customer, customer_mapper)
        uow = UnitOfWork(context)
        try:
            with uow(repository):
                db = context.session
                admin = db.scalar(
                    select(AdminAccount).where(AdminAccount.id == 1).with_for_update()
                )
                if admin is not None and admin.email == customer.email.value:
                    raise PortalError(
                        409, "EMAIL_IN_USE", "This email is already in use."
                    )
                repository.save(customer)
                account = CustomerAccount(
                    id=customer.get_id(), email=customer.email.value, status="INVITED"
                )
                db.add(account)
                db.flush()
                _queue_invitation(db, account)
                audit.record(
                    db, "ADMIN", actor_id, "customer.created", "customer", account.id
                )
                db.flush()
                result = {
                    "id": str(account.id),
                    "name": customer.name.value,
                    "email": account.email,
                    "accountStatus": account.status,
                    "createdAt": account.created_at,
                    "updatedAt": account.updated_at,
                }
                uow.commit()
                return result
        except IntegrityError as exc:
            raise PortalError(
                409, "EMAIL_IN_USE", "This email is already in use."
            ) from exc

    def list(self, page: int, page_size: int) -> dict:
        with self.db_factory() as db:
            total = db.scalar(select(func.count()).select_from(CustomerAccount))
            rows = db.execute(
                select(CustomerAccount, CustomerModel)
                .join(CustomerModel, CustomerModel.id == CustomerAccount.id)
                .order_by(CustomerAccount.created_at.desc(), CustomerAccount.id)
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
            return {
                "data": [
                    _customer_json(account, customer) for account, customer in rows
                ],
                "pagination": {
                    "page": page,
                    "pageSize": page_size,
                    "totalItems": total,
                },
            }

    def get(self, customer_id: UUID) -> dict:
        with self.db_factory() as db:
            row = db.execute(
                select(CustomerAccount, CustomerModel)
                .join(CustomerModel, CustomerModel.id == CustomerAccount.id)
                .where(CustomerAccount.id == customer_id)
            ).first()
            if row is None:
                raise PortalError(404, "NOT_FOUND", "Customer not found.")
            return _customer_json(*row)

    def delete(self, actor_id: str, customer_id: UUID) -> None:
        with self.db_factory.begin() as db:
            lock_customer(db, customer_id)
            # Submissions restrict deletion while their documents still exist.
            db.execute(
                delete(Document).where(
                    Document.request_id.in_(
                        select(DocumentRequest.id).where(
                            DocumentRequest.customer_id == customer_id
                        )
                    )
                )
            )
            db.execute(
                delete(SecurityToken).where(
                    SecurityToken.account_role == "CUSTOMER",
                    SecurityToken.account_id == str(customer_id),
                )
            )
            db.execute(
                delete(OutboxMessage).where(
                    OutboxMessage.subject_id == str(customer_id)
                )
            )
            operations = [
                f"{operation}:{customer_id}"
                for operation in ("submit", "publish", "task-notify", "document-notify")
            ]
            db.execute(
                delete(IdempotencyRecord).where(
                    (IdempotencyRecord.actor_id == f"CUSTOMER:{customer_id}")
                    | IdempotencyRecord.operation.in_(operations)
                )
            )
            db.execute(delete(CustomerModel).where(CustomerModel.id == customer_id))
            audit.record(
                db, "ADMIN", actor_id, "customer.deleted", "customer", customer_id
            )

    def rename(self, actor_id: str, customer_id: UUID, name: str) -> dict:
        try:
            new_name = CustomerName(name)
        except ValueError as exc:
            raise PortalError(
                422, "VALIDATION_ERROR", "Invalid customer name."
            ) from exc
        context = SQLAlchemyDBContext(self.db_factory)
        repository = SQLAlchemyRepository(Customer, customer_mapper)
        uow = UnitOfWork(context)
        with uow(repository):
            db = context.session
            account = db.scalar(
                select(CustomerAccount)
                .where(CustomerAccount.id == customer_id)
                .with_for_update()
            )
            if account is None:
                raise PortalError(404, "NOT_FOUND", "Customer not found.")
            db.execute(
                select(CustomerModel)
                .where(CustomerModel.id == customer_id)
                .with_for_update()
            )
            customer = repository.get_one(customer_id)
            customer.name = new_name
            repository.update(customer)
            account.updated_at = datetime.now(UTC)
            audit.record(
                db, "ADMIN", actor_id, "customer.updated", "customer", customer_id
            )
            result = {
                "id": str(account.id),
                "name": customer.name.value,
                "email": account.email,
                "accountStatus": account.status,
                "createdAt": account.created_at,
                "updatedAt": account.updated_at,
            }
            uow.commit()
            return result

    def reinvite(self, actor_id: str, customer_id: UUID) -> None:
        with self.db_factory.begin() as db:
            account = db.scalar(
                select(CustomerAccount)
                .where(CustomerAccount.id == customer_id)
                .with_for_update()
            )
            if account is None:
                raise PortalError(404, "NOT_FOUND", "Customer not found.")
            if account.status != "INVITED":
                raise PortalError(
                    409, "INVALID_STATE", "This account is already active."
                )
            now = datetime.now(UTC)
            db.execute(
                update(Invitation)
                .where(
                    Invitation.customer_id == customer_id,
                    Invitation.used_at.is_(None),
                    Invitation.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
            db.execute(
                update(OutboxMessage)
                .where(
                    OutboxMessage.subject_id == str(customer_id),
                    OutboxMessage.event_type == "CUSTOMER_INVITED",
                    OutboxMessage.status == "PENDING",
                )
                .values(status="CANCELLED", payload={})
            )
            _queue_invitation(db, account)
            audit.record(
                db,
                "ADMIN",
                actor_id,
                "customer.invitation_reissued",
                "customer",
                customer_id,
            )

    def accept_invitation(self, token: str, password: str) -> dict:
        digest = _digest(token)
        encoded_password = password_hash.hash(password)
        with self.db_factory.begin() as db:
            # Lock the account before the invitation, as customer deletion does.
            customer_id = db.scalar(
                select(Invitation.customer_id).where(Invitation.token_digest == digest)
            )
            if customer_id is None:
                raise PortalError(
                    409, "INVALID_INVITATION", "The invitation is invalid or expired."
                )
            account = db.scalar(
                select(CustomerAccount)
                .where(CustomerAccount.id == customer_id)
                .with_for_update()
            )
            invitation = db.scalar(
                select(Invitation)
                .where(Invitation.token_digest == digest)
                .with_for_update()
            )
            now = datetime.now(UTC)
            if (
                invitation is None
                or invitation.used_at is not None
                or invitation.revoked_at is not None
                or invitation.expires_at <= now
            ):
                raise PortalError(
                    409, "INVALID_INVITATION", "The invitation is invalid or expired."
                )
            if account is None or account.status != "INVITED":
                raise PortalError(
                    409, "INVALID_INVITATION", "The invitation is invalid or expired."
                )
            account.password_hash = encoded_password
            account.status = "ACTIVE"
            account.updated_at = now
            invitation.used_at = now
            audit.record(
                db,
                "CUSTOMER",
                str(account.id),
                "customer.activated",
                "customer",
                account.id,
            )
            return {
                "user": {
                    "id": str(account.id),
                    "role": "CUSTOMER",
                    "email": account.email,
                }
            }
