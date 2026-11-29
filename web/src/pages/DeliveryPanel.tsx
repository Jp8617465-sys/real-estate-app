import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { components } from "../api/schema";

type Delivery = components["schemas"]["Delivery"];

const when = (iso: string) => new Date(iso).toLocaleString("en-AU", { dateStyle: "medium", timeStyle: "short" });
const detailOf = (error: unknown) => {
  const d = (error as { detail?: unknown } | undefined)?.detail;
  return typeof d === "string" ? d : "That could not be saved.";
};

export function DeliveryPanel({ engagementId, onChanged }: { engagementId: string; onChanged: () => void }) {
  const [d, setD] = useState<Delivery | null>(null);
  const [owner, setOwner] = useState("");
  const [approval, setApproval] = useState({ by: "", via: "client", note: "" });
  const [instruction, setInstruction] = useState({ text: "", by: "", via: "client" });
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    const { data } = await api.GET("/api/v1/engagements/{engagement_id}/delivery", { params: { path: { engagement_id: engagementId } } });
    if (data) {
      setD(data);
      setOwner(data.owner ?? "");
    }
  }, [engagementId]);
  useEffect(() => {
    void load();
  }, [load]);

  const path = { params: { path: { engagement_id: engagementId } } };
  const run = async (action: () => Promise<{ error?: unknown }>, ok: string, after?: () => void) => {
    setMessage("");
    const { error } = await action();
    if (error) return setMessage(detailOf(error));
    await load();
    after?.();
    setMessage(ok);
  };

  if (!d) return null;
  return (
    <section className="panel">
      <h2>Delivery</h2>
      <p className="muted">What we agreed to find, what has been done, what is blocking, and who acts next.</p>

      <div className="edit">
        <input value={owner} onChange={(e) => setOwner(e.target.value)} placeholder="Delivery owner" aria-label="Delivery owner" />
        <button className="button" disabled={!owner.trim() || owner.trim() === d.owner} onClick={() => void run(() => api.PUT("/api/v1/engagements/{engagement_id}/owner", { ...path, body: { owner } }), "Owner saved.", onChanged)}>Save owner</button>
      </div>
      {d.owner_flag && <p className="pill warn">{d.owner_flag}</p>}
      <p>
        <strong>Next purchase milestone:</strong> {d.next_milestone ? d.next_milestone.label : "all recorded"}
      </p>

      <h3>Specialist checks</h3>
      <p className="muted small">{d.specialist_note}</p>
      <ul className="plain">
        {d.specialist_checks.map((c) => (
          <li key={c.kind} className="edit">
            <span>{c.label}</span>
            <select
              value={c.status}
              aria-label={`${c.label} status`}
              onChange={(e) => void run(() => api.PUT("/api/v1/engagements/{engagement_id}/specialist-checks/{kind}", { params: { path: { engagement_id: engagementId, kind: c.kind } }, body: { status: e.target.value, note: c.note } }), `${c.label} updated.`)}
            >
              <option value="outstanding">Outstanding</option>
              <option value="done">Done</option>
              <option value="not_needed">Not needed</option>
            </select>
          </li>
        ))}
      </ul>

      <h3>Brief approval</h3>
      {d.brief.flag ? <p className="pill warn">{d.brief.flag}</p> : <p className="muted small">No unapproved brief changes.</p>}
      {d.brief.last_approval && (
        <p className="muted small">
          Last approved by {d.brief.last_approval.approved_by} ({d.brief.last_approval.via === "client" ? "client" : "agent on their instruction"}) on {when(d.brief.last_approval.approved_at)}.
        </p>
      )}
      <div className="edit">
        <input value={approval.by} onChange={(e) => setApproval({ ...approval, by: e.target.value })} placeholder="Approved by" aria-label="Approved by" />
        <select value={approval.via} onChange={(e) => setApproval({ ...approval, via: e.target.value })} aria-label="Approved how">
          <option value="client">Client</option>
          <option value="agent_on_instruction">Agent on the client&apos;s instruction</option>
        </select>
        <input value={approval.note} onChange={(e) => setApproval({ ...approval, note: e.target.value })} placeholder="Note (optional)" aria-label="Approval note" />
        <button className="button" disabled={!approval.by.trim()} onClick={() => void run(() => api.POST("/api/v1/engagements/{engagement_id}/brief/approvals", { ...path, body: { approved_by: approval.by, via: approval.via, note: approval.note || null } }), "Brief approved.")}>Approve brief</button>
      </div>

      <h3>Properties reviewed</h3>
      <ul className="plain">
        {d.client_summary.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      {[...d.properties.shortlisted, ...d.properties.excluded].some((p) => p.needs_reason) && <p className="pill warn">Some properties have no reason recorded.</p>}

      <h3>Written instructions</h3>
      <ul className="plain">
        {d.instructions.map((i) => (
          <li key={i.id}>
            {i.instruction} <span className="muted small">· {i.given_by} ({i.via === "client" ? "client" : "agent on instruction"}) · {when(i.given_at)}</span>
          </li>
        ))}
        {d.instructions.length === 0 && <li className="muted">No written instructions yet.</li>}
      </ul>
      <div className="edit">
        <input value={instruction.text} onChange={(e) => setInstruction({ ...instruction, text: e.target.value })} placeholder="Bidding or negotiation instruction" aria-label="Instruction" />
        <input value={instruction.by} onChange={(e) => setInstruction({ ...instruction, by: e.target.value })} placeholder="Given by" aria-label="Instruction given by" />
        <select value={instruction.via} onChange={(e) => setInstruction({ ...instruction, via: e.target.value })} aria-label="Instruction given how">
          <option value="client">Client</option>
          <option value="agent_on_instruction">Agent on the client&apos;s instruction</option>
        </select>
        <button className="button" disabled={!instruction.text.trim() || !instruction.by.trim()} onClick={() => void run(() => api.POST("/api/v1/engagements/{engagement_id}/instructions", { ...path, body: { instruction: instruction.text, given_by: instruction.by, via: instruction.via } }), "Instruction recorded.", () => setInstruction({ ...instruction, text: "" }))}>Record instruction</button>
      </div>

      <h3>Who acts next</h3>
      <ul className="plain">
        {d.who_acts_next.map((a, i) => (
          <li key={i}>
            {a.title} <span className="muted small">· {a.owner}{a.due_on ? ` · due ${a.due_on}` : a.due_text ? ` · ${a.due_text}` : ""}</span>
          </li>
        ))}
        {d.who_acts_next.length === 0 && <li className="muted">No open tasks.</li>}
      </ul>
      {message && <p role="status" className={message.endsWith(".") && !message.toLowerCase().includes("could not") && !message.toLowerCase().includes("required") ? "muted" : "error"}>{message}</p>}
    </section>
  );
}
