"""HTTP routes for admin sessions."""

from dataclasses import asdict

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from portal.auth.service import SESSION_LIFETIME, AdminAuth
from portal.errors import PortalError
from portal.logging_config import log_event

router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])
SESSION_COOKIE = "portal_session"


class LoginInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


def auth_service(request: Request) -> AdminAuth:
    service = request.app.state.admin_auth
    if service is None:
        raise PortalError(
            503, "SERVICE_UNAVAILABLE", "Authentication is not configured."
        )
    return service


@router.post("/login")
def login(body: LoginInput, request: Request, response: Response) -> dict:
    service = auth_service(request)
    client_address = request.client.host if request.client else "unknown"
    if not service.allow_login_attempt(client_address):
        raise PortalError(
            429, "RATE_LIMITED", "Too many sign-in attempts. Try again later."
        )
    result = service.login(str(body.email), body.password)
    if result is None:
        log_event("login_failed", requestId=request.state.request_id)
        raise PortalError(401, "INVALID_CREDENTIALS", "Invalid email or password.")
    user, token = result
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        path="/",
        secure=request.app.state.secure_cookie,
        httponly=True,
        samesite="lax",
    )
    return {"user": asdict(user)}


@router.get("/session")
def session(request: Request) -> dict:
    user = auth_service(request).current_user(request.cookies.get(SESSION_COOKIE))
    return {"user": asdict(user) if user else None}


@router.get("/me")
def me(request: Request) -> dict:
    user = auth_service(request).current_user(request.cookies.get(SESSION_COOKIE))
    if user is None:
        raise PortalError(401, "NOT_AUTHENTICATED", "Please sign in.")
    return {"user": asdict(user)}


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    service = auth_service(request)
    token = request.cookies.get(SESSION_COOKIE)
    if not token or service.current_user(token) is None:
        raise PortalError(401, "NOT_AUTHENTICATED", "Please sign in.")
    service.logout(token)
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        secure=request.app.state.secure_cookie,
        httponly=True,
        samesite="lax",
    )
    return {"message": "Signed out."}
