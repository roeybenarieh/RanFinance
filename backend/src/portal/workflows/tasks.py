"""Task-table HTTP endpoints."""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from portal import audit
from portal.customers.models import CustomerAccount
from portal.customers.routes import (
    customer_service,
    require_admin,
    require_customer_access,
)
from portal.customers.service import lock_customer
from portal.errors import PortalError
from portal.notifications.models import OutboxMessage
from portal.workflows.idempotency import claim, validate_key
from portal.workflows.models import Task, TaskTable

router = APIRouter(prefix="/api/v1/customers/{customer_id}/task-table", tags=["tasks"])
TaskStatus = Literal["NOT_STARTED", "IN_PROGRESS", "DONE"]


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    schedule: str = Field(max_length=1000)
    status: TaskStatus = "NOT_STARTED"
    actions_taken: str | None = Field(
        default=None, max_length=10000, alias="actionsTaken"
    )

    @field_validator("name")
    @classmethod
    def nonempty_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Name cannot be blank.")
        return value.strip()


class TaskPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    schedule: str | None = Field(default=None, max_length=1000)
    status: TaskStatus | None = None
    actions_taken: str | None = Field(
        default=None, max_length=10000, alias="actionsTaken"
    )

    @field_validator("name")
    @classmethod
    def nonempty_name(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Name cannot be blank.")
        return value.strip() if value is not None else value


def task_json(task: Task) -> dict:
    return {
        "id": str(task.id),
        "name": task.name,
        "schedule": task.schedule,
        "status": task.status,
        "actionsTaken": task.actions_taken,
        "updatedAt": task.updated_at,
    }


def table_or_404(db, customer_id: UUID, lock: bool = False) -> TaskTable:
    query = select(TaskTable).where(TaskTable.customer_id == customer_id)
    if lock:
        lock_customer(db, customer_id)
        query = query.with_for_update()
    table = db.scalar(query)
    if table is None:
        raise PortalError(404, "NOT_FOUND", "Task table not found.")
    return table


@router.post("", status_code=201)
def create_table(customer_id: UUID, request: Request) -> dict:
    user = require_admin(request)
    factory = customer_service(request).db_factory
    try:
        with factory.begin() as db:
            lock_customer(db, customer_id)
            table = TaskTable(customer_id=customer_id, status="DRAFT")
            db.add(table)
            db.flush()
            audit.record(
                db, "ADMIN", user.id, "task_table.created", "customer", customer_id
            )
            return {
                "id": str(table.id),
                "customerId": str(customer_id),
                "status": table.status,
            }
    except IntegrityError as exc:
        raise PortalError(
            409, "TABLE_EXISTS", "This customer already has a task table."
        ) from exc


@router.get("")
def get_table(customer_id: UUID, request: Request) -> dict:
    user = require_customer_access(request, customer_id)
    with customer_service(request).db_factory() as db:
        table = table_or_404(db, customer_id)
        if user.role != "ADMIN" and table.status != "PUBLISHED":
            raise PortalError(404, "NOT_FOUND", "Task table not found.")
        tasks = db.scalars(
            select(Task)
            .where(Task.table_id == table.id)
            .order_by(Task.created_at, Task.id)
        ).all()
        return {
            "id": str(table.id),
            "customerId": str(customer_id),
            "status": table.status,
            "publishedAt": table.published_at,
            "updatedAt": table.updated_at,
            "tasks": [task_json(task) for task in tasks],
        }


@router.post("/tasks", status_code=201)
def create_task(customer_id: UUID, body: TaskCreate, request: Request) -> dict:
    user = require_admin(request)
    if body.actions_taken is not None and body.status != "DONE":
        raise PortalError(
            422, "INVALID_TASK", "Actions can only be edited when a task is done."
        )
    with customer_service(request).db_factory.begin() as db:
        table = table_or_404(db, customer_id, lock=True)
        task = Task(
            table_id=table.id,
            name=body.name,
            schedule=body.schedule,
            status=body.status,
            actions_taken=body.actions_taken,
        )
        db.add(task)
        table.updated_at = datetime.now(UTC)
        db.flush()
        audit.record(db, "ADMIN", user.id, "task.created", "task", task.id)
        return task_json(task)


@router.patch("/tasks/{task_id}")
def update_task(
    customer_id: UUID, task_id: UUID, body: TaskPatch, request: Request
) -> dict:
    user = require_customer_access(request, customer_id)
    changes = body.model_dump(exclude_unset=True)
    if user.role != "ADMIN" and ({"name", "schedule"} & changes.keys()):
        raise PortalError(403, "FORBIDDEN", "This action is not permitted.")
    if not changes or any(
        changes.get(field, "present") is None
        for field in ("name", "schedule", "status")
    ):
        raise PortalError(422, "VALIDATION_ERROR", "Provide valid task changes.")
    with customer_service(request).db_factory.begin() as db:
        table = table_or_404(db, customer_id, lock=True)
        if user.role != "ADMIN" and table.status != "PUBLISHED":
            raise PortalError(404, "NOT_FOUND", "Task table not found.")
        task = db.scalar(
            select(Task)
            .where(Task.id == task_id, Task.table_id == table.id)
            .with_for_update()
        )
        if task is None:
            raise PortalError(404, "NOT_FOUND", "Task not found.")
        resulting_status = changes.get("status", task.status)
        if "actions_taken" in changes and resulting_status != "DONE":
            raise PortalError(
                422, "INVALID_TASK", "Actions can only be edited when a task is done."
            )
        for key, value in changes.items():
            setattr(task, key, value)
        task.updated_at = table.updated_at = datetime.now(UTC)
        db.flush()
        audit.record(db, user.role, user.id, "task.updated", "task", task.id)
        return task_json(task)


@router.delete("/tasks/{task_id}")
def delete_task(customer_id: UUID, task_id: UUID, request: Request) -> dict:
    user = require_admin(request)
    with customer_service(request).db_factory.begin() as db:
        table = table_or_404(db, customer_id, lock=True)
        task = db.scalar(
            select(Task)
            .where(Task.id == task_id, Task.table_id == table.id)
            .with_for_update()
        )
        if task is None:
            raise PortalError(404, "NOT_FOUND", "Task not found.")
        db.delete(task)
        table.updated_at = datetime.now(UTC)
        audit.record(db, "ADMIN", user.id, "task.deleted", "task", task_id)
        return {"message": "Task removed."}


@router.post("/publications")
def publish(
    customer_id: UUID,
    request: Request,
    idempotency_key: str | None = Header(default=None),
) -> dict:
    user = require_admin(request)
    validate_key(idempotency_key)
    with customer_service(request).db_factory.begin() as db:
        table = table_or_404(db, customer_id, lock=True)
        record, replay = claim(
            db, f"{user.role}:{user.id}", f"publish:{customer_id}", idempotency_key, {}
        )
        if replay is not None:
            return replay
        if table.status != "DRAFT":
            raise PortalError(409, "INVALID_STATE", "The table is already published.")
        if not db.scalar(
            select(func.count()).select_from(Task).where(Task.table_id == table.id)
        ):
            raise PortalError(409, "EMPTY_TABLE", "Add a task before publishing.")
        account = db.get(CustomerAccount, customer_id)
        table.status = "PUBLISHED"
        table.published_at = table.updated_at = datetime.now(UTC)
        db.add(
            OutboxMessage(
                event_type="CUSTOMER_TASK_TABLE_PUBLISHED",
                recipient=account.email,
                subject_id=str(customer_id),
                payload={},
            )
        )
        audit.record(
            db, "ADMIN", user.id, "task_table.published", "customer", customer_id
        )
        record.response_json = {"message": "Task table published."}
        return record.response_json


@router.post("/notifications")
def notify(
    customer_id: UUID,
    request: Request,
    idempotency_key: str | None = Header(default=None),
) -> dict:
    user = require_admin(request)
    validate_key(idempotency_key)
    with customer_service(request).db_factory.begin() as db:
        table = table_or_404(db, customer_id, lock=True)
        record, replay = claim(
            db,
            f"{user.role}:{user.id}",
            f"task-notify:{customer_id}",
            idempotency_key,
            {},
        )
        if replay is not None:
            return replay
        if table.status != "PUBLISHED":
            raise PortalError(409, "INVALID_STATE", "The table is not published.")
        account = db.get(CustomerAccount, customer_id)
        db.add(
            OutboxMessage(
                event_type="CUSTOMER_TASKS_UPDATED",
                recipient=account.email,
                subject_id=str(customer_id),
                payload={},
            )
        )
        audit.record(
            db,
            "ADMIN",
            user.id,
            "task_table.customer_notified",
            "customer",
            customer_id,
        )
        record.response_json = {"message": "Notification queued."}
        return record.response_json
