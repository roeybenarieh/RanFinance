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

export function messageFor(error: unknown): string {
  return error instanceof ApiError
    ? error.message
    : "Something went wrong. Please try again.";
}
