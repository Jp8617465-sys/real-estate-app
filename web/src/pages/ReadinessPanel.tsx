import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { components } from "../api/schema";

type Readiness = components["schemas"]["Readiness"];
type Item = components["schemas"]["ItemView"];

const detailOf = (error: unknown) => {
  const d = (error as { detail?: unknown } | undefined)?.detail;
  return typeof d === "string" ? d : "That could not be saved.";
};

function Row({ item, engagementId, onSaved, say }: { item: Item; engagementId: string; onSaved: () => Promise<void>; say: (m: string) => void }) {
  const [status, setStatus] = useState(item.status);
  const [evidence, setEvidence] = useState(item.evidence_ref ?? "");
  const [reviewer, setReviewer] = useState(item.reviewer ?? "");
  const [note, setNote] = useState(item.note ?? "");
  useEffect(() => {
    setStatus(item.status);
    setEvidence(item.evidence_ref ?? "");
    setReviewer(item.reviewer ?? "");
    setNote(item.note ?? "");
  }, [item.status, item.evidence_ref, item.reviewer, item.note]);

  const save = async () => {
    const { error } = await api.PUT("/api/v1/engagements/{engagement_id}/readiness/{key}", {
      params: { path: { engagement_id: engagementId, key: item.key } },
      body: { status, evidence_ref: evidence || null, reviewer: reviewer || null, note: note || null },
    });
    if (error) return say(detailOf(error));
    await onSaved();
    say(`${item.label} saved.`);
  };

  return (
    <li className="milestone">
      <strong>{item.label}</strong>{" "}
      <span className={item.status === "not_done" ? "pill warn" : "pill plain"}>{item.status.replace("_", " ")}</span>
      {item.updated_at && <span className="muted small"> · {item.updated_by}</span>}
      <div className="edit">
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label={`Status of ${item.label}`}>
          <option value="not_done">Not done</option>
          <option value="done">Done</option>
          <option value="not_applicable">Not applicable</option>
        </select>
        <input value={evidence} onChange={(e) => setEvidence(e.target.value)} placeholder="Evidence reference (a note or link, not the document)" aria-label={`Evidence for ${item.label}`} />
        {item.sensitive && (
          <>
            <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} placeholder="Reviewer" aria-label={`Reviewer for ${item.label}`} />
            <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="What is outstanding (kept private)" aria-label={`Private note for ${item.label}`} />
          </>
        )}
        <button className="button" onClick={() => void save()} aria-label={`Save ${item.label}`}>Save</button>
      </div>
    </li>
  );
}

export function ReadinessPanel({ engagementId }: { engagementId: string }) {
  const [r, setR] = useState<Readiness | null>(null);
  const [benefit, setBenefit] = useState({ provider: "", benefit: "", disclosed: false, acknowledged: false, free: true });
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    const { data } = await api.GET("/api/v1/engagements/{engagement_id}/readiness", { params: { path: { engagement_id: engagementId } } });
    if (data) setR(data);
  }, [engagementId]);
  useEffect(() => {
    void load();
  }, [load]);

  const addBenefit = async () => {
    setMessage("");
    const { error } = await api.POST("/api/v1/engagements/{engagement_id}/benefits", {
      params: { path: { engagement_id: engagementId } },
      body: { provider: benefit.provider, benefit: benefit.benefit, disclosed: benefit.disclosed, acknowledged: benefit.acknowledged, client_chose_freely: benefit.free },
    });
    if (error) return setMessage(detailOf(error));
    setBenefit({ provider: "", benefit: "", disclosed: false, acknowledged: false, free: true });
    await load();
    setMessage("Benefit recorded.");
  };

  if (!r) return null;
  const d = r.id_check_deadline;
  return (
    <section className="panel">
      <h2>Readiness</h2>
      <p className="muted small">{r.note}</p>
      {r.not_ready_flag ? <p className="pill warn">{r.not_ready_flag}</p> : r.ready ? <p className="muted">Everything on the checklist is recorded.</p> : <p className="muted">Some items are not yet recorded.</p>}
      {d.date && <p className="muted small">ID-check date computed from exchange and settlement: {d.date}.</p>}
      <ul className="plain">
        {r.items.map((i) => (
          <Row key={i.key} item={i} engagementId={engagementId} onSaved={load} say={setMessage} />
        ))}
      </ul>
      <h3>Third-party benefits</h3>
      <ul className="plain">
        {r.benefits.map((b) => (
          <li key={b.id}>
            {b.provider}: {b.benefit}{" "}
            <span className="muted small">
              · {b.disclosed ? "disclosed" : "not disclosed"} · {b.acknowledged ? "acknowledged" : "not acknowledged"} · client {b.client_chose_freely ? "chose freely" : "did not choose freely"}
            </span>
          </li>
        ))}
        {r.benefits.length === 0 && <li className="muted">No third-party benefits recorded.</li>}
      </ul>
      {r.benefits_needing_attention > 0 && <p className="pill warn">{r.benefits_needing_attention} benefit(s) not yet disclosed and acknowledged.</p>}
      <div className="edit">
        <input value={benefit.provider} onChange={(e) => setBenefit({ ...benefit, provider: e.target.value })} placeholder="Provider" aria-label="Benefit provider" />
        <input value={benefit.benefit} onChange={(e) => setBenefit({ ...benefit, benefit: e.target.value })} placeholder="Benefit" aria-label="Benefit" />
        <label><input type="checkbox" checked={benefit.disclosed} onChange={(e) => setBenefit({ ...benefit, disclosed: e.target.checked })} aria-label="Benefit disclosed" /> Disclosed</label>
        <label><input type="checkbox" checked={benefit.acknowledged} onChange={(e) => setBenefit({ ...benefit, acknowledged: e.target.checked })} aria-label="Benefit acknowledged" /> Acknowledged</label>
        <label><input type="checkbox" checked={benefit.free} onChange={(e) => setBenefit({ ...benefit, free: e.target.checked })} aria-label="Client chose freely" /> Client chose freely</label>
        <button className="button" disabled={!benefit.provider.trim() || !benefit.benefit.trim()} onClick={() => void addBenefit()}>Record benefit</button>
      </div>
      {message && <p role="status" className={message.endsWith("saved.") || message.endsWith("recorded.") ? "muted" : "error"}>{message}</p>}
    </section>
  );
}
