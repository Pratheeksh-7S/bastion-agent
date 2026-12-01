import { useState } from "react";
import { api } from "../api.js";
import { Badge, Card, LAYER_LABEL, usePoll } from "../ui.jsx";

function summary(e) {
  const d = e.details || {};
  if (e.kind === "agent_turn") return `“${(d.prompt || "").slice(0, 90)}” → ${(d.reply || "").slice(0, 120)}`;
  if (e.kind === "tool_call" || e.kind === "tool_denied") return `${d.function} ${JSON.stringify(d.parameters || {})} → ${d.status || d.code}`;
  if (e.kind.startsWith("confirmation")) return `${d.function} ${d.decision || ""} ${JSON.stringify(d.parameters || {})}`;
  if (d.signals) return d.signals.join(", ");
  if (d.policies) return d.policies.join(", ");
  return Object.entries(d).slice(0, 3).map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · ");
}

export default function Activity() {
  const [data, error] = usePoll(() => api("/activity?limit=300"), 8000, []);
  const [q, setQ] = useState("");
  const items = (data?.items || []).filter((e) => !q || JSON.stringify(e).toLowerCase().includes(q.toLowerCase()));
  return (
    <Card title="Audit trail" hint="Append-only. Supervisors see all operators; support staff see their own."
      actions={<input className="input" style={{ width: 240, padding: "6px 10px" }} placeholder="Filter…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Filter activity" />}
      pad={false}>
      {error && <div className="alert err" style={{ margin: 12 }}>{error.message}</div>}
      <div style={{ overflowX: "auto" }}>
        <table className="table">
          <thead><tr><th>Time</th><th>Event</th><th>Operator</th><th>Layer</th><th>Rule</th><th>Details</th></tr></thead>
          <tbody>
            {items.map((e) => (
              <tr key={e.id}>
                <td className="small muted mono" style={{ whiteSpace: "nowrap" }}>{new Date(e.ts).toLocaleTimeString()}</td>
                <td><span className={`sev ${e.severity}`} style={{ padding: "2px 6px", marginRight: 6 }}>{e.severity}</span>{e.kind.replaceAll("_", " ")}</td>
                <td>{e.operator || "—"}</td>
                <td className="small">{LAYER_LABEL[e.layer] || e.layer || "—"}</td>
                <td>{e.rule ? <Badge>{e.rule}</Badge> : "—"}</td>
                <td className="small muted" style={{ maxWidth: 520 }}>{summary(e)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {items.length === 0 && <div className="empty">No activity yet.</div>}
      </div>
    </Card>
  );
}
