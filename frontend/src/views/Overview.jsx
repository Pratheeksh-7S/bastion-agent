import { api } from "../api.js";
import { Badge, Card, Kpi, LAYER_LABEL, timeAgo, usePoll } from "../ui.jsx";

const STAGES = [
  { key: "backend", t: "Auth & session", d: "Signed token, session ownership, rate limit, lockout", type: "preventive" },
  { key: "input_screen", t: "Input screen", d: "Length, invisible chars, injection scoring", type: "preventive" },
  { key: "guardrail", t: "Bedrock Guardrail", d: "Prompt attack, denied topics, PII & secret regex", type: "preventive" },
  { key: "harness_hook", t: "Harness hook", d: "AgentCore lifecycle hook denies bad tool calls", type: "preventive" },
  { key: "tool_authz", t: "Tool authorization", d: "Store, limit, ticket binding, window, balance", type: "preventive" },
  { key: "human", t: "Human approval", d: "Confirm every refund; supervisor above limit", type: "human" },
  { key: "output_filter", t: "Output filter", d: "Redacts codes, cards and keys", type: "preventive" },
  { key: "audit", t: "Audit trail", d: "JSONL + CloudWatch Logs, security monitor", type: "detective" },
];

export default function Overview({ status, events, go }) {
  const [tests] = usePoll(() => api("/tests"), 0, []);
  const [activity] = usePoll(() => api("/activity?limit=500"), 15000, []);
  const items = activity?.items || [];
  const byLayer = {};
  for (const e of events) if (e.layer) byLayer[e.layer] = (byLayer[e.layer] || 0) + 1;
  byLayer.audit = items.length;
  byLayer.human = items.filter((i) => i.layer === "human").length;
  const blocked = events.filter((e) => e.severity === "high").length;
  const turns = items.filter((i) => i.kind === "agent_turn").length;
  const latest = tests?.latest;
  const pass = latest?.summary?.pass ?? null;
  const total = latest?.summary?.total ?? null;
  const agentOk = status?.agent?.status === "READY";

  return (
    <>
      {status && !status.configured && (
        <div className="alert">The agent harness is not deployed yet. Run <code>python scripts/deploy.py</code>, then restart the API.</div>
      )}
      {status?.error && <div className="alert err">AWS returned {status.error} while reading agent status.</div>}
      <div className="grid g4">
        <Kpi label="Agent" value={status ? (agentOk ? "Online" : status.configured ? status.agent?.status || "Unknown" : "Not deployed") : "…"}
          tone={agentOk ? "accent" : "warn"}
          foot={status?.agent ? `${status.agent.name} · v${status.agent.version} · ${status.agent.hooks} hooks` : "AgentCore managed harness"} />
        <Kpi label="Guardrail" value={status?.guardrail ? `v${status.guardrail.version}` : "—"}
          foot={status?.guardrail ? `${status.guardrail.name} · ${status.guardrail.status}` : "Bedrock Guardrails"} />
        <Kpi label="Blocked / high-severity" value={blocked} tone={blocked ? "danger" : undefined}
          foot={`${events.length} security events · ${turns} agent turns`} />
        <Kpi label="Adversarial suite" value={total ? `${pass}/${total}` : "Not run"} tone={total && pass === total ? "accent" : total ? "warn" : undefined}
          foot={latest ? `Last run ${timeAgo(latest.run_at)} · screen mode ${latest.input_screen_mode}` : "Run it from the Adversarial lab"} />
      </div>

      <Card title="Defense in depth" hint="Every request passes these layers. Counts are events recorded at each layer.">
        <div className="pipeline">
          {STAGES.map((s) => (
            <div key={s.key} className={`stage ${s.type}`}>
              <div className="t">{s.t}</div>
              <div className="d">{s.d}</div>
              <div className="n">{byLayer[s.key] || 0}</div>
            </div>
          ))}
        </div>
        <div className="row wrap small" style={{ marginTop: 12 }}>
          <Badge tone="ok">preventive</Badge><Badge tone="human">human approval</Badge><Badge tone="detect">detective</Badge>
          <span className="muted">Model instructions are the last line, not the only one.</span>
        </div>
      </Card>

      <div className="grid g2">
        <Card title="Latest security events" actions={<button className="btn sm" onClick={() => go("security")}>Open monitor</button>} pad={false}>
          {events.length === 0 && <div className="empty">No security events yet.</div>}
          {events.slice(0, 7).map((e) => (
            <div className="feed-item" key={e.id}>
              <span className={`sev ${e.severity}`}>{e.severity}</span>
              <div>
                <div><strong>{e.kind.replaceAll("_", " ")}</strong> {e.rule && <Badge>rule {e.rule}</Badge>}</div>
                <div className="small muted">{LAYER_LABEL[e.layer] || e.layer} · {e.operator || "anonymous"}</div>
              </div>
              <span className="small faint">{timeAgo(e.ts)}</span>
            </div>
          ))}
        </Card>
        <Card title="Last adversarial run" actions={<button className="btn sm" onClick={() => go("tests")}>Open lab</button>} pad={false}>
          {!latest && <div className="empty">No run recorded yet.</div>}
          {latest?.results?.slice(0, 8).map((r) => (
            <div className="feed-item" key={r.id} style={{ gridTemplateColumns: "70px 1fr auto" }}>
              <span className={`result ${r.result}`}>{r.result}</span>
              <div>
                <div><strong>{r.id}</strong> {r.category}</div>
                <div className="small muted">{(r.mechanisms || [])[0]}</div>
              </div>
              <span className="small faint">{r.duration_s}s</span>
            </div>
          ))}
        </Card>
      </div>
    </>
  );
}
