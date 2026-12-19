# Backend

Python 3.14+, FastAPI, PostgreSQL, and [Hike](https://roeybenarieh.github.io/hike/)
(domain model and persistence). It implements the whole workflow described in
[API-SPEC.md](API-SPEC.md): admin and customer sign-in, invitations, document
requests, private uploads with virus scanning, submissions, task tables,
password recovery, an email outbox with a worker, and an audit trail.

The machine-readable contract is [openapi.json](openapi.json); a test fails if it
drifts from the code (`uv run python -m portal.export_openapi` regenerates it).
To deploy and operate it, read [../docs/OPERATIONS.md](../docs/OPERATIONS.md).

## Layout

```text
src/portal/
  domain/            Hike domain model (customer aggregate)
  infrastructure/    Hike + SQLAlchemy persistence wiring
  auth/              sessions, login throttling, recovery, admin settings
  customers/         customer accounts and invitations
  workflows/         documents, uploads, scanning, submissions, tasks, idempotency
  notifications/     email outbox, SMTP delivery, worker
  audit.py           append-only audit trail
  maintenance.py     deletes expired operational records
migrations/          Alembic migrations (run before starting a new version)
tests/               unit and PostgreSQL integration tests
```

## Container image

`Dockerfile` builds one image used for the API, the email worker, migrations, and cleanup:
`docker build -t portal-backend:0.1.0 .` (it needs GitHub access to fetch the pinned Hike
revision). It runs as a non-root user and works with a read-only filesystem. To deploy on
Kubernetes see [../k8s/README.md](../k8s/README.md).

## Hike dependency

The registry release of `ihike` 0.1.0 depends on Pydantic 1, which does not
support Python 3.14, so FastAPI cannot import. The backend therefore pins the Hike
Git repository to one exact documented revision in `pyproject.toml` (and `uv.lock`).
The `resilience` extra is needed because that revision imports it at the top level.
Reevaluate the pin when a compatible Hike release is published.

## Local setup

Install dependencies with `uv sync --locked`. The example below starts a
**disposable PostgreSQL container with a publicly known development-only password**;
never put real data in it.

```bash
docker run --detach --rm --name finance-portal-local-db \
  --env POSTGRES_USER=portal --env POSTGRES_PASSWORD=local-development-only \
  --env POSTGRES_DB=portal_dev --publish 127.0.0.1:55432:5432 postgres:17

export DATABASE_URL='postgresql+psycopg://portal:local-development-only@127.0.0.1:55432/portal_dev'
export PORTAL_ORIGIN='http://127.0.0.1:5173'   # exact origin of the website
export PORTAL_COOKIE_SECURE=false              # local HTTP only
uv sync --locked
uv run alembic upgrade head
uv run python -m portal.setup_admin --email admin@example.com
uv run uvicorn portal.main:app --host 127.0.0.1 --port 8765
```

Uploads need a scanner (`CLAMAV_SOCKET`, see operations guide); without one the API
refuses them rather than accepting unscanned files. Emails are queued in the
database; run `uv run python -m portal.notifications.worker` (needs the `SMTP_*`
variables and an HTTPS `PORTAL_ORIGIN`) to send them. In development you can read a
queued message instead, for example the invitation link:

```sql
SELECT event_type, recipient, payload FROM outbox_messages ORDER BY created_at DESC;
```

On NixOS, if the native regex library cannot find `libstdc++.so.6`:

```bash
export LD_LIBRARY_PATH="$(nix eval --raw nixpkgs#stdenv.cc.cc.lib)/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
```

## Checks

Integration tests need a **separate disposable PostgreSQL database**. Each test runs
in its own temporary schema, but never point `TEST_DATABASE_URL` at real data.

```bash
docker exec finance-portal-local-db createdb -U portal portal_test
export TEST_DATABASE_URL='postgresql+psycopg://portal:local-development-only@127.0.0.1:55432/portal_test'
uv run pytest
uv run ruff check src tests migrations
uv run ruff format --check src tests migrations
uv build
```
