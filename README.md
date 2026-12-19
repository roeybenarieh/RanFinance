# Customer finance portal

A website where one admin and the customers they manage exchange documents and tasks.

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
