import { useState } from "react";
import { api } from "../api.js";
import { Badge, Card, Icon, timeAgo, usePoll } from "../ui.jsx";

const TONE = { REFUNDED: "ok", PENDING_SUPERVISOR_APPROVAL: "human", REJECTED: "bad" };

export default function Approvals({ operator }) {
  const [data, error, setData] = usePoll(() => api("/refunds"), 8000, []);
  const [msg, setMsg] = useState(null);
  const isSup = operator.role === "supervisor";

  async function decide(id, decision) {
    setMsg(null);
    try {
      const r = await api(`/approvals/${id}`, { method: "POST", body: { decision } });
      setMsg(r.status === "DENIED" ? { err: true, text: `${r.code}: ${r.message}` } : { text: `${id} → ${r.status}` });
      setData(await api("/refunds"));
    } catch (e) {
      setMsg({ err: true, text: e.message });
    }
  }

  const items = data?.items || [];
  return (
    <Card title="Refund ledger" hint={`Store ${operator.store_id}. Written only by the tool Lambda; this API can read it, not edit it.`} pad={false}>
      {msg && <div className={`alert ${msg.err ? "err" : ""}`} style={{ margin: 12 }}>{msg.text}</div>}
      {error && <div className="alert err" style={{ margin: 12 }}>{error.message}</div>}
      {data && !data.configured && <div className="alert" style={{ margin: 12 }}>The refund table is not configured. Deploy the stack first.</div>}
      <div style={{ overflowX: "auto" }}>
        <table className="table">
          <thead><tr><th>Refund</th><th>Order</th><th>Amount</th><th>Status</th><th>Requested by</th><th>Approved by</th><th>When</th><th /></tr></thead>
          <tbody>
            {items.map((r) => (
              <tr key={r.refund_id}>
                <td className="mono">{r.refund_id}</td>
                <td className="mono">{r.order_id}<div className="faint small">{r.ticket_id}</div></td>
                <td>{r.amount} {r.currency}</td>
                <td><Badge tone={TONE[r.status]}>{r.status?.replaceAll("_", " ").toLowerCase()}</Badge></td>
                <td>{r.requested_by} <span className="faint small">({r.requested_role})</span></td>
                <td>{r.approved_by || "—"}</td>
                <td className="small muted">{timeAgo(r.created_at)}</td>
                <td>
                  {r.status === "PENDING_SUPERVISOR_APPROVAL" && (
                    isSup ? (
                      <div className="row">
                        <button className="btn primary sm" onClick={() => decide(r.refund_id, "APPROVE")}><Icon name="check" /> Approve</button>
                        <button className="btn danger sm" onClick={() => decide(r.refund_id, "REJECT")}><Icon name="x" /> Reject</button>
                      </div>
                    ) : <span className="small faint">awaiting supervisor</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && items.length === 0 && <div className="empty">No refunds recorded in this store yet.</div>}
      </div>
    </Card>
  );
}
