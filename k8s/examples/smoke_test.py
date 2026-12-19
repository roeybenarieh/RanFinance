"""End-to-end smoke test for a portal release installed with the DEV values.

It signs in as the admin, invites and activates a customer, uploads a clean file and the
standard EICAR test virus, submits, and checks the results. It reads invitation tokens
straight from the throwaway database in examples/postgres-dev.yaml, so it only works
against that setup, never against a real deployment. See k8s/README.md.

    kubectl -n portal port-forward svc/portal-web 18080:80 &
    cd backend && uv run python ../k8s/examples/smoke_test.py

Settings (environment variables, with defaults for the kind example):
    PORTAL_BASE        http://127.0.0.1:18080      where the website service is reachable
    PORTAL_ORIGIN      https://portal.example.test the origin configured in the release
    ADMIN_EMAIL        admin@example.com
    ADMIN_PASSWORD     (required)
    PORTAL_NAMESPACE   portal
"""

import os
import subprocess
import sys
import uuid

import httpx2

BASE = os.environ.get("PORTAL_BASE", "http://127.0.0.1:18080")
ORIGIN = os.environ.get("PORTAL_ORIGIN", "https://portal.example.test")
NAMESPACE = os.environ.get("PORTAL_NAMESPACE", "portal")
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")
EMAIL = f"smoke.{uuid.uuid4().hex[:8]}@example.com"
CUSTOMER_PASSWORD = "smoke test customer password"
# ClamAV's EICAR signature matches a whole file, so the test virus must be the entire content.
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
CLEAN_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF\n"


def sql(query: str) -> str:
    result = subprocess.run(
        ["kubectl", "-n", NAMESPACE, "exec", "deploy/portal-postgres", "--",
         "psql", "-U", "portal", "-d", "portal", "-tAc", query],
        capture_output=True, text=True, check=True,
    )
    return result.stdout.strip()


def check(label: str, ok: bool, detail: object = "") -> None:
    print(("PASS " if ok else "FAIL ") + label + ("" if ok else f"  [{detail}]"))
    if not ok:
        sys.exit(1)


def main() -> None:
    if not ADMIN_PASSWORD:
        sys.exit("Set ADMIN_PASSWORD to the password you gave setup_admin.")
    # Repeated runs come from one address and would hit the sign-in limit; this database is disposable.
    sql("delete from login_attempt_windows")

    admin = httpx2.Client(base_url=BASE, headers={"Origin": ORIGIN})
    customer = httpx2.Client(base_url=BASE, headers={"Origin": ORIGIN})

    page = admin.get("/")
    check("the website is served with a Content-Security-Policy",
          page.status_code == 200 and "default-src" in page.headers.get("content-security-policy", ""))
    r = admin.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    check("admin signs in through the website proxy", r.status_code == 200, r.text)
    r = admin.post("/api/v1/customers", json={"name": "Smoke Customer", "email": EMAIL})
    check("admin creates a customer (the schema was migrated)", r.status_code == 201, r.text)
    cid = r.json()["id"]

    token = sql("select payload->>'token' from outbox_messages "
                f"where event_type='CUSTOMER_INVITED' and recipient='{EMAIL}' order by created_at desc limit 1")
    r = customer.post("/api/v1/auth/invitations/accept", json={"token": token, "password": CUSTOMER_PASSWORD})
    check("customer activates from the invitation", r.status_code == 200, r.text)
    r = customer.post("/api/v1/auth/login", json={"email": EMAIL, "password": CUSTOMER_PASSWORD})
    check("customer signs in", r.status_code == 200, r.text)

    rid = admin.post(f"/api/v1/customers/{cid}/document-requests", json={"name": "Statement"}).json()["id"]
    upload = f"/api/v1/customers/{cid}/document-requests/{rid}/documents"
    r = customer.post(upload, files={"file": ("statement.pdf", CLEAN_PDF, "application/pdf")})
    check("a clean PDF is accepted after a ClamAV scan", r.status_code == 201, r.text)
    r = customer.post(upload, files={"file": ("eicar.csv", EICAR, "text/csv")})
    check("the EICAR test virus is rejected",
          r.status_code == 422 and r.json()["error"]["code"] == "UNSAFE_FILE", r.text)
    stored = sql("select count(*) from documents d join document_requests q on q.id=d.request_id "
                 f"where q.customer_id='{cid}'")
    check("the rejected file was not stored", stored == "1", stored)

    headers = {"Idempotency-Key": "smoke-1"}
    r = customer.post(f"/api/v1/customers/{cid}/document-submissions", headers=headers)
    check("customer submits the documents", r.status_code == 201, r.text)
    r = customer.post(f"/api/v1/customers/{cid}/document-submissions", headers=headers)
    check("a retry with the same key is replayed", r.status_code == 201, r.text)
    queued = sql("select count(*) from outbox_messages where event_type='ADMIN_DOCUMENTS_SUBMITTED' "
                 f"and subject_id='{cid}'")
    check("exactly one admin email was queued", queued == "1", queued)

    listing = admin.get(f"/api/v1/customers/{cid}/document-requests").json()
    file_id = listing["data"][0]["documents"][0]["id"]
    r = admin.get(f"/api/v1/customers/{cid}/documents/{file_id}/download")
    check("admin downloads the submitted file", r.status_code == 200 and r.content == CLEAN_PDF)

    forged = httpx2.Client(base_url=BASE, headers={"Origin": "https://evil.example"})
    r = forged.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "x"})
    check("a request from a foreign origin is rejected", r.status_code == 403, r.status_code)
    r = httpx2.get(BASE + "/docs")
    check("API docs are not exposed", '<div id="root">' in r.text)
    print("\nAll smoke checks passed.")


if __name__ == "__main__":
    main()
