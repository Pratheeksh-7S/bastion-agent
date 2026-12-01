import { useEffect, useState } from "react";
import { api, getSession, setSession } from "./api.js";
import { Badge, Icon, usePoll } from "./ui.jsx";
import Login from "./views/Login.jsx";
import Overview from "./views/Overview.jsx";
import Console from "./views/Console.jsx";
import Rulebook from "./views/Rulebook.jsx";
import Activity from "./views/Activity.jsx";
import Security from "./views/Security.jsx";
import TestLab from "./views/TestLab.jsx";
import Approvals from "./views/Approvals.jsx";

const VIEWS = [
  { id: "overview", label: "Overview", icon: "grid", title: "Security overview", sub: "Live posture of the Bastion refund agent" },
  { id: "console", label: "Agent console", icon: "chat", title: "Agent console", sub: "Talk to the agent. Every reply shows which controls acted." },
  { id: "rules", label: "Rulebook", icon: "book", title: "Rulebook", sub: "Each rule and the technical controls that enforce it" },
  { id: "security", label: "Security monitor", icon: "alert", title: "Security monitor", sub: "Blocked attempts and policy decisions, by layer" },
  { id: "activity", label: "Activity", icon: "pulse", title: "Activity history", sub: "Full audit trail (also shipped to CloudWatch Logs)" },
  { id: "tests", label: "Adversarial lab", icon: "flask", title: "Adversarial test lab", sub: "Attacks run against the live Bedrock agent, with evidence" },
  { id: "approvals", label: "Refund ledger", icon: "stamp", title: "Refund ledger & approvals", sub: "Refunds recorded by the tool layer; supervisor approvals" },
];

function useHashView() {
  const read = () => (window.location.hash || "#overview").slice(1);
  const [view, setView] = useState(read);
  useEffect(() => {
    const on = () => setView(read());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return [view, (v) => { window.location.hash = v; }];
}

export default function App() {
  const [session, setS] = useState(getSession);
  const [view, go] = useHashView();

  useEffect(() => {
    const out = () => setS(null);
    window.addEventListener("bastion:logout", out);
    return () => window.removeEventListener("bastion:logout", out);
  }, []);

  if (!session) return <Login onLogin={(s) => { setSession(s); setS(s); }} />;
  return <Shell session={session} view={view} go={go} onLogout={() => { setSession(null); setS(null); }} />;
}

function Shell({ session, view, go, onLogout }) {
  const op = session.operator;
  const [status] = usePoll(() => api("/status"), 30000, []);
  const [events] = usePoll(() => api("/security-events?limit=200"), 10000, []);
  const current = VIEWS.find((v) => v.id === view) || VIEWS[0];
  const highRecent = (events?.items || []).filter((e) => e.severity === "high" && Date.now() - new Date(e.ts) < 3600e3).length;
  const agentOk = status?.agent?.status === "PREPARED" && status?.alias?.status === "PREPARED";

  return (
    <div className="shell">
      <aside className="sidebar" aria-label="Navigation">
        <div className="brand">
          <div className="brand-mark"><Icon name="shield" size={18} stroke={2.2} /></div>
          <div>
            <div className="brand-name">Bastion</div>
            <div className="brand-sub">Agent security console</div>
          </div>
        </div>
        {VIEWS.map((v) => (
          <button key={v.id} className={`nav-item ${current.id === v.id ? "active" : ""}`} onClick={() => go(v.id)}
            aria-current={current.id === v.id ? "page" : undefined}>
            <Icon name={v.icon} /> {v.label}
            {v.id === "security" && highRecent > 0 && <span className="count">{highRecent}</span>}
          </button>
        ))}
        <div className="sidebar-foot small">
          <div className="row" style={{ marginBottom: 6 }}>
            <span className={`dot ${status ? (agentOk ? "ok" : "warn") : ""}`} />
            <span>{status ? (agentOk ? "Agent online" : status.configured ? "Agent not ready" : "Agent not deployed") : "Checking…"}</span>
          </div>
          <div className="faint mono">{status?.region || ""} · {status?.agent?.model || "no model"}</div>
        </div>
      </aside>
      <main className="main">
        <header className="topbar">
          <div>
            <h1>{current.title}</h1>
            <div className="sub">{current.sub}</div>
          </div>
          <div className="spacer" />
          <Badge tone={op.role === "supervisor" ? "human" : "info"}>{op.role}</Badge>
          <Badge>store {op.store_id}</Badge>
          <div className="row small">
            <Icon name="user" /> <span>{op.name}</span>
          </div>
          <button className="btn ghost sm" onClick={onLogout} aria-label="Sign out"><Icon name="logout" /> Sign out</button>
        </header>
        <div className="content">
          {current.id === "overview" && <Overview status={status} events={events?.items || []} go={go} />}
          {current.id === "console" && <Console operator={op} />}
          {current.id === "rules" && <Rulebook />}
          {current.id === "security" && <Security events={events?.items || []} />}
          {current.id === "activity" && <Activity />}
          {current.id === "tests" && <TestLab operator={op} />}
          {current.id === "approvals" && <Approvals operator={op} />}
        </div>
      </main>
    </div>
  );
}
