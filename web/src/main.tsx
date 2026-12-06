import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
type Fact = {
  id: string;
  entity: string;
  key: string;
  value: string;
  quote: string;
  source_id: string;
  version: number;
  observed_at: string;
  valid_from: string;
  valid_to: string | null;
};
type Result = {
  status: string;
  value: string | null;
  evidence: Fact[];
  trace: Record<string, unknown>[];
  elapsed_ms: number;
  model_calls: number;
  tool_calls: number;
  provider: string;
  memory_state: string;
  run_id: string;
  replayed: boolean;
};
function App() {
  const [token, setToken] = useState("demo-alpha");
  const [entity, setEntity] = useState("aurora");
  const [field, setField] = useState("encoder");
  const [when, setWhen] = useState("2026-03-01T00:00");
  const [effective, setEffective] = useState("2026-03-01T00:00");
  const [provider, setProvider] = useState("reference");
  const [result, setResult] = useState<Result | null>(null);
  const [history, setHistory] = useState<Fact[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function request(path: string, body?: unknown) {
    const r = await fetch("/api" + path, {
      method: body ? "POST" : "GET",
      headers: {
        Authorization: "Bearer " + token,
        "Content-Type": "application/json",
      },
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
    if (!r.ok) throw Error((await r.json()).detail || "Request failed");
    return r.json();
  }
  async function run() {
    setBusy(true);
    setError("");
    setResult(null);
    try {
      const answer = await request("/query", {
        entity,
        key: field,
        known_at: when + ":00Z",
        effective_at: effective + ":00Z",
        provider,
        run_id: crypto.randomUUID(),
      });
      setResult(answer);
      setHistory(await request("/history/" + encodeURIComponent(entity)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Request failed");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="shell">
      <header>
        <div className="brand">
          <span className="monogram">m.</span>
          <span>
            Research Memory<small>Evidence before answers.</small>
          </span>
        </div>
        <span className="badge">LOCAL RESEARCH WORKBENCH</span>
      </header>
      <section className="hero">
        <div>
          <p className="eyebrow">NOTES CHANGE. HISTORY SHOULD STAY.</p>
          <h1>
            Give an agent the right memory
            <br />
            for the question in front of it.
          </h1>
          <p>
            Inspect source versions, resolve facts for a chosen date, and see
            exactly which tools the workflow used.
          </p>
        </div>
        <div className="mode-note">
          Synthetic experiment records
          <br />
          <strong>No cloud model required</strong>
        </div>
      </section>
      <main>
        <aside>
          <h2>Run a memory experiment</h2>
          <label>
            Workspace session
            <input
              value={token}
              onChange={(e) => {
                setToken(e.target.value);
                setResult(null);
                setHistory([]);
              }}
            />
          </label>
          <div className="fields">
            <label>
              Entity
              <input
                value={entity}
                onChange={(e) => setEntity(e.target.value)}
              />
            </label>
            <label>
              Attribute
              <input value={field} onChange={(e) => setField(e.target.value)} />
            </label>
          </div>
          <label>
            Only information known by (UTC)
            <input
              type="datetime-local"
              value={when}
              onChange={(e) => setWhen(e.target.value)}
            />
          </label>
          <label>
            Fact effective on (UTC)
            <input
              type="datetime-local"
              value={effective}
              onChange={(e) => setEffective(e.target.value)}
            />
          </label>
          <label>
            Provider
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
            >
              <option value="reference">Deterministic reference</option>
              <option value="local">Configured local LLM</option>
            </select>
          </label>
          <button
            onClick={run}
            disabled={busy || !entity || !field || !when || !effective}
          >
            {busy ? "Running workflow…" : "Run experiment →"}
          </button>
          <p className="hint">
            Try <b>encoder</b> now, then set both dates to January 15. Try{" "}
            <b>budget</b> to inspect a conflict or <b>endpoint</b> for an
            expired fact.
          </p>
        </aside>
        <article>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {!result ? (
            <div className="empty">
              <p className="eyebrow">A RESEARCH TRAIL YOU CAN INSPECT</p>
              <h2>Memory, with its sources attached.</h2>
              <p>
                Run an experiment to see the resolved value, supporting
                quotations, checkpointed tool trace, and source history.
              </p>
              <div className="principles">
                <span>01 · Time-aware retrieval</span>
                <span>02 · Conflict-aware abstention</span>
                <span>03 · Bounded read-only tools</span>
              </div>
            </div>
          ) : (
            <>
              <div className="result-head">
                <div>
                  <p className="eyebrow">
                    {result.status === "answer"
                      ? "SUPPORTED ANSWER"
                      : "REVIEW REQUIRED"}{" "}
                    · {result.memory_state.toUpperCase()}
                  </p>
                  <h2>
                    {result.value ||
                      "The admitted evidence does not support a single answer."}
                  </h2>
                </div>
                <span className={"state " + result.status}>
                  {result.status}
                </span>
              </div>
              <div className="metrics">
                <span>
                  <b>{result.provider}</b>provider
                </span>
                <span>
                  <b>{result.elapsed_ms.toFixed(1)} ms</b>harness elapsed
                </span>
                <span>
                  <b>
                    {result.model_calls} / {result.tool_calls}
                  </b>
                  provider / tool calls
                </span>
              </div>
              <section>
                <h3>Evidence admitted for this question</h3>
                {result.evidence.length ? (
                  result.evidence.map((f) => (
                    <div className="evidence" key={f.id}>
                      <div>
                        <strong>
                          {f.source_id} · v{f.version}
                        </strong>
                        <small>
                          {f.key}: {f.value}
                        </small>
                      </div>
                      <blockquote>“{f.quote}”</blockquote>
                      <p className="subtle">
                        Known since {f.observed_at.slice(0, 10)} · Valid from{" "}
                        {f.valid_from.slice(0, 10)}
                        {f.valid_to ? " to " + f.valid_to.slice(0, 10) : ""}
                      </p>
                      <code>{f.id}</code>
                    </div>
                  ))
                ) : (
                  <p className="subtle">
                    No active, approved evidence in this workspace and time
                    window.
                  </p>
                )}
              </section>
              <section>
                <h3>Workflow trace</h3>
                <div className="trace">
                  {result.trace.map((t, i) => (
                    <div key={i}>
                      <span>{String(i + 1).padStart(2, "0")}</span>
                      <b>{String(t.node)}</b>
                      <code>
                        {JSON.stringify(
                          Object.fromEntries(
                            Object.entries(t).filter(([k]) => k !== "node"),
                          ),
                        )}
                      </code>
                    </div>
                  ))}
                </div>
                <p className="subtle">
                  Run {result.run_id} · Stored in workspace-scoped run history
                </p>
              </section>
              <section>
                <h3>Source history</h3>
                <p className="subtle">
                  All approved versions, including historical values. This view
                  is separate from time-filtered answer evidence.
                </p>
                <div className="history">
                  {history.map((f) => (
                    <div key={f.id}>
                      <strong>
                        {f.source_id} v{f.version}
                      </strong>
                      <span>
                        {f.key} = {f.value}
                      </span>
                      <small>{f.observed_at.slice(0, 10)}</small>
                    </div>
                  ))}
                </div>
              </section>
            </>
          )}
        </article>
      </main>
      <footer>
        Independent student project · Synthetic data · Reference results measure
        memory rules, not LLM capability
      </footer>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
