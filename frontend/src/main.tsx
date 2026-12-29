import { Library } from "./Library";
import { useEffect, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  Approval,
  signIn,
  clearSession,
  api,
  chat,
  Message,
  Thread,
  Policy,
} from "./api";
import { MarkdownMessage } from "./MarkdownMessage";
import "./styles.css";

const base = "/chat-threads";
function App({ name }: { name: string }) {
  const [threads, update] = useState<Thread[]>([]),
    [policies, catalog] = useState<Policy[]>([]);
  const [id, select] = useState(""),
    [messages, show] = useState<Message[]>([]),
    [draft, write] = useState("");
  const [busy, lock] = useState(false),
    [error, warn] = useState(""),
    [selected, pick] = useState<number[]>([]);
  const [pending, setPending] = useState<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null),
    input = useRef<HTMLTextAreaElement>(null);
  async function run(task: () => Promise<void>) {
    if (busy) return;
    lock(true);
    warn("");
    try {
      await task();
    } catch (e) {
      warn(e instanceof Error ? e.message : "Request failed.");
    } finally {
      lock(false);
    }
  }
  function load() {
    run(async () => {
      await Promise.all([
        api<Thread[]>(base).then(update),
        api<Policy[]>("/products").then(catalog),
      ]);
    });
  }
  useEffect(load, []);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [messages]);
  const [docs, setDocs] = useState<string[]>([]),
    [approval, review] = useState<Approval | null>(null),
    [prepare, requestDraft] = useState(false),
    [epoch, change] = useState(0);
  function decide(approved: boolean) {
    if (!approval) return;
    run(async () => {
      const result = await api<{ message: string }>("/chat/resume", "POST", {
        thread_id: id,
        action_id: approval.action_id,
        approved,
      });
      review(null);
      show([...messages, { role: "assistant", content: result.message }]);
    });
  }
  function reset() {
    review(null);
    requestDraft(false);
    change((x) => x + 1);
    setDocs([]);
    select("");
    show([]);
    write("");
    warn("");
    pick([]);
  }
  function open(key: string) {
    run(async () => {
      const data = await api<{ messages: Message[] }>(
        base + "/" + key + "/messages",
      );
      const item = await api<Approval | null>("/chat/" + key + "/approval");
      reset();
      review(item);
      select(key);
      show(data.messages);
      write("");
    });
  }
  function edit(remove = false) {
    run(async () => {
      const path = base + "/" + id;
      if (remove) {
        if (!confirm("Delete this conversation and its history?")) return;
        await api(path, "DELETE");
        update(threads.filter((t) => t.id !== id));
        reset();
      } else {
        const title = prompt(
          "Conversation title",
          threads.find((t) => t.id === id)?.title,
        )?.trim();
        if (!title) return;
        const item = await api<Thread>(path, "PATCH", { title });
        update(threads.map((t) => (t.id === id ? item : t)));
      }
    });
  }
  function suggest(q: string) {
    write(q);
    input.current?.focus();
  }
  function send() {
    const q = draft.trim();
    if (!q || approval) return;
    run(async () => {
      let key = id;
      if (!key) {
        const item = await api<Thread>(base, "POST", { title: q.slice(0, 80) });
        key = item.id;
        select(key);
        update([item, ...threads]);
      }
      const start: Message[] = [...messages, { role: "user", content: q }];
      show(start);
      write("");
      const controller = new AbortController();
      setPending(controller);
      let answer = "";
      try {
        await chat(
          key,
          q,
          controller.signal,
          (text) => {
            answer += text;
            show([...start, { role: "assistant", content: answer }]);
          },
          docs,
          prepare && docs.length > 0,
          review,
        );
        requestDraft(false);
      } catch (e) {
        if (controller.signal.aborted)
          warn("Stopped. The response may be incomplete.");
        else {
          write(q);
          throw e;
        }
      } finally {
        setPending(null);
      }
    });
  }
  const chosen = policies.filter((p) => selected.includes(p.id));
  return (
    <main>
      <aside>
        <b className="logo">
          <i />
          PolicyLens
        </b>
        <button className="primary" disabled={busy} onClick={reset}>
          ＋ New conversation
        </button>
        <small>RECENT</small>
        <nav>
          {threads.map((t) => (
            <button
              key={t.id}
              disabled={busy}
              className={id === t.id ? "active" : ""}
              onClick={() => open(t.id)}
            >
              {t.title}
            </button>
          ))}
        </nav>
        <footer>
          {name}{" "}
          <button
            disabled={busy}
            onClick={() =>
              run(async () => {
                await api("/auth/logout", "POST");
                clearSession();
              })
            }
          >
            Sign out
          </button>
        </footer>
      </aside>
      <section>
        <header>
          Policy research{" "}
          <span>
            {id && (
              <>
                <button disabled={busy} onClick={() => edit()}>
                  Rename
                </button>
                <button disabled={busy} onClick={() => edit(true)}>
                  Delete
                </button>
              </>
            )}
          </span>
        </header>
        <article>
          <div className="inner">
            <Library
              key={epoch}
              selected={docs}
              onSelection={setDocs}
              policies={policies}
              reload={load}
            />
            {!messages.length && (
              <>
                <small>CANADA / SAMPLE POLICIES</small>
                <h1>Understand your coverage.</h1>
                <p>
                  Ask about a clause or select two sample policies to compare
                  their wording.
                </p>
                <div className="cards">
                  {policies.map((p) => (
                    <button
                      key={p.id}
                      disabled={busy}
                      aria-pressed={selected.includes(p.id)}
                      onClick={() =>
                        pick(
                          selected.includes(p.id)
                            ? selected.filter((k) => k !== p.id)
                            : [...selected.slice(-1), p.id],
                        )
                      }
                    >
                      <small>
                        {p.insurer} · {p.category}
                      </small>
                      {p.name}
                    </button>
                  ))}
                </div>
                {chosen.length > 0 ? (
                  <button
                    className="primary"
                    disabled={busy}
                    onClick={() => run(async () => {
                      const available = await api<{id:string;product_id:number|null;state:string}[]>("/public/documents");
                      const keys = chosen.map(p => {
                        const matches = available.filter(d => d.product_id === p.id && d.state === "ready");
                        if (matches.length !== 1) throw Error("Select the exact PDFs in Policy library. Each card needs one ready document.");
                        return matches[0].id;
                      });
                      if (docs.length && !confirm("Replace the current PDF selection with these public samples?")) return;
                      setDocs(keys);
                      requestDraft(false);
                      suggest((keys.length === 2 ? "Compare" : "Explain") + " the coverage limits and exclusions for " + chosen.map(p => p.name).join(" and ") + ". Cite the policy sections.");
                    })}
                  >
                    {chosen.length === 2
                      ? "Compare policies"
                      : "Ask about policy"}{" "}
                    →
                  </button>
                ) : (
                  !policies.length && (
                    <p>
                      {busy
                        ? "Loading…"
                        : "No policies loaded. Check the API or import the samples."}
                    </p>
                  )
                )}
              </>
            )}
            {messages.map((m, k) => (
              <div className={m.role} key={k}>
                <small>{m.role === "user" ? "YOU" : "POLICYLENS"}</small>
                {m.role === "user" ? (
                  m.content
                ) : (
                  <MarkdownMessage content={m.content} />
                )}
              </div>
            ))}
            {pending && <p role="status">Reading response…</p>}
            <div ref={end} />
          </div>
        </article>
        <div className="bottom">
          {error && (
            <div role="alert">
              {error}{" "}
              <button disabled={busy} onClick={load}>
                Refresh list
              </button>
            </div>
          )}
          {approval ? (
            <section aria-label="Review draft">
              <strong>Review local claim draft</strong>
              <p style={{ whiteSpace: "pre-wrap" }}>{approval.body}</p>
              <p>Nothing will be sent to an insurer.</p>
              <button disabled={busy} onClick={() => decide(true)}>
                Save draft
              </button>{" "}
              <button disabled={busy} onClick={() => decide(false)}>
                Discard
              </button>
            </section>
          ) : (
            docs.length > 0 && (
              <label>
                {docs.length} selected for chat ·{" "}
                <input
                  type="checkbox"
                  checked={prepare}
                  disabled={busy}
                  onChange={(e) => requestDraft(e.target.checked)}
                />{" "}
                Prepare a local claim draft for review
              </label>
            )
          )}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              send();
            }}
          >
            <textarea
              aria-label="Policy question"
              ref={input}
              placeholder="Ask about a policy…"
              value={draft}
              disabled={busy || !!approval}
              onChange={(e) => write(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  send();
                }
              }}
            />
            {pending ? (
              <button
                type="button"
                className="primary"
                onClick={() => pending.abort()}
              >
                Stop
              </button>
            ) : (
              <button
                className="primary"
                disabled={busy || !!approval || !draft.trim()}
              >
                Send ↑
              </button>
            )}
          </form>
          <footer>
            Public samples only. Do not enter personal details. Verify answers
            against the issued policy.
          </footer>
        </div>
      </section>
    </main>
  );
}
function Account() {
  const [name, setName] = useState(""),
    [register, toggle] = useState(false),
    [error, warn] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    const reset = () => {
      setName("");
      warn("");
      toggle(false);
    };
    window.addEventListener("signed-out", reset);
    return () => window.removeEventListener("signed-out", reset);
  }, []);
  if (name) return <App name={name} />;
  return (
    <div className="account">
      <b className="logo">
        <i />
        PolicyLens
      </b>
      <h1>{register ? "Create account" : "Sign in"}</h1>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          setBusy(true);
          warn("");
          try {
            const username = String(data.get("username"));
            await signIn(
              username,
              String(data.get("password")),
              register ? String(data.get("email")) : undefined,
            );
            setName(username);
          } catch (err) {
            warn(err instanceof Error ? err.message : "Try again");
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          Username
          <input
            required
            name="username"
            pattern="[A-Za-z0-9_.\-]{3,64}"
            autoComplete="username"
          />
        </label>
        {register && (
          <label>
            Email
            <input required type="email" name="email" />
          </label>
        )}
        <label>
          Password · 10 characters minimum
          <input
            required
            type="password"
            minLength={10}
            maxLength={128}
            name="password"
            autoComplete={register ? "new-password" : "current-password"}
          />
        </label>
        {error && <div role="alert">{error}</div>}
        <button disabled={busy} className="primary">
          {register ? "Create account" : "Sign in"}
        </button>
      </form>
      <button
        disabled={busy}
        onClick={() => {
          toggle(!register);
          warn("");
        }}
      >
        {register ? "Already registered? Sign in" : "Create an account"}
      </button>
      <footer>Local research workspace · Use test credentials only</footer>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<Account />);
