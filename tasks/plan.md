# Implementation plan: customer finance portal

Status: approved and implemented; see [todo.md](todo.md) for verification and the items that need a real environment.

## Overview

Build the approved workflow in independent `backend/` and `frontend/` folders.
The backend contract is [backend/API-SPEC.md](../backend/API-SPEC.md). Build in
small, testable slices, starting with the highest-risk dependency and trust
boundaries rather than generating an entire application at once.

## Proposed stack and structure

- `backend/`: Python 3.14+, Hike (`ihike`), FastAPI, PostgreSQL, and Hike's
  SQLAlchemy persistence integration. Python 3.14 is required by the documented
  Hike release. The registry release is incompatible with the Python/FastAPI
  combination; the tested source revision is pinned in the backend package
  metadata and lockfile.
- `frontend/`: React and TypeScript for a responsive admin and customer
  website. Choose and lock compatible tooling versions during setup.
- One database-backed transactional outbox for durable notification intent,
  with a separate mail worker. Choose an email provider and private file
  storage during implementation; neither is selected by the product spec.
- A configurable file-scanning integration must fail closed when unavailable.
  A development-only substitute must not be confused with a production scanner.
- Suggested layout:

  ```text
  backend/
    src/             API, domain, application, and infrastructure
    tests/           domain, API, and integration tests
    API-SPEC.md
  frontend/
    src/             pages, components, styles, and API client
    tests/           frontend and browser tests
  tasks/
    plan.md
    todo.md
  ```

The proposed framework and database are implementation choices, not changes to
the approved workflow. If they are unsuitable for the intended deployment,
adjust them before implementation.

## Architecture and safety decisions

1. Use Hike aggregates and value objects where they enforce domain rules, and
   verify its SQLAlchemy repository and unit-of-work behavior against the actual
   pinned package before relying on it. Keep authentication and framework
   concerns out of the domain layer.
2. Do not send email from a Hike in-memory domain-event handler: its documented
   handlers run before database commit and external effects cannot be rolled
   back. Write an outbox record in the same database transaction as each
   workflow transition, then let a worker send and retry after commit.
3. Treat uploaded files as sensitive and untrusted. Enforce size and type
   restrictions, quarantine and scan, authorize downloads, and prevent old
   replaced-file URLs from accessing prior versions. Plan physical cleanup and
   retention separately from the visible-version rule.
4. Use secure password hashing, expiring single-use invitation/reset tokens,
   server-side session authorization, CSRF protections, and abuse controls. The
   first admin is created through a non-public deployment-time process.
5. Enforce one task table per customer in the database as well as application
   logic. Use concurrency control for simultaneous admin/customer updates and
   idempotency for retries of submission, publication, and notification.
6. Handle early customer sign-in before any document request exists. Prompt the
   admin before notifying on later document-request additions or published-table
   edits; report notification failures separately from successful saves.
7. Use private storage, a real mail provider, production scanning, HTTPS,
   observability, backup/restore, retention, and deployment configuration
   before accepting real financial documents.

## Task sequence

Detailed acceptance and verification checkpoints are in [todo.md](todo.md):

1. Confirm reproducible Hike, database, frontend, and test setup.
2. Provision and authenticate the single admin.
3. Create a customer, send and accept an invitation, and sign in.
4. Add requested-document management and optional customer notification.
5. Upload, scan, and privately download eligible documents.
6. Submit initial, additional, and replacement documents with durable admin
   notification and idempotent retry.
7. Create and publish the customer's single task table.
8. Let the customer update task status and actions taken.
9. Let the admin edit a published table and optionally notify the customer.
10. Complete admin recovery/settings, operational hardening, end-to-end tests,
    accessibility, and deployment documentation.

## Verification and release gate

- Write tests before implementing each behavior; cover domain rules, API
  authorization, database transactions, concurrency, file handling, and mail
  retries. Test against PostgreSQL for transaction-sensitive behavior rather
  than treating an in-memory repository as proof.
- Exercise the main flows in a real browser at desktop and mobile sizes,
  including empty, error, and notification-failure states.
- Record exact test/build/lint commands after the stack is initialized; do not
  invent commands before the project has them.
- Do not describe the application as production-ready until real email and
  scanning integrations, security review, retention, and deployment controls
  have been configured and verified.

## Risks and assumptions

| Risk | Mitigation |
| --- | --- |
| Hike's documented APIs may differ from the pinned release | First build a tested compatibility proof with Python 3.14 and PostgreSQL. |
| An email is sent but the database write rolls back | Transactional outbox; no external email in pre-commit domain handlers. |
| Uploaded financial files are malicious or exposed | Quarantine, fail-closed scan, strict limits, private storage, authorization tests. |
| Two requests create duplicate tables or submissions | Database constraints, transaction boundaries, idempotency, concurrency tests. |
| Replacing a file reveals an old version or loses the current one | Stage replacement; switch visibility on submission; deny old URLs; test both states. |
| Vendor delivery succeeds but the response is lost | Design retries for possible duplicates; don't claim exactly-once email delivery. |

## Sources

- Hike requirements: https://roeybenarieh.github.io/hike/guide/getting-started/
- Hike persistence: https://roeybenarieh.github.io/hike/guide/repositories-uow/
- Hike event transaction semantics: https://roeybenarieh.github.io/hike/guide/domain-events/
- FastAPI file handling: https://fastapi.tiangolo.com/tutorial/request-files/
- React forms: https://react.dev/reference/react-dom/components/input
- PostgreSQL constraints: https://www.postgresql.org/docs/current/ddl-constraints.html
