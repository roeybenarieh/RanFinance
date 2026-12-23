import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import AdminDashboard from "./AdminDashboard";
import AdminDocuments from "./AdminDocuments";
import AdminTasks from "./AdminTasks";
import CustomerDocuments from "./CustomerDocuments";
import CustomerTasks from "./CustomerTasks";
import { mockApi } from "./test-utils";
import type { Task } from "./types";

const noPages = { pagination: { page: 1, pageSize: 100, totalItems: 0 } };
const task: Task = {
  id: "t1",
  name: "Call the bank",
  schedule: "Monthly",
  status: "NOT_STARTED",
  actionsTaken: "Earlier note",
  updatedAt: "2026-12-19T10:00:00Z",
};
const missingTable = {
  status: 404,
  json: { error: { code: "NOT_FOUND", message: "Task table not found." } },
};

describe("admin customers", () => {
  it("presents the customer directory and invitation form in Hebrew", async () => {
    mockApi({
      "GET /api/v1/customers?page=1&pageSize=20": { json: { data: [], ...noPages } },
    });
    render(<AdminDashboard />);

    expect(await screen.findByRole("heading", { name: "הלקוחות שלך" })).toBeTruthy();
    expect(screen.getByLabelText("שם הלקוח או הלקוחה")).toBeTruthy();
    expect(screen.getByRole("button", { name: "הוספת לקוח" })).toBeTruthy();
  });

  it("creates a customer and shows that an invitation was queued", async () => {
    const server = mockApi({
      "GET /api/v1/customers?page=1&pageSize=20": { json: { data: [], ...noPages } },
      "POST /api/v1/customers": { status: 201, json: {} },
    });
    render(<AdminDashboard />);
    fireEvent.change(await screen.findByLabelText("שם הלקוח או הלקוחה"), { target: { value: "Jane Smith" } });
    fireEvent.change(screen.getByLabelText("כתובת אימייל"), { target: { value: "jane@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "הוספת לקוח" }));
    expect((await screen.findByRole("status")).textContent).toContain("jane@example.com");
    expect(screen.getByRole("status").textContent).toContain("תור השליחה");
    expect(server.find("POST /api/v1/customers")[0].request.body).toEqual({
      name: "Jane Smith",
      email: "jane@example.com",
    });
  });

  it("resends a pending invitation and confirms it was queued", async () => {
    const server = mockApi({
      "GET /api/v1/customers?page=1&pageSize=20": {
        json: {
          data: [{ id: "c1", name: "Jane Smith", email: "jane@example.com", accountStatus: "INVITED" }],
          ...noPages,
        },
      },
      "POST /api/v1/customers/c1/invitations": { json: {} },
    });
    render(<AdminDashboard />);
    fireEvent.click(await screen.findByRole("button", { name: "שליחת הזמנה נוספת אל Jane Smith" }));

    expect((await screen.findByRole("status")).textContent).toContain("הזמנה חדשה נוספה לתור השליחה");
    expect(screen.getByRole("status").textContent).toContain("jane@example.com");
    expect(server.find("POST /api/v1/customers/c1/invitations")).toHaveLength(1);
  });
});

describe("admin document requests", () => {
  function setup(extra: Record<string, never> = {}) {
    return mockApi({
      "GET /api/v1/customers/c1/document-requests?page=1&pageSize=100": {
        json: { data: [], ...noPages },
      },
      "POST /api/v1/customers/c1/document-requests": { status: 201, json: {} },
      "POST /api/v1/customers/c1/document-requests/notifications": { json: { message: "ok" } },
      ...extra,
    });
  }

  async function addRequest() {
    fireEvent.change(await screen.findByLabelText("שם המסמך"), {
      target: { value: "Bank statement" },
    });
    fireEvent.click(screen.getByRole("button", { name: "הוספת בקשה" }));
  }

  it("emails the customer only when the admin agrees", async () => {
    const server = setup();
    render(<AdminDocuments customerId="c1" customerName="Jane" />);
    await addRequest();
    const dialog = await screen.findByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "שליחת אימייל" }));
    expect(await screen.findByText("ההודעה נוספה לתור השליחה.")).toBeTruthy();
    const sent = server.find("POST /api/v1/customers/c1/document-requests/notifications");
    expect(sent).toHaveLength(1);
    expect(sent[0].request.headers["Idempotency-Key"]).toBeTruthy();
  });

  it("does not email the customer when the admin declines", async () => {
    const server = setup();
    render(<AdminDocuments customerId="c1" customerName="Jane" />);
    await addRequest();
    const dialog = await screen.findByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "לא לשלוח" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(
      server.find("POST /api/v1/customers/c1/document-requests/notifications"),
    ).toHaveLength(0);
  });

  it("returns focus to the request action after closing the notification dialog", async () => {
    setup();
    render(<AdminDocuments customerId="c1" customerName="Jane" />);
    await addRequest();
    const dialog = await screen.findByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "לא לשלוח" }));

    expect(document.activeElement).toBe(screen.getByRole("button", { name: "הוספת בקשה" }));
  });

  it("keeps the saved request and retries with the same key when the email fails", async () => {
    let attempts = 0;
    const server = setup({
      "POST /api/v1/customers/c1/document-requests/notifications": (() => {
        attempts += 1;
        return attempts === 1
          ? { status: 503, json: { error: { code: "X", message: "Mail is down." } } }
          : { json: { message: "ok" } };
      }) as never,
    });
    render(<AdminDocuments customerId="c1" customerName="Jane" />);
    await addRequest();
    fireEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "שליחת אימייל" }));
    expect((await screen.findByText(/השינוי נשמר/)).textContent).toContain("משהו השתבש");
    fireEvent.click(screen.getByRole("button", { name: "שליחת אימייל" }));
    expect(await screen.findByText("ההודעה נוספה לתור השליחה.")).toBeTruthy();
    const calls = server.find("POST /api/v1/customers/c1/document-requests/notifications");
    expect(calls[0].request.headers["Idempotency-Key"]).toBe(
      calls[1].request.headers["Idempotency-Key"],
    );
  });
});

describe("admin task table", () => {
  it("lets an admin create a table when none exists", async () => {
    const server = mockApi({
      "GET /api/v1/customers/c1/task-table": missingTable,
      "POST /api/v1/customers/c1/task-table": { status: 201, json: {} },
    });
    render(<AdminTasks customerId="c1" customerName="Jane" />);
    fireEvent.click(await screen.findByRole("button", { name: "יצירת טבלת משימות" }));
    await screen.findByRole("heading", { name: "טבלת משימות" });
    expect(server.find("POST /api/v1/customers/c1/task-table")).toHaveLength(1);
  });

  it("asks whether to notify after editing a published table", async () => {
    const server = mockApi({
      "GET /api/v1/customers/c1/task-table": {
        json: {
          id: "tt",
          customerId: "c1",
          status: "PUBLISHED",
          publishedAt: "2026-12-19T09:00:00Z",
          updatedAt: "2026-12-19T09:00:00Z",
          tasks: [task],
        },
      },
      "PATCH /api/v1/customers/c1/task-table/tasks/t1": { json: { ...task, name: "Call the bank today" } },
      "POST /api/v1/customers/c1/task-table/notifications": { json: { message: "ok" } },
    });
    render(<AdminTasks customerId="c1" customerName="Jane" />);
    fireEvent.change(await screen.findByLabelText("שם המשימה: Call the bank"), {
      target: { value: "Call the bank today" },
    });
    fireEvent.click(screen.getByRole("button", { name: "שמירה" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog.textContent).toContain("Jane");
    fireEvent.click(within(dialog).getByRole("button", { name: "לא לשלוח" }));
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "טבלת משימות" }));
    expect(server.find("PATCH /api/v1/customers/c1/task-table/tasks/t1")[0].request.body).toEqual({
      name: "Call the bank today",
    });
    expect(server.find("POST /api/v1/customers/c1/task-table/notifications")).toHaveLength(0);
  });

  it("does not offer to publish an empty draft", async () => {
    mockApi({
      "GET /api/v1/customers/c1/task-table": {
        json: {
          id: "tt",
          customerId: "c1",
          status: "DRAFT",
          publishedAt: null,
          updatedAt: "2026-12-19T09:00:00Z",
          tasks: [],
        },
      },
    });
    render(<AdminTasks customerId="c1" customerName="Jane" />);
    expect(await screen.findByText("טיוטה — לא גלויה ללקוח")).toBeTruthy();
    const publish = await screen.findByRole("button", { name: "פרסום ללקוח" });
    expect((publish as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("customer tasks", () => {
  const table = {
    id: "tt",
    customerId: "c1",
    status: "PUBLISHED",
    publishedAt: "2026-12-19T09:00:00Z",
    updatedAt: "2026-12-19T09:00:00Z",
    tasks: [task],
  };

  it("shows task status choices in Hebrew without changing their API values", async () => {
    mockApi({ "GET /api/v1/customers/c1/task-table": { json: table } });
    render(<CustomerTasks customerId="c1" />);

    await screen.findByText("Call the bank");
    expect((screen.getByRole("option", { name: "טרם התחילה" }) as HTMLOptionElement).value).toBe("NOT_STARTED");
    expect((screen.getByRole("option", { name: "בתהליך" }) as HTMLOptionElement).value).toBe("IN_PROGRESS");
    expect((screen.getByRole("option", { name: "הושלמה" }) as HTMLOptionElement).value).toBe("DONE");
  });

  it("shows only status and actions as editable, and hides actions unless done", async () => {
    mockApi({ "GET /api/v1/customers/c1/task-table": { json: table } });
    render(<CustomerTasks customerId="c1" />);
    await screen.findByText("Call the bank");
    expect(screen.queryByLabelText("שם המשימה: Call the bank")).toBeNull();
    expect(screen.queryByLabelText("תזמון המשימה: Call the bank")).toBeNull();
    expect(screen.queryByLabelText("פעולות שבוצעו במשימה: Call the bank")).toBeNull();

    fireEvent.change(screen.getByLabelText("סטטוס המשימה: Call the bank"), { target: { value: "DONE" } });
    const actions = screen.getByLabelText("פעולות שבוצעו במשימה: Call the bank") as HTMLTextAreaElement;
    expect(actions.value).toBe("Earlier note");
    fireEvent.change(screen.getByLabelText("סטטוס המשימה: Call the bank"), { target: { value: "IN_PROGRESS" } });
    expect(screen.queryByLabelText("פעולות שבוצעו במשימה: Call the bank")).toBeNull();
  });

  it("saves the status and the actions taken", async () => {
    const server = mockApi({
      "GET /api/v1/customers/c1/task-table": { json: table },
      "PATCH /api/v1/customers/c1/task-table/tasks/t1": {
        json: { ...task, status: "DONE", actionsTaken: "Called and booked" },
      },
    });
    render(<CustomerTasks customerId="c1" />);
    fireEvent.change(await screen.findByLabelText("סטטוס המשימה: Call the bank"), { target: { value: "DONE" } });
    fireEvent.change(screen.getByLabelText("פעולות שבוצעו במשימה: Call the bank"), {
      target: { value: "Called and booked" },
    });
    fireEvent.click(screen.getByRole("button", { name: "שמירה" }));
    expect((await screen.findByRole("status")).textContent).toContain("Call the bank");
    expect(screen.getByRole("status").textContent).toContain("נשמרה");
    expect(server.find("PATCH /api/v1/customers/c1/task-table/tasks/t1")[0].request.body).toEqual({
      status: "DONE",
      actionsTaken: "Called and booked",
    });
  });

  it("explains that tasks are not available before publication", async () => {
    mockApi({ "GET /api/v1/customers/c1/task-table": missingTable });
    render(<CustomerTasks customerId="c1" />);
    expect(await screen.findByText(/לאחר שיפורסמו עבורך/)).toBeTruthy();
  });
});

describe("customer documents", () => {
  const request = {
    id: "r1",
    customerId: "c1",
    name: "Bank statement",
    instructions: "Latest month",
    isRequired: true,
    createdAt: "2026-12-19T09:00:00Z",
    documents: [],
  };
  const listPath = "GET /api/v1/customers/c1/document-requests?page=1&pageSize=100";

  it("explains that uploaded documents must also be submitted", async () => {
    mockApi({ [listPath]: { json: { data: [request], ...noPages } } });
    render(<CustomerDocuments customerId="c1" />);

    expect(await screen.findByText(/העלאת קובץ אינה שולחת אותו/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "הגשת המסמכים" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("clears the submitted message when a replacement is chosen", async () => {
    const submitted = {
      id: "d1",
      fileName: "statement.pdf",
      sizeBytes: 2000,
      contentType: "application/pdf",
      uploadedAt: "2026-12-19T09:00:00Z",
      submissionState: "SUBMITTED",
      replacesDocumentId: null,
    };
    let phase: "pending" | "submitted" | "replacing" = "pending";
    const replacement = {
      ...submitted,
      id: "d2",
      fileName: "statement-v2.pdf",
      submissionState: "UNSUBMITTED",
      replacesDocumentId: "d1",
    };
    const documentsFor = () =>
      phase === "pending"
        ? [{ ...submitted, submissionState: "UNSUBMITTED" }]
        : phase === "submitted"
          ? [submitted]
          : [submitted, replacement];
    const server = mockApi({
      [listPath]: () => ({ json: { data: [{ ...request, documents: documentsFor() }], ...noPages } }),
      "POST /api/v1/customers/c1/document-submissions": () => {
        phase = "submitted";
        return { status: 201, json: { message: "ok" } };
      },
      "POST /api/v1/customers/c1/document-requests/r1/documents": () => {
        phase = "replacing";
        return { status: 201, json: replacement };
      },
    });
    render(<CustomerDocuments customerId="c1" />);
    await screen.findByText("statement.pdf");
    fireEvent.click(screen.getByRole("button", { name: "הגשת המסמכים" }));
    expect(await screen.findByText(/המסמכים הוגשו בהצלחה/)).toBeTruthy();

    fireEvent.change(await screen.findByLabelText("החלפת statement.pdf", { selector: "input" }), {
      target: { files: [new File(["%PDF-1.4"], "statement-v2.pdf", { type: "application/pdf" })] },
    });
    expect(await screen.findByText("ממתין להגשה")).toBeTruthy();
    expect(screen.queryByText(/המסמכים הוגשו בהצלחה/)).toBeNull();
    expect(
      server.find("POST /api/v1/customers/c1/document-requests/r1/documents")[0].request.form?.get(
        "replacesDocumentId",
      ),
    ).toBe("d1");
  });

  it("rejects unsupported file types before uploading", async () => {
    const server = mockApi({ [listPath]: { json: { data: [request], ...noPages } } });
    render(<CustomerDocuments customerId="c1" />);
    await screen.findByText("Bank statement");
    const input = screen.getByLabelText("העלאת קובץ עבור Bank statement", { selector: "input" }) as HTMLInputElement;
    fireEvent.change(input, { target: { files: [new File(["x"], "virus.exe")] } });
    expect((await screen.findByRole("alert")).textContent).toBe(
      "יש לבחור קובץ מסוג PDF, XLSX, CSV או DOCX.",
    );
    expect(server.calls.filter((call) => call.key.startsWith("POST"))).toHaveLength(0);
  });

  it("uploads an allowed file and submits it once", async () => {
    let uploaded = false;
    const pending = {
      id: "d1",
      fileName: "statement.pdf",
      sizeBytes: 2000,
      contentType: "application/pdf",
      uploadedAt: "2026-12-19T09:00:00Z",
      submissionState: "UNSUBMITTED",
      replacesDocumentId: null,
    };
    const server = mockApi({
      [listPath]: () => ({
        json: { data: [{ ...request, documents: uploaded ? [pending] : [] }], ...noPages },
      }),
      "POST /api/v1/customers/c1/document-requests/r1/documents": () => {
        uploaded = true;
        return { status: 201, json: pending };
      },
      "POST /api/v1/customers/c1/document-submissions": { status: 201, json: { message: "ok" } },
    });
    render(<CustomerDocuments customerId="c1" />);
    await screen.findByText("Bank statement");
    expect(
      (screen.getByRole("button", { name: "הגשת המסמכים" }) as HTMLButtonElement).disabled,
    ).toBe(true);
    fireEvent.change(screen.getByLabelText("העלאת קובץ עבור Bank statement", { selector: "input" }), {
      target: { files: [new File(["%PDF-1.4"], "statement.pdf", { type: "application/pdf" })] },
    });
    expect(await screen.findByText("ממתין להגשה")).toBeTruthy();
    expect(server.find("POST /api/v1/customers/c1/document-requests/r1/documents")[0].request.form?.get("file")).toBeInstanceOf(File);
    fireEvent.click(screen.getByRole("button", { name: "הגשת המסמכים" }));
    expect(await screen.findByText(/המסמכים הוגשו בהצלחה/)).toBeTruthy();
    const submit = server.find("POST /api/v1/customers/c1/document-submissions");
    expect(submit).toHaveLength(1);
    expect(submit[0].request.headers["Idempotency-Key"]).toBeTruthy();
  });
});
