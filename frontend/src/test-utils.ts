import { vi } from "vitest";

export interface MockRequest {
  body: unknown;
  headers: Record<string, string>;
  form?: FormData;
}
type Reply = { status?: number; json?: unknown } | undefined;
type Handler = Reply | ((request: MockRequest) => Reply);

/** Routes are keyed as "METHOD /api/v1/path"; unknown requests fail the test. */
export function mockApi(routes: Record<string, Handler>) {
  const calls: { key: string; request: MockRequest }[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${url}`;
    const handler = routes[key];
    if (handler === undefined && !(key in routes)) throw new Error(`Unexpected request: ${key}`);
    const request: MockRequest = {
      body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined,
      headers: (init?.headers ?? {}) as Record<string, string>,
      form: init?.body instanceof FormData ? init.body : undefined,
    };
    calls.push({ key, request });
    const reply = typeof handler === "function" ? handler(request) : handler;
    return new Response(JSON.stringify(reply?.json ?? {}), { status: reply?.status ?? 200 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, find: (key: string) => calls.filter((call) => call.key === key) };
}

export const admin = { user: { id: "1", role: "ADMIN", email: "admin@example.com" } };
export const customerSession = {
  user: { id: "c1", role: "CUSTOMER", email: "jane@example.com" },
};
export const signedOut = { user: null };
