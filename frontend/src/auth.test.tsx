import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import App from "./App";
import { admin, customerSession, mockApi, signedOut } from "./test-utils";

const emptyCustomers = { data: [], pagination: { page: 1, pageSize: 20, totalItems: 0 } };

function fillSignIn(email: string, password: string) {
  fireEvent.change(screen.getByLabelText("כתובת אימייל"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("סיסמה"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "כניסה לחשבון" }));
}

describe("signing in", () => {
  it("shows the YourFinTec sign-in in Hebrew with a left-to-right email field", async () => {
    mockApi({ "GET /api/v1/auth/session": { json: signedOut } });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "כניסה לחשבון" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "YourFinTec" })).toBeTruthy();
    expect(screen.getByLabelText("כתובת אימייל").getAttribute("dir")).toBe("ltr");
  });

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

    await screen.findByRole("heading", { name: "כניסה לחשבון" });
    fillSignIn("admin@example.com", "a long enough password");
    expect(await screen.findByText("עדיין אין לקוחות. אפשר להוסיף את הלקוח הראשון כאן.")).toBeTruthy();
    expect(server.find("POST /api/v1/auth/login")[0].request.body).toEqual({
      email: "admin@example.com",
      password: "a long enough password",
    });

    fireEvent.click(screen.getByRole("button", { name: "יציאה" }));
    expect(await screen.findByRole("heading", { name: "כניסה לחשבון" })).toBeTruthy();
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
    await screen.findByRole("heading", { name: "כניסה לחשבון" });
    fillSignIn("someone@example.com", "wrong password here");
    expect((await screen.findByRole("alert")).textContent).toBe("כתובת האימייל או הסיסמה שגויות.");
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
    expect(await screen.findByText(/המשימות יופיעו כאן/)).toBeTruthy();
  });

  it("shows a useful error when account settings cannot be loaded", async () => {
    let attempts = 0;
    mockApi({
      "GET /api/v1/auth/session": { json: admin },
      "GET /api/v1/customers?page=1&pageSize=20": { json: emptyCustomers },
      "GET /api/v1/admin/settings": () => {
        attempts += 1;
        return attempts === 1
          ? { status: 503, json: { error: { code: "SERVICE_UNAVAILABLE", message: "Service unavailable." } } }
          : { json: { notificationEmail: "other@example.com" } };
      },
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "הגדרות חשבון" }));

    expect((await screen.findByRole("alert")).textContent).toContain("השירות אינו זמין");
    expect(screen.queryByText("טוענים…")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "ניסיון חוזר" }));
    expect(await screen.findByText("other@example.com")).toBeTruthy();
  });

  it("requests a password reset without revealing whether the account exists", async () => {
    const server = mockApi({
      "GET /api/v1/auth/session": { json: signedOut },
      "POST /api/v1/auth/password-resets": { json: { message: "queued" } },
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "שכחת סיסמה?" }));
    fireEvent.change(screen.getByLabelText("כתובת אימייל"), { target: { value: "nobody@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "שליחת קישור לאיפוס" }));
    expect((await screen.findByRole("status")).textContent).toContain("אם קיים חשבון");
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

    fireEvent.change(await screen.findByLabelText("סיסמה חדשה"), {
      target: { value: "a long enough password" },
    });
    fireEvent.change(screen.getByLabelText("אימות סיסמה"), {
      target: { value: "a long enough password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "הפעלת החשבון" }));

    expect(await screen.findByText("הסיסמה נשמרה. אפשר להיכנס לחשבון.")).toBeTruthy();
    expect(server.find("POST /api/v1/auth/invitations/accept")[0].request.body).toEqual({
      token: "one-time-token",
      password: "a long enough password",
    });
    expect(window.location.hash).toBe("");
  });

  it("picks up a link opened while the portal is already showing", async () => {
    mockApi({ "GET /api/v1/auth/session": { json: signedOut } });
    render(<App />);
    await screen.findByRole("heading", { name: "כניסה לחשבון" });
    window.location.hash = "#invite=later-token";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(await screen.findByLabelText("סיסמה חדשה")).toBeTruthy();
    expect(window.location.hash).toBe("");
  });

  it("does not submit mismatched passwords", async () => {
    window.history.replaceState(null, "", "/#reset=abc");
    const server = mockApi({ "GET /api/v1/auth/session": { json: signedOut } });
    render(<App />);
    fireEvent.change(await screen.findByLabelText("סיסמה חדשה"), {
      target: { value: "a long enough password" },
    });
    fireEvent.change(screen.getByLabelText("אימות סיסמה"), {
      target: { value: "a different long password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "עדכון הסיסמה" }));
    expect((await screen.findByRole("alert")).textContent).toBe("הסיסמאות אינן תואמות.");
    expect(server.calls.filter((call) => call.key.startsWith("POST"))).toHaveLength(0);
  });

  it("asks an admin to confirm a new email address", async () => {
    window.history.replaceState(null, "", "/#verifyEmail=verify-token");
    const server = mockApi({
      "GET /api/v1/auth/session": { json: admin },
      "POST /api/v1/admin/email-changes/confirm": { json: { message: "ok" } },
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "אישור הכתובת החדשה" }));
    expect(await screen.findByText(/כתובת האימייל עודכנה/)).toBeTruthy();
    expect(server.find("POST /api/v1/admin/email-changes/confirm")[0].request.body).toEqual({
      token: "verify-token",
    });
  });
});
