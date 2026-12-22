"""Claim and replay state-changing requests inside the business transaction."""

import hashlib
import json
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from portal.errors import PortalError
from portal.workflows.models import IdempotencyRecord


def validate_key(key: str | None) -> None:
    if not key or len(key) > 128:
        raise PortalError(
            422, "IDEMPOTENCY_KEY_REQUIRED", "Provide an idempotency key."
        )


def claim(db: Session, actor_id: str, operation: str, key: str | None, payload: dict):
    validate_key(key)
    fingerprint = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    statement = (
        insert(IdempotencyRecord)
        .values(
            id=uuid4(),
            actor_id=actor_id,
            operation=operation,
            key=key,
            request_hash=fingerprint,
        )
        .on_conflict_do_nothing(constraint="idempotency_intent")
        .returning(IdempotencyRecord.id)
    )
    created_id = db.scalar(statement)
    if created_id is not None:
        return db.get(IdempotencyRecord, created_id), None
    existing = db.scalar(
        select(IdempotencyRecord)
        .where(
            IdempotencyRecord.actor_id == actor_id,
            IdempotencyRecord.operation == operation,
            IdempotencyRecord.key == key,
        )
        .with_for_update()
    )
    if existing is None or existing.request_hash != fingerprint:
        raise PortalError(
            409,
            "IDEMPOTENCY_KEY_REUSED",
            "The idempotency key has a different request.",
        )
    if existing.response_json is None:
        raise PortalError(
            409, "REQUEST_IN_PROGRESS", "The original request is still in progress."
        )
    return existing, existing.response_json
