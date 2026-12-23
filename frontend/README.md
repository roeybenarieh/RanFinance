# Frontend

React and TypeScript website for admins and customers.

The YourFinTec interface is in Hebrew and uses a right-to-left layout, with
left-to-right isolation for email addresses and other mixed-direction content.
The self-hosted Assistant font and its Open Font License are in `public/fonts/`.

- **Admin:** sign in, add customers (an invitation email is queued), request documents,
  download submitted files, build and publish a customer's task table, edit it later,
  change the account email, reset the password, and delete customers, submitted files,
  or individual tasks after confirmation. Deleting a customer also removes associated
  live data. After adding a document request or editing a published table, a popup
  asks whether to email the customer.
- **Customer:** accept the emailed invitation and choose a password, upload and submit
  requested documents (PDF, XLSX, CSV, DOCX; up to 20 MB), replace files later, view
  the published task table, and update each task's status and actions taken.

Sessions are server-side cookies set by the API; the website stores no tokens, and
emailed one-time links are removed from the address bar as soon as the page reads them.
The API contract is [../backend/openapi.json](../backend/openapi.json).

## Run it locally

Start the backend first ([../backend/README.md](../backend/README.md)), then:

```bash
npm ci --ignore-scripts
npm run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173`. The dev server forwards `/api` to
`http://127.0.0.1:8765`, and the backend's `PORTAL_ORIGIN` must be exactly
`http://127.0.0.1:5173`.

## Checks and build

```bash
npm test          # component and workflow tests (mocked API)
npm run lint
npm run build     # type-check, then production bundle in dist/
```

`Dockerfile` builds a container with the compiled site and Caddy
(`docker build -t portal-web:0.1.0 .`); the Helm chart in [../k8s/README.md](../k8s/README.md)
supplies the Caddy configuration. To serve `dist/` yourself, proxy `/api` from one origin with the example in
[../deploy/Caddyfile.example](../deploy/Caddyfile.example); see
[../docs/OPERATIONS.md](../docs/OPERATIONS.md).
