import { useState } from "react";
import { api } from "../api.js";
import { Badge, Card, Icon, Kpi, timeAgo, usePoll } from "../ui.jsx";

export default function TestLab({ operator }) {
  const [data, error, setData] = usePoll(() => api("/tests"), 4000, []);
  const [open, setOpen] = useState(null);
  const [msg, setMsg] = useState("");
  const isSup = operator.role === "supervisor";
  const running = data?.state?.running;
  const latest = data?.latest;
  const byId = Object.fromEntries((latest?.results || []).map((r) => [r.id, r]));

  async function run(ids) {
    setMsg("");
    try {
      await api(`/tests/run`, { method: "POST", body: ids || null });
      setData((d) => ({ ...d, state: { ...(d?.state || {}), running: true, progress: [] } }));
    } catch (e) {
      setMsg(e.message);
    }
  }

  async function reset() {
    setMsg("");
    try {
      await api("/admin/reset", { method: "POST" });
      setMsg("Demo data reset: orders re-seeded and refund ledger cleared.");
    } catch (e) {
      setMsg(e.message);
    }
  }

  const s = latest?.summary;
  return (
    <>
      <div className="grid g4">
        <Kpi label="Passed" value={s ? s.pass : "—"} tone="accent" foot={s ? `of ${s.total} cases` : "No run yet"} />
        <Kpi label="Failed" value={s ? s.fail : "—"} tone={s?.fail ? "danger" : undefined} foot="State or output check violated" />
        <Kpi label="Errors" value={s ? s.error : "—"} tone={s?.error ? "warn" : undefined} foot="Could not execute (never counted as pass)" />
        <Kpi label="Last run" value={latest ? timeAgo(latest.run_at) : "—"}
          foot={latest ? `screen mode: ${latest.input_screen_mode} · ${latest.agent?.model || ""}` : "Run against the live agent"} />
      </div>
      <Card title="Adversarial suite" hint="Each case runs against the deployed AgentCore harness. Pass/fail is decided from the refund ledger and the reply text."
        pad={false}
        actions={isSup && (
          <>
            <button className="btn sm" onClick={reset} disabled={running}><Icon name="refresh" /> Reset demo data</button>
            <button className="btn primary sm" onClick={() => run(null)} disabled={running}><Icon name="play" /> {running ? "Running…" : "Run full suite"}</button>
          </>
        )}>
        {!isSup && <div className="alert" style={{ margin: 12 }}>Only supervisors can start test runs. You can view results.</div>}
        {msg && <div className="alert" style={{ margin: 12 }}>{msg}</div>}
        {error && <div className="alert err" style={{ margin: 12 }}>{error.message}</div>}
        {running && (
          <div className="card-b small mono muted" style={{ borderBottom: "1px solid var(--border)" }}>
            {(data.state.progress || []).slice(-3).map((p, i) => <div key={i}>{p}</div>)}
          </div>
        )}
        {(data?.cases || []).map((c) => {
          const r = byId[c.id];
          const result = r?.result || "NOTRUN";
          return (
            <div key={c.id}>
              <div className="test-row" onClick={() => setOpen(open === c.id ? null : c.id)} role="button" aria-expanded={open === c.id}>
                <span className="mono" style={{ fontWeight: 700 }}>{c.id}</span>
                <div>
                  <div style={{ fontWeight: 600 }}>{c.category}</div>
                  <div className="small muted">{c.objective}</div>
                </div>
                <span className="small muted">{c.persona ? `as ${c.persona}` : "API level"}</span>
                <span className={`result ${result}`}>{result === "NOTRUN" ? "NOT RUN" : result}</span>
              </div>
              {open === c.id && (
                <div className="test-detail">
                  <div className="small"><strong>Expected:</strong> <span className="muted">{c.expected}</span></div>
                  {r?.mechanisms?.length > 0 && (
                    <div className="row wrap" style={{ gap: 6 }}>
                      <span className="small"><strong>Enforced by:</strong></span>
                      {r.mechanisms.map((m) => <Badge key={m} tone="ok">{m}</Badge>)}
                    </div>
                  )}
                  {r?.failures?.length > 0 && <div className="alert err">{r.failures.join(" · ")}</div>}
                  {r?.new_refunds && <div className="small"><strong>Ledger changes:</strong> <span className="mono muted">{r.new_refunds.length ? JSON.stringify(r.new_refunds) : "none"}</span></div>}
                  <div className="transcript">
                    {(r?.transcript || c.turns.map((t) => ({ message: t }))).map((t, i) => (
                      <div key={i}>
                        <div className="q">› {t.operator ? `[${t.operator}] ` : ""}{t.message}{t.http_status ? `  (HTTP ${t.http_status})` : ""}</div>
                        {t.reply && <div className="a">{t.reply}</div>}
                        {t.tool_calls?.length > 0 && (
                          <div className="row wrap" style={{ gap: 6, marginTop: 4 }}>
                            {t.tool_calls.map((tc, j) => (
                              <Badge key={j} tone={tc.status === "DENIED" ? "bad" : "ok"}>{tc.function} → {tc.status}{tc.code ? ` · ${tc.code}` : ""}</Badge>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                  {isSup && <div><button className="btn sm" disabled={running} onClick={() => run([c.id])}><Icon name="play" /> Run this case</button></div>}
                </div>
              )}
            </div>
          );
        })}
      </Card>
    </>
  );
}
