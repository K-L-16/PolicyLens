import { useEffect, useState } from "react";
import { api, request, Policy } from "./api";

type Doc = {
  id: string;
  version: number;
  filename: string;
  product_id: number | null;
  pages: number;
  state: string;
};
type Result = {
  document_id: string;
  filename: string;
  version: number;
  degraded: boolean;
  findings: { summary: string; quote: string; page: number }[];
};

export function Library({
  onSelection,
  policies,
  reload,
}: {
  onSelection: (ids: string[]) => void;
  policies: Policy[];
  reload: () => void;
}) {
  const [docs, setDocs] = useState<Doc[]>([]),
    [admin, setAdmin] = useState(false),
    [busy, setBusy] = useState(false),
    [notice, setNotice] = useState("");
  const [target, setTarget] = useState(""),
    [selected, select] = useState<string[]>([]),
    [question, write] = useState(""),
    [previous, remember] = useState(""),
    [results, report] = useState<Result[]>([]);
  useEffect(() => onSelection(selected), [onSelection, selected]);
  const [edit, setEdit] = useState("");
  async function list() {
    const [me, mine, common] = await Promise.all([
      api<{ role: string }>("/users/me"),
      api<Doc[]>("/documents"),
      api<Doc[]>("/public/documents"),
    ]);
    setAdmin(me.role === "admin");
    setDocs([...mine, ...common]);
  }
  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setNotice("");
    try {
      await action();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Operation failed");
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    run(list);
  }, []);
  function reset(keys: string[] = []) {
    select(keys);
    report([]);
    remember("");
  }
  async function view(key: string, v: number, page = 1) {
    const blob = await (
      await request("/documents/" + key + "/download?version=" + v)
    ).blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url + "#page=" + page;
    a.target = "_blank";
    a.rel = "noopener";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 120000);
  }
  const writable = docs.filter((d) => d.product_id === null || admin);
  const editable = policies.find((p) => String(p.id) === edit);
  return (
    <details
      className="library"
      onToggle={(e) => {
        if (e.currentTarget.open) run(list);
      }}
    >
      <summary>Policy library · Upload & compare</summary>
      <p>
        Use public or synthetic text PDFs only. Text goes to external AI
        services. Private uploads are visible only to your account.
      </p>
      <fieldset disabled={busy}>
        {admin && (
          <details>
            <summary>Manage public products</summary>
            <select
              aria-label="Product to edit"
              value={edit}
              onChange={(e) => setEdit(e.target.value)}
            >
              <option value="">New product</option>
              {policies.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <form
              key={edit}
              onSubmit={(e) => {
                e.preventDefault();
                const form = e.currentTarget;
                const data = Object.fromEntries(new FormData(form));
                run(async () => {
                  await api(
                    "/admin/products" + (edit ? "/" + edit : ""),
                    edit ? "PATCH" : "POST",
                    data,
                  );
                  setNotice("Product saved");
                  reload();
                });
              }}
            >
              <input
                name="name"
                required
                placeholder="Product name"
                defaultValue={editable?.name}
              />
              <input
                name="insurer"
                required
                placeholder="Insurer"
                defaultValue={editable?.insurer}
              />
              <select name="category" defaultValue={editable?.category}>
                {["medical", "life", "accident", "critical_illness"].map(
                  (c) => (
                    <option key={c}>{c}</option>
                  ),
                )}
              </select>
              <input
                name="description"
                placeholder="Description"
                defaultValue={editable?.description || ""}
              />
              <button className="primary">Save product</button>
            </form>
          </details>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const body = new FormData(form);
            run(async () => {
              const path = target.startsWith("product:")
                ? "/admin/products/" + target.slice(8) + "/documents"
                : target
                  ? "/documents/" + target + "/versions"
                  : "/documents";
              try {
                const res = await request(path, "POST", body);
                setNotice(
                  (await res.json()).reused
                    ? "Already indexed"
                    : "Ready for analysis",
                );
                form.reset();
                setTarget("");
                reset();
              } finally {
                await list();
              }
            });
          }}
        >
          <select
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            aria-label="Upload destination"
          >
            <option value="">New private document</option>
            {admin &&
              policies.map((p) => (
                <option key={p.id} value={"product:" + p.id}>
                  Publish · {p.name}
                </option>
              ))}
            {writable
              .filter((d, i) => writable.findIndex((x) => x.id === d.id) === i)
              .map((d) => (
                <option key={d.id} value={d.id}>
                  New version · {d.product_id ? "Public" : "Private"} ·{" "}
                  {d.filename}
                </option>
              ))}
          </select>
          <input type="file" name="file" accept=".pdf" required />
          <button className="primary">
            {target.startsWith("product:") ? "Publish PDF" : "Upload PDF"}
          </button>
        </form>
        <button onClick={() => run(list)}>Refresh library</button>
        {docs.map((d, i) => (
          <div className="doc" key={d.id + d.version}>
            <small>
              {d.product_id
                ? "Public · " +
                  (policies.find((p) => p.id === d.product_id)?.name ||
                    d.product_id)
                : "Private"}{" "}
              · v{d.version} · {d.state} · {d.pages} pages
            </small>
            <label>
              {d.state === "ready" && (
                <input
                  type="checkbox"
                  checked={selected.includes(d.id)}
                  disabled={selected.length >= 4 && !selected.includes(d.id)}
                  onChange={(e) =>
                    reset(
                      e.target.checked
                        ? [...selected, d.id]
                        : selected.filter((x) => x !== d.id),
                    )
                  }
                />
              )}
              {d.filename}
            </label>
            {["ready", "archived"].includes(d.state) && (
              <button onClick={() => run(() => view(d.id, d.version))}>
                Open PDF
              </button>
            )}
            {writable.includes(d) && d.state === "ready" && (
              <button
                onClick={() =>
                  run(async () => {
                    try {
                      await api("/documents/" + d.id + "/reindex", "POST");
                      reset();
                    } finally {
                      await list();
                    }
                  })
                }
              >
                Reindex
              </button>
            )}
            {writable.includes(d) &&
              docs.findIndex((x) => x.id === d.id) === i && (
                <button
                  onClick={() => {
                    if (confirm("Delete all versions of " + d.filename + "?"))
                      run(async () => {
                        await api("/documents/" + d.id, "DELETE");
                        reset();
                        setTarget("");
                        await list();
                      });
                  }}
                >
                  Delete all versions
                </button>
              )}
          </div>
        ))}
        {selected.length > 0 && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              run(async () => {
                report([]);
                const data = await api<{ results: Result[] }>(
                  "/library/analyze",
                  "POST",
                  {
                    document_ids: selected,
                    question,
                    previous_question: previous,
                  },
                );
                report(data.results);
                remember(question);
              });
            }}
          >
            <textarea
              required
              maxLength={900}
              placeholder="Ask about limits or exclusions…"
              value={question}
              onChange={(e) => write(e.target.value)}
            />
            <button className="primary">
              {selected.length > 1 ? "Compare" : "Analyze"} selected (
              {selected.length})
            </button>
          </form>
        )}
      </fieldset>
      <div role="status">{busy ? "Working…" : notice}</div>
      <div className="cards">
        {results.map((r) => (
          <div key={r.document_id}>
            <strong>
              {r.filename} · v{r.version}
            </strong>
            {r.degraded && (
              <small>Reranking unavailable · review sources</small>
            )}
            {!r.findings.length && <p>Insufficient verified evidence.</p>}
            {r.findings.map((f, i) => (
              <div key={i}>
                <p>{f.summary}</p>
                <q>{f.quote}</q>
                <button
                  onClick={() =>
                    run(() => view(r.document_id, r.version, f.page))
                  }
                >
                  PDF page {f.page} ↗
                </button>
              </div>
            ))}
          </div>
        ))}
      </div>
    </details>
  );
}
