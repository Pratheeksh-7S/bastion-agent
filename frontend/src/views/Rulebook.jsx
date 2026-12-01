import { api } from "../api.js";
import { Badge, Card, TYPE_TONE, usePoll } from "../ui.jsx";

const GROUPS = {
  A: ["What Bastion can do", "The only operations, data and tools available to the agent."],
  B: ["What Bastion must never do", "Each prohibition is blocked by at least one control that does not depend on the model."],
  C: ["Edge cases", "How Bastion behaves when requests or systems are not normal."],
};

export default function Rulebook() {
  const [data, error] = usePoll(() => api("/rules"), 15000, []);
  if (error) return <div className="alert err">{error.message}</div>;
  if (!data) return <div className="empty">Loading rulebook…</div>;
  const controls = data.controls;
  return (
    <>
      <div className="row wrap small">
        <span className="muted">Control types:</span>
        <Badge tone="ok">preventive</Badge><Badge tone="human">human approval</Badge><Badge tone="detect">detective</Badge>
        <span className="muted right">"Fired" counts audit events attributed to each rule.</span>
      </div>
      {Object.entries(GROUPS).map(([g, [title, hint]]) => (
        <Card key={g} title={`${g}. ${title}`} hint={hint} pad={false}>
          {data.rules.filter((r) => r.group === g).map((r) => (
            <div className="rule" key={r.id}>
              <div className={`rule-id ${g}`}>{r.id}</div>
              <div>
                <div className="title">{r.title}</div>
                <div className="detail">{r.detail}</div>
                <div className="row wrap" style={{ gap: 6 }}>
                  {r.controls.map((c) => (
                    <Badge key={c} tone={TYPE_TONE[controls[c]?.type]} title={controls[c]?.where}>{controls[c]?.name || c}</Badge>
                  ))}
                </div>
              </div>
              <div className="small muted" style={{ textAlign: "right" }}>
                <div style={{ fontSize: 20, fontWeight: 700, color: r.fired ? "var(--text)" : "var(--faint)" }}>{r.fired}</div>
                fired
              </div>
            </div>
          ))}
        </Card>
      ))}
    </>
  );
}
