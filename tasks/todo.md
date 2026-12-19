# Implementation tasks

Status: **all planned tasks are implemented and verified**, except the items under
"Needs your environment" below, which cannot be proven without real providers.
Commands to run the checks are in the backend and frontend READMEs.

## Done

1. **Foundation.** Backend and frontend tooling with locked dependencies; Hike aggregate saved and
   loaded through PostgreSQL on Python 3.14; test, lint, build, and local-dev commands.
2. **Admin setup and sign-in.** Non-public setup command; server-side sessions; login throttling
   shared across processes; operator password reset.
3. **Customer invitations and activation.** Customer creation queues an invitation; single-use,
   expiring links; reinvitation revokes the old link; customer sign-in.
4. **Document requests.** Create and edit; admin is asked (popup) before the customer is emailed.
5. **Private uploads.** PDF/XLSX/CSV/DOCX, 20 MB, content checks, ClamAV scan that fails closed,
   authorised and audited downloads, cross-customer isolation.
6. **Submissions and replacements.** Required-file rule, one admin email per submission, replacements
   hidden from the admin until submitted and old versions never exposed, idempotent retries.
7. **Task table.** One per customer (database-enforced), draft and publish with email.
8. **Customer task updates.** Status and actions taken only; actions kept when status leaves Done.
9. **Published edits.** Admin edits and removes tasks; popup asks before emailing; a failed email never
   undoes a saved edit and is retried with the same key.
10. **Recovery and hardening.** Password reset, verified admin email change, audit trail, central CSRF
    origin check, request IDs and structured logs, expired-record cleanup, OpenAPI contract
    test, operations guide, reverse-proxy example, dependency audits (no known vulnerabilities).

## How it was verified

- Backend: 38 tests against PostgreSQL (permissions, isolation, concurrency, idempotency, migrations
  up and down, audit, contract), lint and format clean.
- Frontend: 21 tests, lint, type-check, production build.
- Real browser, full workflow against PostgreSQL: admin sign-in, customer creation, invitation
  acceptance, document request with notify popup, task table create/publish, customer upload and
  submit, replacement and second submission, task update, admin view of only the latest file,
  served through Caddy with a strict Content-Security-Policy and no console errors.
- Regression tests were checked to fail when the behaviour they protect is removed.
- Kubernetes: Helm chart exercised on kind with PostgreSQL, a real ClamAV sidecar, and
  ingress-nginx, including upgrades, rollback, network policies, and upload limits.

## Needs your environment

These work in code and tests but were exercised only against stand-ins:

- [ ] **Real SMTP delivery.** The worker was tested with an in-memory sender, not a live mail server.
- [ ] **HTTPS deployment.** `PORTAL_COOKIE_SECURE` defaults to on; only HTTP was exercised locally.
- [ ] **Retention policy.** Decide how long to keep customer documents and records
      ([docs/OPERATIONS.md](../docs/OPERATIONS.md)).
- [ ] **Backups.** Set up and restore-test them.
- [ ] **Hike pin.** Revisit when a Python 3.14-compatible release is published.
