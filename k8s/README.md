# Kubernetes (Helm chart)

[`portal/`](portal) deploys the whole system. Read [../docs/OPERATIONS.md](../docs/OPERATIONS.md)
first for what each part does and the decisions you must make (retention, backups).

| Resource | What it is |
| --- | --- |
| `web` Deployment + Service | Caddy serving the built website and proxying `/api` to the API; security headers, body-size limit, real-client-address handling |
| `api` Deployment + Service | The FastAPI backend, **plus a ClamAV sidecar** that scans every upload |
| `worker` Deployment | Sends queued emails (retries with backoff) |
| `migrate` Job (Helm hook) | `alembic upgrade head` before every install and upgrade; a failure stops the release |
| `maintenance` CronJob | Daily cleanup of expired sessions, links, and old emails |
| Ingress | One host, one origin: everything goes to the website pods |
| PodDisruptionBudgets, NetworkPolicies | Optional hardening (see below) |

**Not included on purpose:** the PostgreSQL database. The portal stores customers' financial
documents in it, so use a managed or operator-run PostgreSQL with backups. Your database,
SMTP account, ingress controller, and TLS certificates are prerequisites.

## 1. Build and publish the images

### Project releases

The project has one release version for both images. Update the chart's `version`
and `appVersion`, then commit the release changes and push a Git tag such as `v0.2.0`.
The `Build release images` GitHub Actions
workflow tests the backend and frontend, then builds and publishes:

- `ghcr.io/roeybenarieh/ranfinance-backend:v0.2.0`
- `ghcr.io/roeybenarieh/ranfinance-web:v0.2.0`

Release tags must use the `vMAJOR.MINOR.PATCH` format. The workflow uses the
repository's `GITHUB_TOKEN`; the repository must have write access to both GHCR
packages. If publishing fails, make sure both packages are linked to the repository
or grant it access in the packages' Actions settings.

The chart's `version` omits the leading `v`; `appVersion` includes it to match
the image tags. Publishing does **not** deploy. Wait for both image pushes to
succeed, then update the backend and web image references in
[`values/finance.yaml`](values/finance.yaml) to the same release and their respective
digests. Commit those changes and run the `Deploy` workflow manually from `main`;
the release tag predates the digest update. The workflow checks that the pinned
images exist before updating the deploy branch. If a
release run publishes only one image before failing, fix the failure and rerun it
before deploying.

### Manual image builds

```bash
docker build -t registry.example.com/portal/backend:v0.2.0 backend/
docker build -t registry.example.com/portal/web:v0.2.0     frontend/
docker push registry.example.com/portal/backend:v0.2.0
docker push registry.example.com/portal/web:v0.2.0
```

The backend image runs as a non-root user and works with a read-only filesystem. It needs
network access to GitHub at **build** time, because the Hike library is pinned to a Git
revision (see [../backend/README.md](../backend/README.md)).

## 2. Create the database Secret

The chart never accepts passwords as values (Helm stores values in the release history,
inside the cluster). Create a Secret yourself:

```bash
kubectl create namespace portal
kubectl -n portal create secret generic portal-secrets \
  --from-literal=DATABASE_URL='postgresql+psycopg://USER:PASSWORD@HOST:5432/DBNAME' \
  --from-literal=SMTP_USERNAME='...' \
  --from-literal=SMTP_PASSWORD='...'
```

`DATABASE_URL` is required; the two SMTP keys are optional (leave both out for an
unauthenticated relay). Use your secret manager or an operator such as External Secrets if
you have one.

## 3. Install

Copy [`examples/values-production.yaml`](examples/values-production.yaml), replace every
`CHANGE`, and install:

```bash
helm install portal ./k8s/portal -n portal -f my-values.yaml --wait --timeout 12m
```

Then create the single administrator (the password is typed at a prompt):

```bash
kubectl -n portal exec -it deploy/portal-api -c api -- \
  python -m portal.setup_admin --email you@example.com
```

Verify with `helm test portal -n portal` (loads the page and the API health through the
website service) and sign in at your `portal.origin`.

The install fails early with a plain message if something required is missing or
inconsistent, for example a non-HTTPS origin with secure cookies, or the email worker
enabled without an SMTP host.

## Upgrading, rolling back, and what happens on failure

```bash
helm upgrade portal ./k8s/portal -n portal -f my-values.yaml --wait
helm rollback portal <revision> -n portal
```

- The migration Job runs **before** new pods are rolled out. If it fails, the upgrade stops,
  the running pods are left untouched, and the failed Job and its logs are kept
  (`kubectl -n portal logs job/portal-migrate`).
- Old pods keep serving while new ones start, so a migration must work with the **previous**
  version of the code (add first, remove in a later release). Rolling back does not undo migrations.
- `kubectl port-forward svc/...` is pinned to one pod; start it again after an upgrade.

## Configuration you will most likely change

| Value | Purpose |
| --- | --- |
| `portal.origin` | The exact public origin, e.g. `https://portal.example.com`. Required |
| `secrets.existingSecret` | Name of the Secret from step 2. Required |
| `backend.image`, `web.image` | Your registry paths and tag (default tag is the chart `appVersion`) |
| `ingress.host`, `.className`, `.tls.secretName`, `.annotations` | Public routing. The default annotation raises ingress-nginx's 1 MB body limit to 25 MB; other controllers need their own equivalent |
| `worker.smtp.host`, `.port`, `.from` | Outgoing email. Required while `worker.enabled` |
| `api.replicas`, `web.replicas` | Scale here; PodDisruptionBudgets are created above one replica |
| `clamav.resources` | clamd holds its signature database in memory: plan for about 1 GiB per API pod |
| `network.trustedProxyCidrs` | Addresses allowed to report a visitor's real address; must cover your ingress controller pods and nothing clients reach directly |
| `networkPolicy.enabled` | Restricts the API to the website pods and the website to your ingress controller's namespace. Needs a CNI that enforces NetworkPolicy |
| `maintenance.schedule` | When the daily cleanup runs |

Every value, with comments, is in [`portal/values.yaml`](portal/values.yaml); a JSON schema
rejects wrong types and unknown secret settings.

## Design notes

- **One origin.** The API only accepts state-changing requests whose `Origin` is exactly
  `portal.origin`, so the website and API must share an origin. The website pods proxy `/api`,
  which also keeps the ingress to a single rule.
- **ClamAV as a sidecar, over a Unix socket.** `clamd` has no authentication, so it must never
  listen on the network. The socket lives in a volume private to each API pod. The sidecar runs
  unprivileged with no capabilities (its stock start script needs root and opens a TCP port, so the
  chart starts `freshclam` and `clamd` directly). Signatures are in the image and refreshed by
  `freshclam` (needs outbound access to `database.clamav.net`); if `freshclam` stops, the container
  is restarted rather than left scanning with stale signatures. If the scanner is down, uploads
  are refused (`503`), never accepted unscanned. The cost is about 1 GiB of memory per API replica.
- **Real client address.** Sign-in throttling is per address. The ingress passes the visitor's
  address, Caddy trusts it only from `network.trustedProxyCidrs`, and forwards a single address to
  the API, which again trusts it only from those ranges. Configure these ranges narrowly and ensure
  that the ingress sanitizes incoming forwarding headers. If the ingress is behind a trusted load
  balancer, configure its forwarded-header and trusted-proxy settings for that topology; do not
  blindly trust headers from arbitrary clients.
- **Hardening.** Every container runs as non-root with all capabilities dropped, privilege
  escalation off, a read-only root filesystem (the ClamAV container needs a writable one for
  signatures), and the default seccomp profile. No pod mounts a service account token.
- **Pod-spread and rollout.** Replicas spread across nodes when possible. API rollouts surge by one
  pod and never drop below the desired count.

## Try it locally with kind

This needs Docker, `kind`, `kubectl`, and `helm`, and about 3 GiB of free memory. Use a **dedicated
kubeconfig** so none of your real clusters is touched.

```bash
export KUBECONFIG=/tmp/portal-kind.kubeconfig        # every command below uses only this file
kind create cluster --name portal-test --kubeconfig "$KUBECONFIG"

docker build -t portal-backend:v0.2.0 backend/ && docker build -t portal-web:v0.2.0 frontend/
docker pull clamav/clamav:1.4 && docker pull postgres:17      # kind can only load images that exist locally
kind load docker-image portal-backend:v0.2.0 portal-web:v0.2.0 clamav/clamav:1.4 postgres:17 --name portal-test

kubectl create namespace portal
kubectl apply -n portal -f k8s/examples/postgres-dev.yaml       # throwaway database, no persistence
kubectl -n portal create secret generic portal-secrets \
  --from-literal=DATABASE_URL='postgresql+psycopg://portal:dev-only-password@portal-postgres:5432/portal'

helm install portal ./k8s/portal -n portal -f k8s/examples/values-kind.yaml --wait --timeout 12m
printf 'a long admin password\na long admin password\n' | \
  kubectl -n portal exec -i deploy/portal-api -c api -- python -m portal.setup_admin --email admin@example.com

kubectl -n portal port-forward svc/portal-web 18080:80 &
(cd backend && ADMIN_PASSWORD='a long admin password' uv run python ../k8s/examples/smoke_test.py)

kind delete cluster --name portal-test
```

[`examples/values-kind.yaml`](examples/values-kind.yaml) uses plain HTTP and insecure cookies, so it is
for local testing only. The smoke test directly reads invitation tokens and clears login rate-limit
records in the throwaway database; never run it against real customer data.

## What has been verified

On a kind cluster (Kubernetes with the default CNI, ingress-nginx, a throwaway PostgreSQL):

- install with the migration hook; `helm test`; upgrade, rollback, and a failed migration that stops
  the upgrade and leaves the running pods alone;
- the smoke test through the website service: sign-in, invitation, a clean upload accepted, the EICAR
  test virus rejected by the real ClamAV sidecar and not stored, submission with retry, one email queued;
- uploads through a real ingress: 19.9 MB accepted, 21 MB refused by the API, 30 MB refused before the API;
- uploads refused with `503` when the scanner is disabled;
- running containers: non-root, no capabilities, read-only filesystem;
- NetworkPolicy enforcement (allowed path works, unrelated pods blocked);
- forged client addresses ignored, trusted ones honored;
- the worker retrying with backoff against an unreachable mail server;
- the production example values accepted by the API server (`--dry-run=server`).

**Not verified here:** delivery through a real SMTP server, TLS certificate issuance, multi-node
scheduling and disruption handling, other ingress controllers, and a production-grade database. Test
those in your own environment before relying on them.

## Uninstall

`helm uninstall portal -n portal` removes the portal. Your Secret and your database (including every
uploaded document) are not touched.
