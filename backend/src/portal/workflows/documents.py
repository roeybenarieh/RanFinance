"""Document requests, private uploads, and explicit submissions."""

from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, File, Form, Header, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.orm import defer

from portal import audit
from portal.auth.models import AdminAccount
from portal.customers.routes import (
    customer_service,
    require_admin,
    require_customer_access,
)
from portal.customers.service import lock_customer
from portal.errors import PortalError
from portal.notifications.models import OutboxMessage
from portal.workflows.file_validation import MAX_FILE_BYTES, validate_file
from portal.workflows.idempotency import claim, validate_key
from portal.workflows.models import Document, DocumentRequest, DocumentSubmission

router = APIRouter(prefix="/api/v1/customers/{customer_id}", tags=["documents"])


class RequestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    instructions: str | None = Field(default=None, max_length=10000)
    is_required: bool = Field(default=True, alias="isRequired")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Name cannot be blank.")
        return value.strip()


class RequestUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    instructions: str | None = Field(default=None, max_length=10000)
    is_required: bool | None = Field(default=None, alias="isRequired")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Name cannot be blank.")
        return value.strip() if value is not None else value


def request_json(item: DocumentRequest, documents: list[Document]) -> dict:
    return {
        "id": str(item.id),
        "customerId": str(item.customer_id),
        "name": item.name,
        "instructions": item.instructions,
        "isRequired": item.is_required,
        "createdAt": item.created_at,
        "documents": [document_json(document) for document in documents],
    }


def document_json(item: Document) -> dict:
    return {
        "id": str(item.id),
        "fileName": item.file_name,
        "sizeBytes": item.size_bytes,
        "contentType": item.content_type,
        "uploadedAt": item.uploaded_at,
        "submissionState": "SUBMITTED" if item.submission_id else "UNSUBMITTED",
        "replacesDocumentId": str(item.replaces_id) if item.replaces_id else None,
    }


def request_or_404(db, customer_id: UUID, request_id: UUID) -> DocumentRequest:
    item = db.scalar(
        select(DocumentRequest).where(
            DocumentRequest.id == request_id, DocumentRequest.customer_id == customer_id
        )
    )
    if item is None:
        raise PortalError(404, "NOT_FOUND", "Document request not found.")
    return item


@router.post("/document-requests", status_code=201)
def create_document_request(
    customer_id: UUID, body: RequestInput, request: Request
) -> dict:
    user = require_admin(request)
    with customer_service(request).db_factory.begin() as db:
        lock_customer(db, customer_id)
        item = DocumentRequest(
            customer_id=customer_id,
            name=body.name,
            instructions=body.instructions,
            is_required=body.is_required,
        )
        db.add(item)
        db.flush()
        audit.record(
            db,
            "ADMIN",
            user.id,
            "document_request.created",
            "document_request",
            item.id,
        )
        return request_json(item, [])


@router.patch("/document-requests/{request_id}")
def update_document_request(
    customer_id: UUID, request_id: UUID, body: RequestUpdate, request: Request
) -> dict:
    user = require_admin(request)
    changes = body.model_dump(exclude_unset=True)
    if not changes or any(
        changes.get(field, "present") is None for field in ("name", "is_required")
    ):
        raise PortalError(422, "VALIDATION_ERROR", "Provide valid request changes.")
    with customer_service(request).db_factory.begin() as db:
        lock_customer(db, customer_id)
        item = request_or_404(db, customer_id, request_id)
        for key, value in changes.items():
            setattr(item, key, value)
        item.updated_at = datetime.now(UTC)
        db.flush()
        audit.record(
            db,
            "ADMIN",
            user.id,
            "document_request.updated",
            "document_request",
            item.id,
        )
        return request_json(item, [])


@router.get("/document-requests")
def list_document_requests(
    customer_id: UUID,
    request: Request,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=100),
) -> dict:
    user = require_customer_access(request, customer_id)
    with customer_service(request).db_factory() as db:
        total = db.scalar(
            select(func.count())
            .select_from(DocumentRequest)
            .where(DocumentRequest.customer_id == customer_id)
        )
        items = db.scalars(
            select(DocumentRequest)
            .where(DocumentRequest.customer_id == customer_id)
            .order_by(DocumentRequest.created_at, DocumentRequest.id)
            .offset((page - 1) * pageSize)
            .limit(pageSize)
        ).all()
        ids = [item.id for item in items]
        docs = db.scalars(
            select(Document)
            .options(defer(Document.content))
            .where(
                Document.request_id.in_(ids),
                (Document.is_current.is_(True)) | (Document.submission_id.is_(None)),
            )
            .order_by(Document.uploaded_at, Document.id)
        ).all()
        if user.role == "ADMIN":
            docs = [
                item
                for item in docs
                if item.submission_id is not None and item.is_current
            ]
        return {
            "data": [
                request_json(item, [doc for doc in docs if doc.request_id == item.id])
                for item in items
            ],
            "pagination": {"page": page, "pageSize": pageSize, "totalItems": total},
        }


@router.post("/document-requests/{request_id}/documents", status_code=201)
def upload_document(
    customer_id: UUID,
    request_id: UUID,
    request: Request,
    file: Annotated[UploadFile, File()],
    replacesDocumentId: Annotated[UUID | None, Form()] = None,
) -> dict:
    user = require_customer_access(request, customer_id)
    if user.role != "CUSTOMER":
        raise PortalError(403, "FORBIDDEN", "Only the customer may upload documents.")
    factory = customer_service(request).db_factory
    with factory() as db:
        request_or_404(db, customer_id, request_id)
    content = file.file.read(MAX_FILE_BYTES + 1)
    name, content_type = validate_file(file.filename, content)
    scanner = request.app.state.document_scanner
    if scanner is None:
        raise PortalError(
            503, "SCANNER_UNAVAILABLE", "Document scanning is unavailable."
        )
    try:
        clean = scanner(content)
    except Exception as exc:
        raise PortalError(
            503, "SCANNER_UNAVAILABLE", "Document scanning is unavailable."
        ) from exc
    if not clean:
        raise PortalError(422, "UNSAFE_FILE", "This file could not be accepted.")
    with factory.begin() as db:
        customer = lock_customer(db, customer_id)
        if customer.status != "ACTIVE":
            raise PortalError(403, "FORBIDDEN", "This account is not active.")
        request_or_404(db, customer_id, request_id)
        if replacesDocumentId:
            original = db.scalar(
                select(Document)
                .where(
                    Document.id == replacesDocumentId,
                    Document.request_id == request_id,
                    Document.is_current.is_(True),
                    Document.submission_id.is_not(None),
                )
                .with_for_update()
            )
            if original is None:
                raise PortalError(404, "NOT_FOUND", "Document not found.")
            pending = db.scalar(
                select(Document.id).where(
                    Document.replaces_id == original.id,
                    Document.submission_id.is_(None),
                )
            )
            if pending is not None:
                raise PortalError(
                    409, "REPLACEMENT_PENDING", "A replacement is already pending."
                )
        document = Document(
            request_id=request_id,
            replaces_id=replacesDocumentId,
            file_name=name,
            content_type=content_type,
            size_bytes=len(content),
            content=content,
            is_current=False,
        )
        db.add(document)
        db.flush()
        audit.record(
            db, "CUSTOMER", user.id, "document.uploaded", "document", document.id
        )
        return document_json(document)


@router.delete("/documents/{document_id}", summary="Remove a document")
def remove_pending_document(
    customer_id: UUID, document_id: UUID, request: Request
) -> dict:
    """Admins remove current submitted files; customers remove their pending uploads."""
    user = require_customer_access(request, customer_id)
    with customer_service(request).db_factory.begin() as db:
        lock_customer(db, customer_id)
        query = (
            select(Document)
            .join(DocumentRequest)
            .where(
                Document.id == document_id,
                DocumentRequest.customer_id == customer_id,
            )
            .with_for_update()
        )
        if user.role == "ADMIN":
            query = query.where(
                Document.submission_id.is_not(None), Document.is_current.is_(True)
            )
        else:
            query = query.where(Document.submission_id.is_(None))
        document = db.scalar(query)
        if document is None:
            message = (
                "Document not found."
                if user.role == "ADMIN"
                else "Pending document not found."
            )
            raise PortalError(404, "NOT_FOUND", message)
        if user.role == "ADMIN":
            # A pending replacement remains an independent upload.
            db.execute(
                update(Document)
                .where(
                    Document.request_id == document.request_id,
                    Document.replaces_id == document.id,
                )
                .values(replaces_id=None)
            )
        db.delete(document)
        audit.record(
            db,
            user.role,
            user.id,
            "document.deleted" if user.role == "ADMIN" else "document.pending_removed",
            "document",
            document_id,
        )
        return {
            "message": (
                "Document removed."
                if user.role == "ADMIN"
                else "Pending document removed."
            )
        }


@router.get("/documents/{document_id}/download")
def download_document(
    customer_id: UUID, document_id: UUID, request: Request
) -> Response:
    user = require_customer_access(request, customer_id)
    with customer_service(request).db_factory.begin() as db:
        document = db.scalar(
            select(Document)
            .join(DocumentRequest)
            .where(
                Document.id == document_id, DocumentRequest.customer_id == customer_id
            )
        )
        if (
            document is None
            or (document.submission_id is not None and not document.is_current)
            or (user.role == "ADMIN" and document.submission_id is None)
        ):
            raise PortalError(404, "NOT_FOUND", "Document not found.")
        audit.record(
            db, user.role, user.id, "document.downloaded", "document", document.id
        )
        return Response(
            content=document.content,
            media_type=document.content_type,
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(document.file_name, safe='')}"
            },
        )


@router.post("/document-submissions", status_code=201)
def submit_documents(
    customer_id: UUID,
    request: Request,
    idempotency_key: str | None = Header(default=None),
) -> dict:
    user = require_customer_access(request, customer_id)
    if user.role != "CUSTOMER":
        raise PortalError(403, "FORBIDDEN", "Only the customer may submit documents.")
    validate_key(idempotency_key)
    with customer_service(request).db_factory.begin() as db:
        lock_customer(db, customer_id)
        record, replay = claim(
            db, f"{user.role}:{user.id}", f"submit:{customer_id}", idempotency_key, {}
        )
        if replay is not None:
            return replay
        requests = db.scalars(
            select(DocumentRequest).where(DocumentRequest.customer_id == customer_id)
        ).all()
        ids = [item.id for item in requests]
        documents = db.scalars(
            select(Document)
            .options(defer(Document.content))
            .where(
                Document.request_id.in_(ids),
                (Document.is_current.is_(True)) | (Document.submission_id.is_(None)),
            )
            .with_for_update()
        ).all()
        pending = [item for item in documents if item.submission_id is None]
        if not pending:
            raise PortalError(
                409, "NO_CHANGES", "There are no new documents to submit."
            )
        available = {item.request_id for item in documents}
        if any(item.is_required and item.id not in available for item in requests):
            raise PortalError(
                409, "DOCUMENTS_MISSING", "Upload all required documents first."
            )
        submission = DocumentSubmission(customer_id=customer_id)
        db.add(submission)
        db.flush()
        by_id = {item.id: item for item in documents}
        for document in pending:
            if document.replaces_id:
                original = by_id.get(document.replaces_id)
                if original is None or not original.is_current:
                    raise PortalError(
                        409,
                        "INVALID_REPLACEMENT",
                        "The original file is no longer current.",
                    )
                original.is_current = False
            document.submission_id = submission.id
            document.is_current = True
        admin = db.get(AdminAccount, 1)
        if admin is None:
            raise PortalError(
                503, "SERVICE_UNAVAILABLE", "Notification recipient is not configured."
            )
        db.add(
            OutboxMessage(
                event_type="ADMIN_DOCUMENTS_SUBMITTED",
                recipient=admin.email,
                subject_id=str(customer_id),
                payload={},
            )
        )
        audit.record(
            db, "CUSTOMER", user.id, "documents.submitted", "submission", submission.id
        )
        record.response_json = {
            "id": str(submission.id),
            "message": "Documents submitted.",
        }
        return record.response_json


@router.get("/document-submissions")
def list_submissions(
    customer_id: UUID,
    request: Request,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=100),
) -> dict:
    require_customer_access(request, customer_id)
    with customer_service(request).db_factory() as db:
        total = db.scalar(
            select(func.count())
            .select_from(DocumentSubmission)
            .where(DocumentSubmission.customer_id == customer_id)
        )
        submissions = db.scalars(
            select(DocumentSubmission)
            .where(DocumentSubmission.customer_id == customer_id)
            .order_by(DocumentSubmission.created_at.desc())
            .offset((page - 1) * pageSize)
            .limit(pageSize)
        ).all()
        return {
            "data": [
                {"id": str(item.id), "createdAt": item.created_at}
                for item in submissions
            ],
            "pagination": {"page": page, "pageSize": pageSize, "totalItems": total},
        }


@router.post("/document-requests/notifications")
def notify_requests(
    customer_id: UUID,
    request: Request,
    idempotency_key: str | None = Header(default=None),
) -> dict:
    user = require_admin(request)
    validate_key(idempotency_key)
    with customer_service(request).db_factory.begin() as db:
        account = lock_customer(db, customer_id)
        record, replay = claim(
            db,
            f"{user.role}:{user.id}",
            f"document-notify:{customer_id}",
            idempotency_key,
            {},
        )
        if replay is not None:
            return replay
        if not db.scalar(
            select(func.count())
            .select_from(DocumentRequest)
            .where(DocumentRequest.customer_id == customer_id)
        ):
            raise PortalError(409, "INVALID_STATE", "No document requests exist.")
        db.add(
            OutboxMessage(
                event_type="CUSTOMER_DOCUMENTS_REQUESTED",
                recipient=account.email,
                subject_id=str(customer_id),
                payload={},
            )
        )
        audit.record(
            db,
            "ADMIN",
            user.id,
            "document_request.customer_notified",
            "customer",
            customer_id,
        )
        record.response_json = {"message": "Notification queued."}
        return record.response_json
