import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import App from "./App";
import { admin, customerSession, mockApi, signedOut } from "./test-utils";

const emptyCustomers = { data: [], pagination: { page: 1, pageSize: 20, totalItems: 0 } };

function fillSignIn(email: string, password: string) {
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("signing in", () => {
  it("signs an admin in and out using the server session", async () => {
    let signedIn = false;
    const server = mockApi({
      "GET /api/v1/auth/session": () => ({ json: signedIn ? admin : signedOut }),
      "POST /api/v1/auth/login": () => {
        signedIn = true;
        return { json: admin };
      },
      "GET /api/v1/customers?page=1&pageSize=20": { json: emptyCustomers },
      "POST /api/v1/auth/logout": () => {
        signedIn = false;
        return { json: {} };
      },
    });
    render(<App />);

    await screen.findByRole("heading", { name: "Sign in" });
    fillSignIn("admin@example.com", "a long enough password");
    expect(await screen.findByText("No customers yet. Add your first customer below.")).toBeTruthy();
    expect(server.find("POST /api/v1/auth/login")[0].request.body).toEqual({
      email: "admin@example.com",
      password: "a long enough password",
    });

    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeTruthy();
  });

  it("shows one generic message when credentials are rejected", async () => {
    mockApi({
      "GET /api/v1/auth/session": { json: signedOut },
      "POST /api/v1/auth/login": {
        status: 401,
        json: { error: { code: "INVALID_CREDENTIALS", message: "Invalid email or password." } },
      },
    });
    render(<App />);
    await screen.findByRole("heading", { name: "Sign in" });
    fillSignIn("someone@example.com", "wrong password here");
    expect((await screen.findByRole("alert")).textContent).toBe("Invalid email or password.");
  });

  it("restores an existing customer session", async () => {
    mockApi({
      "GET /api/v1/auth/session": { json: customerSession },
      "GET /api/v1/customers/c1/document-requests?page=1&pageSize=100": {
        json: { data: [], pagination: { page: 1, pageSize: 100, totalItems: 0 } },
      },
      "GET /api/v1/customers/c1/task-table": {
        status: 404,
        json: { error: { code: "NOT_FOUND", message: "Task table not found." } },
      },
    });
    render(<App />);
    expect(await screen.findByText("jane@example.com")).toBeTruthy();
    expect(await screen.findByText(/Your tasks will appear here/)).toBeTruthy();
  });

  it("requests a password reset without revealing whether the account exists", async () => {
    const server = mockApi({
      "GET /api/v1/auth/session": { json: signedOut },
      "POST /api/v1/auth/password-resets": { json: { message: "queued" } },
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Forgot your password?" }));
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "nobody@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Send reset link" }));
    expect((await screen.findByRole("status")).textContent).toContain("If an account exists");
    expect(server.find("POST /api/v1/auth/password-resets")).toHaveLength(1);
  });
});

describe("emailed links", () => {
  it("activates an invited account and removes the token from the address bar", async () => {
    window.history.replaceState(null, "", "/#invite=one-time-token");
    const server = mockApi({
      "GET /api/v1/auth/session": { json: signedOut },
      "POST /api/v1/auth/invitations/accept": { json: customerSession },
    });
    render(<App />);

    fireEvent.change(await screen.findByLabelText("New password"), {
      target: { value: "a long enough password" },
    });
    fireEvent.change(screen.getByLabelText("Confirm password"), {
      target: { value: "a long enough password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Activate account" }));

    expect(await screen.findByText("Your password is set. Sign in to continue.")).toBeTruthy();
    expect(server.find("POST /api/v1/auth/invitations/accept")[0].request.body).toEqual({
      token: "one-time-token",
      password: "a long enough password",
    });
    expect(window.location.hash).toBe("");
  });

  it("picks up a link opened while the portal is already showing", async () => {
    mockApi({ "GET /api/v1/auth/session": { json: signedOut } });
    render(<App />);
    await screen.findByRole("heading", { name: "Sign in" });
    window.location.hash = "#invite=later-token";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(await screen.findByLabelText("New password")).toBeTruthy();
    expect(window.location.hash).toBe("");
  });

  it("does not submit mismatched passwords", async () => {
    window.history.replaceState(null, "", "/#reset=abc");
    const server = mockApi({ "GET /api/v1/auth/session": { json: signedOut } });
    render(<App />);
    fireEvent.change(await screen.findByLabelText("New password"), {
      target: { value: "a long enough password" },
    });
    fireEvent.change(screen.getByLabelText("Confirm password"), {
      target: { value: "a different long password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Update password" }));
    expect((await screen.findByRole("alert")).textContent).toBe("The passwords do not match.");
    expect(server.calls.filter((call) => call.key.startsWith("POST"))).toHaveLength(0);
  });

  it("asks an admin to confirm a new email address", async () => {
    window.history.replaceState(null, "", "/#verifyEmail=verify-token");
    const server = mockApi({
      "GET /api/v1/auth/session": { json: admin },
      "POST /api/v1/admin/email-changes/confirm": { json: { message: "ok" } },
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Confirm new email" }));
    expect(await screen.findByText(/Your email was updated/)).toBeTruthy();
    expect(server.find("POST /api/v1/admin/email-changes/confirm")[0].request.body).toEqual({
      token: "verify-token",
    });
  });
});
