import type { User } from "./types";

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

interface RequestOptions {
  method?: string;
  json?: unknown;
  form?: FormData;
  idempotencyKey?: string;
}

export async function api<T = unknown>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  let body: BodyInit | undefined;
  if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.json);
  }
  if (options.form) body = options.form;
  if (options.idempotencyKey) headers["Idempotency-Key"] = options.idempotencyKey;

  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method: options.method ?? "GET",
      credentials: "same-origin",
      headers,
      body,
    });
  } catch {
    throw new ApiError(0, "NETWORK", "The server could not be reached.");
  }

  if (!response.ok) {
    let code = "ERROR";
    let message = "Something went wrong. Please try again.";
    try {
      const data: unknown = await response.json();
      if (
        typeof data === "object" &&
        data !== null &&
        "error" in data &&
        typeof data.error === "object" &&
        data.error !== null
      ) {
        if ("code" in data.error && typeof data.error.code === "string") {
          code = data.error.code;
        }
        if ("message" in data.error && typeof data.error.message === "string") {
          message = data.error.message;
        }
      }
    } catch {
      // Keep the generic message when the error body is not JSON.
    }
    throw new ApiError(response.status, code, message);
  }
  return (await response.json()) as T;
}

export function readUser(data: unknown): User {
  if (
    typeof data === "object" &&
    data !== null &&
    "user" in data &&
    typeof data.user === "object" &&
    data.user !== null &&
    "id" in data.user &&
    typeof data.user.id === "string" &&
    "email" in data.user &&
    typeof data.user.email === "string" &&
    "role" in data.user &&
    (data.user.role === "ADMIN" || data.user.role === "CUSTOMER")
  ) {
    return { id: data.user.id, email: data.user.email, role: data.user.role };
  }
  throw new Error("Unexpected account response");
}

const DEFAULT_ERROR = "משהו השתבש. כדאי לנסות שוב בעוד כמה דקות.";

const ERROR_MESSAGES = new Map<string, string>([
  ["NETWORK", "לא ניתן להתחבר לשרת. כדאי לבדוק את החיבור ולנסות שוב."],
  ["INVALID_CREDENTIALS", "כתובת האימייל או הסיסמה שגויות."],
  ["NOT_AUTHENTICATED", "יש להיכנס לחשבון כדי להמשיך."],
  ["FORBIDDEN", "אין הרשאה לבצע את הפעולה הזו."],
  ["NOT_FOUND", "הפריט המבוקש לא נמצא. כדאי לרענן את העמוד ולנסות שוב."],
  ["INVALID_TOKEN", "הקישור אינו תקף או שפג תוקפו."],
  ["INVALID_INVITATION", "ההזמנה אינה תקפה או שפג תוקפה."],
  ["EMAIL_IN_USE", "כתובת האימייל הזו כבר נמצאת בשימוש."],
  ["RATE_LIMITED", "בוצעו יותר מדי ניסיונות. כדאי לנסות שוב מאוחר יותר."],
  ["VALIDATION_ERROR", "חלק מהפרטים אינם תקינים. יש לבדוק אותם ולנסות שוב."],
  ["SCANNER_UNAVAILABLE", "בדיקת הקבצים אינה זמינה כרגע. כדאי לנסות שוב מאוחר יותר."],
  ["UNSAFE_FILE", "לא ניתן לקבל את הקובץ הזה. יש לבחור קובץ אחר."],
  ["FILE_TOO_LARGE", "גודל הקובץ לא יכול לעלות על 20 מגה־בייט."],
  ["INVALID_FILE", "לא ניתן לקבל את הקובץ. יש לבדוק את הקובץ ולנסות שוב."],
  ["REPLACEMENT_PENDING", "כבר קיים קובץ חלופי שממתין להגשה."],
  ["NO_CHANGES", "אין קבצים חדשים להגשה."],
  ["DOCUMENTS_MISSING", "יש להעלות את כל מסמכי החובה לפני ההגשה."],
  ["INVALID_REPLACEMENT", "הקובץ המקורי אינו עדכני. כדאי לרענן את העמוד ולנסות שוב."],
  ["REQUEST_IN_PROGRESS", "הבקשה הקודמת עדיין בטיפול. כדאי לנסות שוב בעוד כמה רגעים."],
  ["TABLE_EXISTS", "כבר קיימת טבלת משימות ללקוח הזה."],
  ["EMPTY_TABLE", "יש להוסיף משימה לפני פרסום הטבלה."],
  ["INVALID_TASK", "אפשר לערוך את הפעולות שבוצעו רק לאחר שהמשימה הושלמה."],
  ["INVALID_STATE", "לא ניתן לבצע את הפעולה במצב הנוכחי. כדאי לרענן ולנסות שוב."],
  ["SERVICE_UNAVAILABLE", "השירות אינו זמין כרגע. כדאי לנסות שוב מאוחר יותר."],
]);

const FILE_ERROR_MESSAGES = new Map<string, string>([
  ["Invalid filename.", "שם הקובץ אינו תקין. יש לבחור קובץ אחר."],
  ["Only PDF, XLSX, CSV, and DOCX files are allowed.", "יש לבחור קובץ מסוג PDF, XLSX, CSV או DOCX."],
  ["The file is empty.", "הקובץ ריק. יש לבחור קובץ אחר."],
  ["The file does not match its format.", "תוכן הקובץ אינו תואם לסוג שלו. יש לבחור קובץ אחר."],
]);

const STATE_ERROR_MESSAGES = new Map<string, string>([
  ["This account is already active.", "החשבון כבר פעיל."],
  ["The table is already published.", "טבלת המשימות כבר פורסמה."],
  ["The table is not published.", "טבלת המשימות עדיין לא פורסמה."],
  ["No document requests exist.", "עדיין אין בקשות למסמכים."],
]);

export function messageFor(error: unknown): string {
  if (!(error instanceof ApiError)) return DEFAULT_ERROR;
  if (error.code === "INVALID_FILE") {
    return FILE_ERROR_MESSAGES.get(error.message) ?? ERROR_MESSAGES.get(error.code) ?? DEFAULT_ERROR;
  }
  if (error.code === "INVALID_STATE") {
    return STATE_ERROR_MESSAGES.get(error.message) ?? ERROR_MESSAGES.get(error.code) ?? DEFAULT_ERROR;
  }
  return ERROR_MESSAGES.get(error.code) ?? DEFAULT_ERROR;
}
