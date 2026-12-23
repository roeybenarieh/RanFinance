# Customer finance portal

A website where one admin and the customers they manage exchange documents and tasks.

## Run locally with Docker Compose

```bash
just run
```

On a new database, this creates the admin account using the development credentials
in `justfile`. If an admin already exists, its credentials are left unchanged.
The password is stored in plain text in the recipe; do not reuse it or use it for
anything other than disposable local development.

Open http://localhost:8080. Initial startup can take several minutes while ClamAV loads
its signatures; it needs roughly 1 GiB of memory. PostgreSQL data persists in the
`postgres-data` volume. `docker compose down` stops the stack; adding `-v` permanently
deletes the database and uploaded documents.

This is **for local development only**: it uses a known database password, HTTP and
insecure cookies, and binds the website to localhost. The email worker is disabled by
default, so invitations and notifications stay queued. To test an invitation locally,
retrieve its token from the disposable database and open the invitation link manually:

```bash
docker compose exec db psql -U portal -d portal -c \
  "select recipient, payload->>'token' from outbox_messages where event_type='CUSTOMER_INVITED' order by created_at desc"
```

Open `http://localhost:8080/#invite=TOKEN`, substituting the token from that output.
Treat invitation tokens like passwords.

The optional `email` profile requires a reachable SMTP relay with STARTTLS and an HTTPS
`PORTAL_ORIGIN` (the worker rejects HTTP). Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`,
and, if needed, `SMTP_USERNAME` and `SMTP_PASSWORD`, then use
`docker compose --profile email up -d`. The HTTPS origin must actually route to this
stack. The Compose configuration still has insecure cookies and is not a production
deployment; see [docs/OPERATIONS.md](docs/OPERATIONS.md) and [k8s/](k8s/README.md).

## How it works

1. The admin adds a customer; the customer receives an email invitation and creates a password.
2. The admin requests documents; the customer uploads and submits them; the admin is emailed.
3. The admin builds a task table (name, schedule, status, actions taken) and publishes it;
   the customer is emailed, then updates status and actions taken. The admin can keep
   editing and chooses whether to email the customer about each change.

Layout:

- [backend/](backend/README.md) — Python API (FastAPI, PostgreSQL, [Hike](https://roeybenarieh.github.io/hike/)), migrations, tests
- [frontend/](frontend/README.md) — React website and tests
- [docs/OPERATIONS.md](docs/OPERATIONS.md) — deploying, configuring, backing up, monitoring
- [k8s/](k8s/README.md) — Helm chart (website, API with virus scanning, email worker, migrations, cleanup job)
- [deploy/](deploy/Caddyfile.example) — reverse-proxy example for a plain server
- [backend/API-SPEC.md](backend/API-SPEC.md) and [backend/openapi.json](backend/openapi.json) — the API design and contract
- [tasks/](tasks/todo.md) — plan and task status

**Status:** the full workflow is built and tested (backend, frontend, and a real-browser
run against PostgreSQL). Before real customer data goes in, complete the checklist in
[docs/OPERATIONS.md](docs/OPERATIONS.md): real SMTP and ClamAV, HTTPS, backups, and a
retention decision.
