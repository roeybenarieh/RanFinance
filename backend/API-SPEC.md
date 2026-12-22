# Customer portal backend API specification

Status: product workflow approved; implementation in progress. This document
describes the intended complete API, not only the endpoints available today.

## Purpose

Provide a private portal for one finance admin and the customers the admin
manages. The admin creates customer accounts, requests documents, and publishes
one task table per customer. Customers submit documents and update the status
and actions taken on their own tasks.

## Users and permissions

| Operation | Admin | Customer |
| --- | --- | --- |
| Create and manage customers | Yes | No |
| Create and edit document requests | Yes | No |
| Upload and submit documents | No | Own only |
| View and download documents | Yes | Own only |
| Create, publish, and edit a task table | Yes | No |
| Read a published task table | Yes | Own only |
| Change task name and schedule | Yes | No |
| Change task status | Yes | Own published table only |
| Edit actions taken while status is `DONE` | Yes | Own published table only |

The API enforces these rules, including resource ownership on downloads. Only
one admin account exists. It is created through a secure deployment-time
procedure, not a public registration form. The admin uses the same email for
sign-in, password recovery, and document-submission notifications. Changing
that email requires a secure verification flow.

## API conventions

- Base path: `/api/v1`.
- JSON is used except for multipart uploads and file downloads.
- IDs are opaque, server-generated strings. Timestamps use ISO 8601 with a time
  zone. List endpoints accept `page` and `pageSize`.
- Return `201` for creation and `200` for successful reads and updates, unless
  the final endpoint schema specifies a different success code. Return `401`
  when unauthenticated, `403` for forbidden operations, `404` for nonexistent
  resources, `409` for state conflicts, and `422` for invalid inputs.
- Errors use a consistent shape: `{"error":{"code":"VALIDATION_ERROR",
  "message":"The request contains invalid fields.","details":{}}}`. Never
  expose credentials, tokens, file contents, or internal errors.
- The final implementation must publish a complete machine-readable OpenAPI
  contract with request and response schemas and endpoint-specific errors.

## Authentication

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/auth/invitations/accept` | Accept an invitation and create a password |
| `POST` | `/auth/login` | Sign in with email and password |
| `POST` | `/auth/logout` | End the current session |
| `GET` | `/auth/me` | Return the current user and role |
| `GET` | `/auth/session` | Return the current user or `null` when signed out |
| `POST` | `/auth/password-resets` | Request a password-reset email |
| `POST` | `/auth/password-resets/confirm` | Use a reset link to set a password |

Invitations are sent when the admin creates a customer. Invitations and reset
links are expiring and single-use. Reset requests have the same public response
regardless of whether the email exists. Use secure session cookies and CSRF
protection; credentials and session secrets must never be exposed to frontend
code or logs.

## Admin settings

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/admin/settings` | Read the admin account settings |
| `PATCH` | `/admin/settings` | Request an account settings change |
| `POST` | `/admin/email-changes/confirm` | Confirm the new address using its verification link |

Changing the single admin email requires recent authentication and must not
take effect until the new address has been verified using an expiring,
single-use link.

## Customers

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| `POST` | `/customers` | Admin | Create a customer and queue an invitation |
| `GET` | `/customers` | Admin | List customers |
| `GET` | `/customers/{customerId}` | Admin or owner | View customer details |
| `PATCH` | `/customers/{customerId}` | Admin | Edit customer details |
| `DELETE` | `/customers/{customerId}` | Admin | Permanently remove a customer and their related live data |
| `POST` | `/customers/{customerId}/invitations` | Admin | Reissue an invitation |

Create input: `{"name":"Jane Smith","email":"jane@example.com"}`. The server
assigns an ID, timestamps, and an account status (`INVITED`, `ACTIVE`, or
`DISABLED`). Customer emails are unique. Reissuing an invitation invalidates
the preceding unused invitation.

The invitation is sent immediately after customer creation, so a customer can
sign in before document requests have been added. The API and website must
handle this empty state. A secure email-change process for customer accounts
must be defined before supporting customer email edits.

## Document requests and submissions

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| `POST` | `/customers/{customerId}/document-requests` | Admin | Create a request |
| `GET` | `/customers/{customerId}/document-requests` | Admin or owner | List requests and permitted file metadata |
| `PATCH` | `/customers/{customerId}/document-requests/{requestId}` | Admin | Edit a request |
| `POST` | `/customers/{customerId}/document-requests/{requestId}/documents` | Owner | Upload an additional or replacement file |
| `GET` | `/customers/{customerId}/documents/{documentId}/download` | Admin or owner | Download an authorized file |
| `DELETE` | `/customers/{customerId}/documents/{documentId}` | Admin or owner | Admin removes a current submitted file; owner removes a pending upload |
| `POST` | `/customers/{customerId}/document-submissions` | Owner | Submit pending document changes |
| `GET` | `/customers/{customerId}/document-submissions` | Admin or owner | View submission history |
| `POST` | `/customers/{customerId}/document-requests/notifications` | Admin | Notify the customer about new requests |

A request includes a name, optional instructions, and whether it is required.
Uploads are associated with a document request. An upload can add a file or
identify an existing file it replaces.

- Permit only PDF, XLSX, CSV, and DOCX files; maximum 20 MB (20,000,000
  bytes) per file.
- Store files privately. Validate type and size server-side; quarantine and scan
  before a file can be submitted or downloaded.
- The first submission requires a valid uploaded file for every required
  request. The customer explicitly submits, and the system queues one email to
  the admin.
- Customers may later upload additional or replacement files and explicitly
  submit again. Each later submission with changes queues another email.
- Submitting with no pending changes is a conflict and does not queue email.
- Only the latest submitted version of a replaced file is visible to the admin.
  A pending replacement must not make the previous submitted file unavailable
  until the replacement is successfully submitted. Previous versions must not
  be exposed through older download URLs.
- When the admin deletes a submitted file, any pending replacement remains as an
  independent pending upload. Older versions remain hidden and are not restored.
- The admin can add document requests later. After adding a request, the
  website asks whether to notify the customer. The website invokes the explicit
  notification endpoint only when the admin agrees.
- File retention and physical deletion, including backups and failed uploads,
  require an explicit production policy. “Not visible” does not imply securely
  erased.

For later submissions, the working assumption is that all currently required
requests must be satisfied before the submission succeeds. If no documents
are pending submission, including when no documents were requested, submission
is rejected rather than generating an empty notification.

## Task table

Each customer has at most one table, initially a draft. The customer can view
it only after publication.

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| `POST` | `/customers/{customerId}/task-table` | Admin | Create a draft table |
| `GET` | `/customers/{customerId}/task-table` | Admin or owner | View the table |
| `POST` | `/customers/{customerId}/task-table/tasks` | Admin | Add a task |
| `PATCH` | `/customers/{customerId}/task-table/tasks/{taskId}` | Admin or owner | Update permitted fields |
| `DELETE` | `/customers/{customerId}/task-table/tasks/{taskId}` | Admin | Remove a task |
| `POST` | `/customers/{customerId}/task-table/publications` | Admin | Publish the draft |
| `POST` | `/customers/{customerId}/task-table/notifications` | Admin | Notify customer of published changes |

A task contains:

| Field | Meaning |
| --- | --- |
| `name` | Admin-editable text |
| `schedule` | Admin-editable free text |
| `status` | `NOT_STARTED`, `IN_PROGRESS`, or `DONE` |
| `actionsTaken` | Optional text editable only when resulting status is `DONE` |

The admin can edit every task field; customers can edit only status and
eligible actions taken. Preserve actions-taken text when a task moves away from
`DONE`; the website hides it until the task becomes `DONE` again.

Initial publication requires at least one task, makes the table visible, and
queues an email to the customer. Published edits take effect when saved. After
an edit, the website asks whether to notify the customer. A failed notification
does not undo a successful edit; the website must report the failure and allow
retry.

## Email, consistency, and audit

Queue emails for customer invitations, password resets, each document
submission, and initial table publication. Subsequent document-request and
published-table change emails are sent only when the admin chooses to notify.
Emails link to the portal rather than containing uploaded documents or sensitive
financial details.

Queue state changes and notification intent atomically. Process delivery
asynchronously with retries and visibility into persistent failures. Success
means queued, not necessarily delivered. Do not promise exactly-once email
delivery.

Submission, publication, and explicit notification endpoints must honor
client-provided idempotency keys: an atomic claim, same-key/same-payload replay,
rejection of same-key/different-payload reuse, a defined in-progress response,
and retention longer than the supported retry window. Audit customer creation,
document submissions, publication, and task changes without logging secrets or
document contents.

## Acceptance criteria

1. A customer can activate an admin-created account through an invitation.
2. Customers cannot access another customer's records or files.
3. Required documents must be present before the first submission; later
   submissions of changes queue new admin notifications.
4. Replaced files' old versions are not accessible to the admin.
5. One task table per customer is enforced even under concurrent requests.
6. The customer can edit only permitted fields on published tasks, and
   actions-taken text survives status changes away from `DONE`.
7. The admin is asked whether to notify customers after published-table edits
   and after adding later document requests.
8. Retry and concurrent-submission tests prove that duplicate workflow records
   or intentional duplicate email queue entries are not created.
9. Upload restrictions, malware-scan failure handling, authentication, recovery,
   audit, and authorized downloads have automated tests.

## As built: decisions and differences

The implementation follows this design. These points were settled while building;
[openapi.json](openapi.json) is the authoritative request and response schema.

- **Base path and errors.** All endpoints are under `/api/v1`. Errors are
  `{"error": {"code", "message"}}` with no `details`; validation failures return a
  generic `422 VALIDATION_ERROR`. Unexpected failures return `500 INTERNAL_ERROR`
  and carry an `X-Request-ID` header for log correlation.
- **Cross-site protection.** Every `POST`, `PUT`, `PATCH`, and `DELETE` must carry an
  `Origin` header equal to the configured portal origin, otherwise `403 INVALID_ORIGIN`.
  Sessions are `HttpOnly`, `Secure`, `SameSite=Lax` cookies backed by server-side records.
- **Additional endpoint.** `GET /auth/session` returns the current user or `null`
  and is used by the website at startup.
- **Customers.** `PATCH` changes the name only; the email address cannot be changed.
  Admin deletion removes the customer, account access, task table, document requests,
  all uploaded versions, submissions, invitations, reset tokens, customer-scoped
  idempotency records, and outbox records from the live database. The audit trail is
  retained. Customers cannot be disabled through the API.
- **Uploads.** `multipart/form-data` with `file` and optional `replacesDocumentId`.
  Only PDF, XLSX, CSV, and DOCX are accepted, up to 20,000,000 bytes, and the content
  must match the format (signature checks; office files are inspected for unsafe
  archive contents and macros). Files are scanned by ClamAV before they are stored;
  an unavailable scanner returns `503 SCANNER_UNAVAILABLE`. Files are stored privately
  in the database and served only through the authorised download endpoint.
- **Visibility of versions.** The admin sees and can download only the latest *submitted*
  version of each file. A customer sees their current files plus any pending
  (not yet submitted) uploads. Superseded versions return `404`.
- **Submissions.** Require at least one pending file, and every required request must
  have a current or pending file. A submission with nothing new returns
  `409 NO_CHANGES`; a missing required file returns `409 DOCUMENTS_MISSING`.
- **Idempotency.** `Idempotency-Key` (max 128 characters) is required on document
  submission, task-table publication, and both notification endpoints. Keys are
  scoped to the signed-in user and operation (including the customer). The same key
  and request replays the first response without queuing another email; the same
  key on a different operation or customer is a different intent. Records are kept
  indefinitely unless their customer is deleted.
- **Notifications.** Customer emails after document requests and task-table edits are
  queued only when the website calls the matching `.../notifications` endpoint, which
  it does when the admin agrees in the popup. Emails are written to an outbox in the
  same transaction as the change and sent by a separate worker with retries.
- **Task rules.** A customer may send `status` and `actionsTaken` only; sending
  `name` or `schedule` returns `403`. `actionsTaken` is accepted only when the
  resulting status is `DONE`, and the stored text is kept when the status changes away
  from `DONE`. The task table is returned whole (not paginated).
- **Admin account.** `PATCH /admin/settings` takes `notificationEmail` and
  `currentPassword`; the address changes only after the signed-in admin opens the
  emailed link and calls `POST /admin/email-changes/confirm`, which ends all admin sessions.
  Password resets end the account's sessions. If email is unavailable the operator
  can run `python -m portal.setup_admin --reset-password`.
- **Throttling.** Sign-in, invitation acceptance, password reset, and admin email
  endpoints share a limit of 10 attempts per 15 minutes per client address
  (`429 RATE_LIMITED`), stored in the database so it holds across processes.
- **Audit trail.** Sign-ins, customer creation, activation and deletion, document requests,
  uploads, removals, submissions, downloads, task changes, publication, notifications,
  and account recovery are recorded in `audit_events`, in the same transaction as the action.
