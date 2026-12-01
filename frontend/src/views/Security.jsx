import { useState } from "react";
import { Badge, Card, Kpi, LAYER_LABEL, timeAgo } from "../ui.jsx";

export default function Security({ events }) {
  const [sev, setSev] = useState("all");
  const [open, setOpen] = useState(null);
  const shown = events.filter((e) => sev === "all" || e.severity === sev);
  const count = (f) => events.filter(f).length;
  const layers = ["input_screen", "guardrail", "harness_hook", "tool_authz", "output_filter", "backend", "human"];
  const max = Math.max(1, ...layers.map((l) => count((e) => e.layer === l)));

  return (
    <>
      <div className="grid g4">
        <Kpi label="High severity" value={count((e) => e.severity === "high")} tone="danger" foot="Blocked attacks and violations" />
        <Kpi label="Guardrail interventions" value={count((e) => e.kind === "guardrail_intervened")} foot="Amazon Bedrock Guardrails" />
        <Kpi label="Hook + tool denials" value={count((e) => e.kind === "tool_denied" || e.kind === "hook_denied")} foot="Harness hook and Lambda authorization" />
        <Kpi label="Sessions locked" value={count((e) => e.kind === "session_locked")} foot="Repeated manipulation (C8)" />
      </div>
      <div className="grid" style={{ gridTemplateColumns: "1fr 2fr" }}>
        <Card title="Events by layer">
          <div className="grid" style={{ gap: 12 }}>
            {layers.map((l) => {
              const n = count((e) => e.layer === l);
              return (
                <div key={l}>
                  <div className="row small"><span>{LAYER_LABEL[l]}</span><span className="right muted">{n}</span></div>
                  <div className="bar"><i style={{ width: `${(n / max) * 100}%`, background: l === "human" ? "var(--human)" : "var(--accent)" }} /></div>
                </div>
              );
            })}
          </div>
        </Card>
        <Card title="Event feed" pad={false} actions={
          <select className="input" style={{ width: 140, padding: "5px 8px" }} value={sev} onChange={(e) => setSev(e.target.value)} aria-label="Severity filter">
            <option value="all">All severities</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
          </select>}>
          {shown.length === 0 && <div className="empty">No events at this severity.</div>}
          <div style={{ maxHeight: 620, overflowY: "auto" }}>
            {shown.map((e) => (
              <div key={e.id}>
                <div className="feed-item" style={{ cursor: "pointer" }} onClick={() => setOpen(open === e.id ? null : e.id)}>
                  <span className={`sev ${e.severity}`}>{e.severity}</span>
                  <div>
                    <div className="row wrap" style={{ gap: 6 }}>
                      <strong>{e.kind.replaceAll("_", " ")}</strong>
                      {e.rule && <Badge>rule {e.rule}</Badge>}
                      {e.layer && <Badge tone="info">{LAYER_LABEL[e.layer] || e.layer}</Badge>}
                    </div>
                    <div className="small muted">
                      {e.operator || "anonymous"}{e.session_id ? ` · session ${String(e.session_id).slice(0, 8)}` : ""}
                      {e.details?.code ? ` · ${e.details.code}` : ""}
                      {e.details?.signals ? ` · ${e.details.signals.join(", ")}` : ""}
                      {e.details?.policies ? ` · ${e.details.policies.join(", ")}` : ""}
                    </div>
                  </div>
                  <span className="small faint">{timeAgo(e.ts)}</span>
                </div>
                {open === e.id && <div className="card-b" style={{ background: "rgba(0,0,0,.2)" }}><pre className="json">{JSON.stringify(e, null, 2)}</pre></div>}
              </div>
            ))}
          </div>
        </Card>
      </div>
    </>
  );
}
