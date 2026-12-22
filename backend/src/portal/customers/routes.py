"""Customer management and invitation endpoints."""

from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from portal.auth.routes import SESSION_COOKIE, auth_service
from portal.customers.service import Customers
from portal.errors import PortalError

router = APIRouter(prefix="/api/v1", tags=["customers"])


class CustomerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr


class CustomerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)


class InvitationAcceptance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=12, max_length=256)


def customer_service(request: Request) -> Customers:
    factory = request.app.state.db_factory
    if factory is None:
        raise PortalError(
            503, "SERVICE_UNAVAILABLE", "Customer service is not configured."
        )
    return Customers(factory)


def require_identity(request: Request):
    user = auth_service(request).current_user(request.cookies.get(SESSION_COOKIE))
    if user is None:
        raise PortalError(401, "NOT_AUTHENTICATED", "Please sign in.")
    return user


def require_admin(request: Request):
    user = require_identity(request)
    if user.role != "ADMIN":
        raise PortalError(403, "FORBIDDEN", "This action is not permitted.")
    return user


def require_customer_access(request: Request, customer_id: UUID):
    user = require_identity(request)
    if user.role != "ADMIN" and user.id != str(customer_id):
        raise PortalError(404, "NOT_FOUND", "Customer not found.")
    return user


@router.post("/customers", status_code=201)
def create_customer(body: CustomerInput, request: Request) -> dict:
    user = require_admin(request)
    return customer_service(request).create(user.id, body.name, str(body.email))


@router.get("/customers")
def list_customers(
    request: Request,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=100),
) -> dict:
    require_admin(request)
    return customer_service(request).list(page, pageSize)


@router.get("/customers/{customer_id}")
def get_customer(customer_id: UUID, request: Request) -> dict:
    require_customer_access(request, customer_id)
    return customer_service(request).get(customer_id)


@router.delete("/customers/{customer_id}")
def delete_customer(customer_id: UUID, request: Request) -> dict:
    """Permanently remove a customer and their related live data (admin only)."""
    user = require_admin(request)
    customer_service(request).delete(user.id, customer_id)
    return {"message": "Customer removed."}


@router.patch("/customers/{customer_id}")
def update_customer(customer_id: UUID, body: CustomerUpdate, request: Request) -> dict:
    user = require_admin(request)
    return customer_service(request).rename(user.id, customer_id, body.name)


@router.post("/customers/{customer_id}/invitations", status_code=201)
def reinvite_customer(customer_id: UUID, request: Request) -> dict:
    user = require_admin(request)
    customer_service(request).reinvite(user.id, customer_id)
    return {"message": "Invitation queued."}


@router.post("/auth/invitations/accept")
def accept_invitation(body: InvitationAcceptance, request: Request) -> dict:
    service = auth_service(request)
    address = request.client.host if request.client else "unknown"
    if not service.allow_login_attempt(address):
        raise PortalError(429, "RATE_LIMITED", "Too many attempts. Try again later.")
    return customer_service(request).accept_invitation(body.token, body.password)
