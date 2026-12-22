# Operating the customer portal

This guide covers deploying, running, and maintaining the portal. It records the
decisions an operator must make; some of them (marked **Decide**) are business
or legal choices that code cannot make for you.

## Components

| Component | What it is | Runs as |
| --- | --- | --- |
| Website | Static files built from `frontend/` | Served by a reverse proxy |
| API | FastAPI application, `portal.main:app` | `uvicorn`, bound to `127.0.0.1` |
| Email worker | Sends queued emails with retries | `python -m portal.notifications.worker` |
| Maintenance | Deletes expired sessions, tokens, old emails | `python -m portal.maintenance`, daily |
| PostgreSQL 17 | All data, **including uploaded files** | Managed database or your own server |
| ClamAV (`clamd`) | Scans every upload | Local Unix socket |
| SMTP provider | Delivers email | External service |

The website and API must share **one origin** (see `deploy/Caddyfile.example`). The
API refuses state-changing requests whose `Origin` header is not `PORTAL_ORIGIN`,
which is its protection against cross-site request forgery.

## Running on Kubernetes

A Helm chart in [`k8s/`](../k8s/README.md) deploys every component below (website, API with a
ClamAV sidecar, email worker, migrations as a pre-upgrade hook, and the daily maintenance job),
with container images built from `backend/Dockerfile` and `frontend/Dockerfile`. The rest of this
guide still applies: the chart only replaces the "how do I start each process" steps. You still
provide PostgreSQL, SMTP, ingress, and TLS, and you still make the retention and backup decisions.

## Configuration

All configuration is by environment variable. Keep real values in your secret
manager or a root-only file; never commit them. `backend/.env.example` lists them.

| Variable | Used by | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | all | `postgresql+psycopg://user:password@host/db` |
| `PORTAL_ORIGIN` | API, worker | Public origin, e.g. `https://portal.example.com` (HTTPS in production) |
| `PORTAL_COOKIE_SECURE` | API | Leave unset (secure). `false` only for local HTTP development |
| `CLAMAV_SOCKET` | API | Path to the `clamd` Unix socket. **Uploads are refused without it** |
| `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM` | worker | Outgoing email. STARTTLS with certificate verification is required |
| `PORTAL_ENABLE_API_DOCS` | API | `true` exposes `/docs` and `/openapi.json`. Leave off in production |

## First deployment

1. **Database.** Create a PostgreSQL database and a dedicated user that owns it.
2. **Install.** In `backend/`: `uv sync --locked`. In `frontend/`: `npm ci --ignore-scripts && npm run build`.
3. **Migrate.** `uv run alembic upgrade head`. Run it again on every upgrade, before starting the new API.
4. **Create the admin.** `uv run python -m portal.setup_admin --email you@example.com`
   (the password is typed at a prompt, never passed on the command line).
5. **Scanner.** Install ClamAV, keep signatures current with `freshclam`, and set
   `CLAMAV_SOCKET`. The API talks to `clamd` over the socket only.
   Never expose a `clamd` TCP port to a network.
6. **API.** `uv run uvicorn portal.main:app --host 127.0.0.1 --port 8765 --proxy-headers --forwarded-allow-ips=127.0.0.1`.
   `--proxy-headers` makes login throttling see the real client address; only trust
   the proxy's address, never `*`.
7. **Worker.** Run the email worker as a second supervised process (restart on exit).
8. **Proxy.** Serve `frontend/dist` and proxy `/api/*` as in `deploy/Caddyfile.example`.
   It adds the Content-Security-Policy and HTTPS headers and limits upload size.
9. **Schedule maintenance** daily, for example with a systemd timer or cron:
   `uv run python -m portal.maintenance`.
10. **Check.** Sign in, add a test customer you control, accept the invitation, upload a
    PDF, submit it, and confirm the admin email arrives.

On NixOS, if the native regex library cannot find `libstdc++.so.6`, set
`LD_LIBRARY_PATH` to the `stdenv.cc.cc.lib` output before starting any backend process.

## Data, retention, and backups (**Decide**)

- **Uploaded documents are stored inside PostgreSQL** (private, never served as static
  files, every download authorised and audited). Database backups therefore contain
  financial documents: encrypt backups, restrict access, and test restores.
- **Retention is not automatic for business records.** Documents, submissions, task
  tables, the audit trail, and idempotency records stay until deleted. Decide how long
  you must (and may) keep customer financial documents under the rules that apply to
  you, then document the deletion procedure and tell customers. Replaced files are
  hidden from the admin but remain in the database until the customer is deleted or
  they are purged separately.
- **Automatic cleanup** (`portal.maintenance`) removes: expired sessions; used, expired,
  or revoked invitations and security links after 30 days; finished emails after 90 days;
  login-throttling counters after one day.
- **Backups.** Take at least daily database backups, keep copies off the server, and
  rehearse a restore before go-live. Restoring a backup also restores old sessions
  until they expire; end all sessions after a restore by running
  `DELETE FROM admin_sessions; DELETE FROM customer_sessions;`.
- **Removing a customer** through the admin API removes their account, sessions,
  invitations, task table, document requests and all file versions, submissions,
  reset tokens, customer-scoped idempotency records, and outbox records from the live
  database. Audit events remain. A standalone file deletion removes only that submitted
  version, not older hidden versions or a pending replacement. Neither operation
  securely erases backups or retracts emails already sent or in progress. A restore
  may reintroduce deleted data, so account for deletions in your restore procedure.

## What to monitor

The API and worker write one JSON object per line to standard error. Useful events:

| Event | Meaning |
| --- | --- |
| `http_request` | Every request: method, path, status, duration, `requestId` (also returned as `X-Request-ID`) |
| `login_failed` | A rejected sign-in (no email address is logged) |
| `unhandled_error` | A bug; the traceback follows. Customers only see a generic message |
| `email_delivery_failed` / `email_delivery_sent` | Worker results, per attempt |
| `maintenance_completed` | Counts of records removed |

Alert on: sustained 5xx responses, `unhandled_error`, emails stuck in `PENDING`/`FAILED`,
the worker not running, `clamd` or database being unreachable, and a failed backup.

Quick checks (run in `psql`):

```sql
-- Emails waiting or failed
SELECT event_type, status, attempts, created_at FROM outbox_messages
WHERE status IN ('PENDING','FAILED') ORDER BY created_at;
-- Recent security-relevant activity
SELECT occurred_at, actor_role, action, subject_type FROM audit_events
ORDER BY occurred_at DESC LIMIT 50;
```

The audit trail records who did what (sign-ins, customer creation, document requests,
uploads, submissions, **downloads**, task changes, publication, password and email
changes). It never stores passwords, links, or file contents.

## Runbook

**Customers say they received no email.** Check the worker is running, then the outbox
query above. `FAILED` means eight attempts failed: fix the SMTP settings, then set the
row back with `UPDATE outbox_messages SET status='PENDING', attempts=0, next_attempt_at=now() WHERE id=...`.
Invitation and reset emails are cancelled automatically once their link expires or is
used; use "Resend invitation" in the admin screen for a new one.

**Uploads fail with "scanning is unavailable".** The API fails closed when `clamd` is
missing, stopped, or unresponsive. Restore `clamd`; no customer data is lost.

**The admin forgot the password and email is not working.** On the server, with
`DATABASE_URL` set: `uv run python -m portal.setup_admin --reset-password`. This ends
every admin session and is recorded in the audit trail.

**Customers are locked out by throttling.** Sign-in, invitation, and reset attempts are
limited to 10 per 15 minutes per client address, shared across those actions. Wait
15 minutes. If many customers share one address (for example an office), raise the
limit in code deliberately rather than disabling it.

**An invitation or reset link no longer works.** Links are single-use and expire
(invitations after 2 days, resets after 1 hour, admin email changes after 24 hours).
Issue a new one.

## Security checklist before go-live

- [ ] HTTPS only, with `PORTAL_ORIGIN` set to the exact public origin; `PORTAL_COOKIE_SECURE` unset.
- [ ] API and `clamd` bound to local interfaces only; database not reachable from the internet.
- [ ] Reverse proxy sets the headers in `deploy/Caddyfile.example` and strips client-supplied forwarding headers.
- [ ] Strong, unique admin password; SMTP credentials stored as secrets.
- [ ] `freshclam` signature updates running.
- [ ] Backups encrypted, off-server, and restore-tested.
- [ ] Retention and deletion policy decided and communicated.
- [ ] `npm audit` and a Python dependency audit run against the lockfiles before each release.
- [ ] The Hike dependency pin (see `backend/README.md`) reviewed when a compatible release exists.

## Known limitations

- Single administrator and single task table per customer, by design.
- Customer email addresses cannot be changed after creation.
- Customers cannot be deleted or disabled from the website; deletion is available via the admin API.
- Uploaded documents live in the database; very large volumes call for object storage.
- There is no screen for the audit trail or the email outbox; use the queries above.
