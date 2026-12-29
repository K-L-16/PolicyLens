export type Thread = { id: string; title: string };
export type Message = { role: "user" | "assistant"; content: string };
export type Policy = {
  description?: string | null;
  id: number;
  name: string;
  insurer: string;
  category: string;
};

type Tokens = { access_token: string; refresh_token: string };
let session: Tokens | null = null;
let refreshing: Promise<void> | null = null;
export function clearSession() {
  session = null;
  window.dispatchEvent(new Event("signed-out"));
}
export async function signIn(
  username: string,
  password: string,
  email?: string,
) {
  if (email)
    await request("/auth/register", "POST", { username, password, email });
  session = await (
    await request("/auth/login", "POST", { username, password })
  ).json();
}
async function renew(old: Tokens) {
  const response = await request("/auth/refresh", "POST", {
    refresh_token: old.refresh_token,
  });
  const next = await response.json();
  if (session === old) session = next;
}
export async function request(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
  retry = true,
): Promise<Response> {
  const old = session;
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (body instanceof FormData) delete headers["Content-Type"];
  if (old) headers.Authorization = "Bearer " + old.access_token;
  const response = await fetch("/api/v1" + path, {
    method,
    signal,
    headers,
    body: body instanceof FormData ? body : JSON.stringify(body),
  });
  if (response.ok) return response;
  if (
    response.status === 401 &&
    old &&
    retry &&
    !["/auth/login", "/auth/register", "/auth/refresh"].includes(path)
  ) {
    if (session === old) {
      refreshing ??= renew(old).finally(() => {
        refreshing = null;
      });
      try {
        await refreshing;
      } catch (e) {
        if (session === old) clearSession();
        throw e;
      }
    }
    if (session && session !== old)
      return request(path, method, body, signal, false);
  }
  if (response.status === 429)
    throw Error(
      "Request limit reached. Try again in " +
        response.headers.get("Retry-After") +
        " seconds.",
    );
  const error = await response.json().catch(() => null);
  throw Error(
    error?.message ||
      (typeof error?.detail === "string"
        ? error.detail
        : error?.detail?.[0]?.msg) ||
      "Check the local PolicyLens API.",
  );
}
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const response = await request(path, method, body);
  return response.status === 204 ? undefined : response.json();
}
export type Approval = { action_id: string; body: string };
export async function chat(
  thread_id: string,
  message: string,
  signal: AbortSignal,
  append: (s: string) => void,
  document_ids: string[],
  draft_requested: boolean,
  review: (a: Approval) => void,
) {
  const response = await request(
    "/chat",
    "POST",
    { thread_id, message, document_ids, draft_requested },
    signal,
  );
  if (
    !response.body ||
    !response.headers.get("content-type")?.includes("text/event-stream")
  )
    throw Error("Expected a streaming response.");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "",
    received = false;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop()!;
      for (const frame of frames) {
        const lines = frame.split(/\r?\n/);
        const event =
          lines
            .find((l) => l.startsWith("event:"))
            ?.slice(6)
            .trim() || "message";
        if (event === "done" && received) return;
        const data = lines
          .filter((l) => l.startsWith("data:"))
          .map((l) => l.slice(5).trimStart())
          .join("\n");
        if (event === "approval") {
          review(JSON.parse(data));
          received = true;
        }
        if (event === "error") throw Error(JSON.parse(data));
        if (event === "message" && data) {
          const text = JSON.parse(data);
          if (typeof text === "string" && text) {
            append(text);
            received = true;
          }
        }
      }
    }
    throw Error(
      "Response incomplete. Reopen this conversation to check its history.",
    );
  } finally {
    await reader.cancel();
  }
}
