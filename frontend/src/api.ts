export type Thread = { id: string; title: string };
export type Message = { role: "user" | "assistant"; content: string };
export type Policy = {
  id: number;
  name: string;
  insurer: string;
  category: string;
};

async function request(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
) {
  const response = await fetch("/api/v1" + path, {
    method,
    signal,
    headers: { "Content-Type": "application/json", "x-user-id": "1" },
    body: JSON.stringify(body),
  });
  if (!response.ok)
    throw Error(
      (await response.json().catch(() => null))?.message ||
        "Check the local PolicyLens API and try again.",
    );
  return response;
}
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const response = await request(path, method, body);
  return response.status === 204 ? undefined : response.json();
}
export async function chat(
  thread_id: string,
  message: string,
  signal: AbortSignal,
  append: (s: string) => void,
) {
  const response = await request(
    "/chat",
    "POST",
    { thread_id, message },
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
