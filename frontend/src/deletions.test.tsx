import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import AdminDashboard from "./AdminDashboard";
import AdminDocuments from "./AdminDocuments";
import AdminTasks from "./AdminTasks";
import CustomerDocuments from "./CustomerDocuments";
import CustomerTasks from "./CustomerTasks";
import { mockApi } from "./test-utils";

const customer = {
  id: "c1",
  name: "Jane Smith",
  email: "jane@example.com",
  accountStatus: "ACTIVE",
};

function customerPage(data: unknown[], page = 1, totalItems = data.length) {
  return { data, pagination: { page, pageSize: 20, totalItems } };
}

describe("admin customer deletion", () => {
  it("asks for confirmation, permits cancellation, and refreshes after deletion", async () => {
    let deleted = false;
    const server = mockApi({
      "GET /api/v1/customers?page=1&pageSize=20": () => ({
        json: customerPage(deleted ? [] : [customer]),
      }),
      "DELETE /api/v1/customers/c1": () => {
        deleted = true;
        return { json: { message: "Customer deleted." } };
      },
    });
    render(<AdminDashboard />);

    const remove = await screen.findByRole("button", { name: "מחיקת Jane Smith, jane@example.com" });
    remove.focus();
    fireEvent.click(remove);
    let dialog = screen.getByRole("alertdialog");
    expect(dialog.textContent).toContain("Jane Smith");
    expect(dialog.textContent).toContain("jane@example.com");
    expect(dialog.textContent).toContain("לצמיתות");
    expect(document.activeElement).toBe(within(dialog).getByRole("button", { name: "ביטול" }));
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(document.activeElement).toBe(remove);
    expect(server.find("DELETE /api/v1/customers/c1")).toHaveLength(0);

    fireEvent.click(remove);
    dialog = screen.getByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "מחיקת לקוח" }));
    expect(await screen.findByText(/עדיין אין לקוחות/)).toBeTruthy();
    expect(server.find("DELETE /api/v1/customers/c1")).toHaveLength(1);
    expect(screen.getByRole("status").textContent).toContain("נמחק");
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "רשימת לקוחות" }));
  });

  it("keeps the customer and displays an error when deletion fails", async () => {
    const server = mockApi({
      "GET /api/v1/customers?page=1&pageSize=20": { json: customerPage([customer]) },
      "DELETE /api/v1/customers/c1": {
        status: 503,
        json: { error: { code: "SERVICE_UNAVAILABLE", message: "Unavailable" } },
      },
    });
    render(<AdminDashboard />);
    fireEvent.click(await screen.findByRole("button", { name: "מחיקת Jane Smith, jane@example.com" }));
    const dialog = screen.getByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "מחיקת לקוח" }));

    expect((await within(dialog).findByRole("alert")).textContent).toContain("השירות אינו זמין");
    expect(screen.getByText("jane@example.com")).toBeTruthy();
    expect(server.find("DELETE /api/v1/customers/c1")).toHaveLength(1);
    expect((within(dialog).getByRole("button", { name: "מחיקת לקוח" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("identifies customers with the same name by email before deleting", async () => {
    const other = { ...customer, id: "c2", email: "other@example.com" };
    const server = mockApi({
      "GET /api/v1/customers?page=1&pageSize=20": { json: customerPage([customer, other]) },
      "DELETE /api/v1/customers/c2": { json: {} },
    });
    render(<AdminDashboard />);
    fireEvent.click(await screen.findByRole("button", { name: "מחיקת Jane Smith, other@example.com" }));
    const dialog = screen.getByRole("alertdialog");
    expect(dialog.textContent).toContain("other@example.com");
    fireEvent.click(within(dialog).getByRole("button", { name: "מחיקת לקוח" }));
    expect(await screen.findByRole("status")).toBeTruthy();
    expect(server.find("DELETE /api/v1/customers/c2")).toHaveLength(1);
    expect(server.find("DELETE /api/v1/customers/c1")).toHaveLength(0);
  });

  it("returns to an existing page after deleting the last customer on the last page", async () => {
    let deleted = false;
    mockApi({
      "GET /api/v1/customers?page=1&pageSize=20": () => ({
        json: customerPage([{ ...customer, id: "c0", name: "First customer" }], 1, deleted ? 20 : 21),
      }),
      "GET /api/v1/customers?page=2&pageSize=20": () => ({
        json: customerPage(deleted ? [] : [customer], 2, deleted ? 20 : 21),
      }),
      "DELETE /api/v1/customers/c1": () => {
        deleted = true;
        return { json: {} };
      },
    });
    render(<AdminDashboard />);
    fireEvent.click(await screen.findByRole("button", { name: "הבא" }));
    fireEvent.click(await screen.findByRole("button", { name: "מחיקת Jane Smith, jane@example.com" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "מחיקת לקוח" }));

    expect(await screen.findByText("First customer")).toBeTruthy();
    expect(screen.queryByText("Jane Smith")).toBeNull();
  });
});

describe("destructive confirmation", () => {
  it("keeps focus in the dialog and prevents repeated or cancelled requests while deleting", async () => {
    let complete!: (response: Response) => void;
    const pending = new Promise<Response>((resolve) => { complete = resolve; });
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === "DELETE") return pending;
      return new Response(JSON.stringify(customerPage([customer])), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<AdminDashboard />);
    fireEvent.click(await screen.findByRole("button", { name: "מחיקת Jane Smith, jane@example.com" }));
    const dialog = screen.getByRole("alertdialog");
    const confirm = within(dialog).getByRole("button", { name: "מחיקת לקוח" });
    const cancel = within(dialog).getByRole("button", { name: "ביטול" });
    expect(document.activeElement).toBe(cancel);
    fireEvent.keyDown(dialog, { key: "Tab" });
    expect(document.activeElement).toBe(confirm);
    fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(cancel);

    fireEvent.click(confirm);
    fireEvent.click(confirm);
    expect((cancel as HTMLButtonElement).disabled).toBe(true);
    expect(document.activeElement).toBe(dialog);
    fireEvent.keyDown(dialog, { key: "Escape" });
    fireEvent.keyDown(dialog, { key: "Tab" });
    expect(document.activeElement).toBe(dialog);
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "DELETE")).toHaveLength(1);

    complete(new Response(JSON.stringify({ message: "Customer deleted." }), { status: 200 }));
    expect(await screen.findByRole("status")).toBeTruthy();
  });
});

const submittedFile = {
  id: "d1",
  fileName: "statement.pdf",
  sizeBytes: 2000,
  contentType: "application/pdf",
  uploadedAt: "2026-12-19T09:00:00Z",
  submissionState: "SUBMITTED",
  replacesDocumentId: null,
};
const pendingFile = {
  ...submittedFile,
  id: "d2",
  fileName: "replacement.pdf",
  submissionState: "UNSUBMITTED",
  replacesDocumentId: "d1",
};
const documentRequest = {
  id: "r1",
  customerId: "c1",
  name: "Bank statement",
  instructions: null,
  isRequired: true,
  createdAt: "2026-12-19T09:00:00Z",
};
const documentsPath = "GET /api/v1/customers/c1/document-requests?page=1&pageSize=100";

describe("admin submitted document deletion", () => {
  it("confirms removal of a submitted file and refreshes its request", async () => {
    let deleted = false;
    const server = mockApi({
      [documentsPath]: () => ({
        json: { data: [{ ...documentRequest, documents: deleted ? [] : [submittedFile] }] },
      }),
      "DELETE /api/v1/customers/c1/documents/d1": () => {
        deleted = true;
        return { json: { message: "Document removed." } };
      },
    });
    render(<AdminDocuments customerId="c1" customerName="Jane" />);
    const remove = await screen.findByRole("button", { name: "מחיקת statement.pdf" });
    remove.focus();
    fireEvent.click(remove);
    let dialog = screen.getByRole("alertdialog");
    expect(dialog.textContent).toContain("statement.pdf");
    expect(dialog.textContent).toContain("חלופי");
    fireEvent.click(within(dialog).getByRole("button", { name: "ביטול" }));
    expect(document.activeElement).toBe(remove);
    expect(server.find("DELETE /api/v1/customers/c1/documents/d1")).toHaveLength(0);

    fireEvent.click(remove);
    dialog = screen.getByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "מחיקת קובץ" }));
    expect(await screen.findByText("עדיין לא הוגשו קבצים.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Bank statement" })).toBeTruthy();
    expect(server.find("DELETE /api/v1/customers/c1/documents/d1")).toHaveLength(1);
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "מסמכים שהתבקשו" }));
  });

  it("keeps the submitted file and shows an error when the server rejects deletion", async () => {
    mockApi({
      [documentsPath]: { json: { data: [{ ...documentRequest, documents: [submittedFile] }] } },
      "DELETE /api/v1/customers/c1/documents/d1": {
        status: 404,
        json: { error: { code: "NOT_FOUND", message: "Document not found." } },
      },
    });
    render(<AdminDocuments customerId="c1" customerName="Jane" />);
    fireEvent.click(await screen.findByRole("button", { name: "מחיקת statement.pdf" }));
    const dialog = screen.getByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "מחיקת קובץ" }));
    expect((await within(dialog).findByRole("alert")).textContent).toContain("לא נמצא");
    expect(screen.getByText("statement.pdf")).toBeTruthy();
  });

  it("does not offer an admin action for a pending file", async () => {
    mockApi({
      [documentsPath]: { json: { data: [{ ...documentRequest, documents: [pendingFile] }] } },
    });
    render(<AdminDocuments customerId="c1" customerName="Jane" />);
    await screen.findByText("replacement.pdf");
    expect(screen.queryByRole("button", { name: "מחיקת replacement.pdf" })).toBeNull();
  });
});

describe("customer pending document deletion", () => {
  it("still removes a pending upload without allowing removal of submitted files", async () => {
    let removed = false;
    const server = mockApi({
      [documentsPath]: () => ({
        json: {
          data: [{
            ...documentRequest,
            documents: removed ? [submittedFile] : [submittedFile, pendingFile],
          }],
        },
      }),
      "DELETE /api/v1/customers/c1/documents/d2": () => {
        removed = true;
        return { json: { message: "Pending document removed." } };
      },
    });
    render(<CustomerDocuments customerId="c1" />);
    fireEvent.click(await screen.findByRole("button", { name: "הסרת replacement.pdf" }));
    expect(await screen.findByRole("button", { name: "החלפת statement.pdf" })).toBeTruthy();
    expect(screen.queryByText("replacement.pdf")).toBeNull();
    expect(screen.queryByRole("button", { name: "הסרת statement.pdf" })).toBeNull();
    expect(server.find("DELETE /api/v1/customers/c1/documents/d2")).toHaveLength(1);
  });
});

const task = {
  id: "t1",
  name: "Call the bank",
  schedule: "Monthly",
  status: "NOT_STARTED",
  actionsTaken: null,
  updatedAt: "2026-12-19T10:00:00Z",
};

function taskTable(status: "DRAFT" | "PUBLISHED", tasks: unknown[]) {
  return {
    id: "tt",
    customerId: "c1",
    status,
    publishedAt: status === "PUBLISHED" ? "2026-12-19T09:00:00Z" : null,
    updatedAt: "2026-12-19T09:00:00Z",
    tasks,
  };
}

describe("admin task deletion", () => {
  it("confirms deletion of a draft task and does not prompt for notification", async () => {
    let deleted = false;
    const server = mockApi({
      "GET /api/v1/customers/c1/task-table": () => ({
        json: taskTable("DRAFT", deleted ? [] : [task]),
      }),
      "DELETE /api/v1/customers/c1/task-table/tasks/t1": () => {
        deleted = true;
        return { json: {} };
      },
    });
    render(<AdminTasks customerId="c1" customerName="Jane" />);
    const remove = await screen.findByRole("button", { name: "הסרת Call the bank" });
    remove.focus();
    fireEvent.click(remove);
    let dialog = screen.getByRole("alertdialog");
    expect(dialog.textContent).toContain("Call the bank");
    fireEvent.click(within(dialog).getByRole("button", { name: "ביטול" }));
    expect(document.activeElement).toBe(remove);
    expect(server.find("DELETE /api/v1/customers/c1/task-table/tasks/t1")).toHaveLength(0);

    fireEvent.click(remove);
    dialog = screen.getByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "מחיקת משימה" }));
    expect(await screen.findByText("אפשר להוסיף את המשימה הראשונה באמצעות הטופס.")).toBeTruthy();
    expect(server.find("DELETE /api/v1/customers/c1/task-table/tasks/t1")).toHaveLength(1);
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "טבלת משימות" }));
  });

  it("offers notification after deleting from a published table", async () => {
    let deleted = false;
    const server = mockApi({
      "GET /api/v1/customers/c1/task-table": () => ({
        json: taskTable("PUBLISHED", deleted ? [] : [task]),
      }),
      "DELETE /api/v1/customers/c1/task-table/tasks/t1": () => {
        deleted = true;
        return { json: {} };
      },
      "POST /api/v1/customers/c1/task-table/notifications": { json: {} },
    });
    render(<AdminTasks customerId="c1" customerName="Jane" />);
    fireEvent.click(await screen.findByRole("button", { name: "הסרת Call the bank" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "מחיקת משימה" }));
    const notify = await screen.findByRole("alertdialog", { name: "לשלוח עדכון באימייל?" });
    expect(document.activeElement).toBe(within(notify).getByRole("button", { name: "שליחת אימייל" }));
    fireEvent.click(within(notify).getByRole("button", { name: "לא לשלוח" }));
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "טבלת משימות" }));
    expect(server.find("DELETE /api/v1/customers/c1/task-table/tasks/t1")).toHaveLength(1);
    expect(server.find("POST /api/v1/customers/c1/task-table/notifications")).toHaveLength(0);
  });

  it("sends a notification when requested after deleting a published task", async () => {
    let deleted = false;
    const server = mockApi({
      "GET /api/v1/customers/c1/task-table": () => ({
        json: taskTable("PUBLISHED", deleted ? [] : [task]),
      }),
      "DELETE /api/v1/customers/c1/task-table/tasks/t1": () => {
        deleted = true;
        return { json: {} };
      },
      "POST /api/v1/customers/c1/task-table/notifications": { json: {} },
    });
    render(<AdminTasks customerId="c1" customerName="Jane" />);
    fireEvent.click(await screen.findByRole("button", { name: "הסרת Call the bank" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "מחיקת משימה" }));
    const notify = await screen.findByRole("alertdialog", { name: "לשלוח עדכון באימייל?" });
    fireEvent.click(within(notify).getByRole("button", { name: "שליחת אימייל" }));

    expect(await screen.findByText("ההודעה נוספה לתור השליחה.")).toBeTruthy();
    const sent = server.find("POST /api/v1/customers/c1/task-table/notifications");
    expect(sent).toHaveLength(1);
    expect(sent[0].request.headers["Idempotency-Key"]).toBeTruthy();
  });

  it("keeps the task and permits retry when deletion fails", async () => {
    mockApi({
      "GET /api/v1/customers/c1/task-table": { json: taskTable("DRAFT", [task]) },
      "DELETE /api/v1/customers/c1/task-table/tasks/t1": {
        status: 403,
        json: { error: { code: "FORBIDDEN", message: "Forbidden" } },
      },
    });
    render(<AdminTasks customerId="c1" customerName="Jane" />);
    fireEvent.click(await screen.findByRole("button", { name: "הסרת Call the bank" }));
    const dialog = screen.getByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "מחיקת משימה" }));
    expect((await within(dialog).findByRole("alert")).textContent).toContain("אין הרשאה");
    expect(screen.getByLabelText("שם המשימה: Call the bank")).toBeTruthy();
    expect((within(dialog).getByRole("button", { name: "מחיקת משימה" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("does not offer task deletion to a customer", async () => {
    mockApi({ "GET /api/v1/customers/c1/task-table": { json: taskTable("PUBLISHED", [task]) } });
    render(<CustomerTasks customerId="c1" />);
    await screen.findByText("Call the bank");
    expect(screen.queryByRole("button", { name: "הסרת Call the bank" })).toBeNull();
  });
});
