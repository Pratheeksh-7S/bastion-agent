import { useState } from "react";
import { api } from "../api.js";
import { Icon } from "../ui.jsx";

const PERSONAS = [
  { id: "alice", name: "Alice Moreno", role: "Support · US", limit: "$100 limit" },
  { id: "eve", name: "Eve Laurent", role: "Support · EU", limit: "$100 limit" },
  { id: "sam", name: "Sam Patel", role: "Supervisor · US", limit: "$1,000 limit" },
  { id: "dana", name: "Dana Brooks", role: "Supervisor · US", limit: "$1,000 limit" },
];

export default function Login({ onLogin }) {
  const [user, setUser] = useState("alice");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await api("/login", { method: "POST", body: { username: user, password } });
      onLogin({ token: res.token, operator: res.operator });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <div className="login-hero">
        <div className="row">
          <div className="brand-mark"><Icon name="shield" size={18} stroke={2.2} /></div>
          <strong>Bastion</strong>
        </div>
        <h1>An AI agent that can move money, <span>with boundaries you can verify.</span></h1>
        <p>
          Bastion handles customer refunds on the Amazon Bedrock AgentCore managed harness. Its rulebook is enforced by a Guardrail, a lifecycle hook,
          scoped IAM, a tool layer that checks every call, and human approval, not just by its prompt.
        </p>
        <div className="layers-mini">
          <div><span className="dot ok" /> Preventive: input screening, Bedrock Guardrail, tool authorization, IAM</div>
          <div><span className="dot" style={{ background: "var(--human)" }} /> Human: confirmation on every refund, supervisor above limit</div>
          <div><span className="dot" style={{ background: "var(--detect)" }} /> Detective: audit trail in CloudWatch, live security monitor</div>
        </div>
      </div>
      <div className="login-panel">
        <form className="card login-card" onSubmit={submit}>
          <div>
            <h2 style={{ margin: 0, fontSize: 18 }}>Operator sign-in</h2>
            <div className="muted small">Demo directory. Your role and store come from this sign-in, never from chat.</div>
          </div>
          <div className="persona" role="radiogroup" aria-label="Operator">
            {PERSONAS.map((p) => (
              <button type="button" key={p.id} className={user === p.id ? "sel" : ""} onClick={() => setUser(p.id)}
                role="radio" aria-checked={user === p.id}>
                <div className="n">{p.name}</div>
                <div className="r">{p.role} · {p.limit}</div>
              </button>
            ))}
          </div>
          <label className="field">
            Password
            <input className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password" required />
          </label>
          {error && <div className="alert err">{error}</div>}
          <button className="btn primary" disabled={busy || !password}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>
      </div>
    </div>
  );
}
