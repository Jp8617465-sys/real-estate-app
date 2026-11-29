import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { components } from "../api/schema";

type Milestones = components["schemas"]["Milestones"];
type Milestone = components["schemas"]["MilestoneView"];

const money = (v: number) => `$${v.toLocaleString("en-AU")}`;

function Row({ m, engagementId, onSaved }: { m: Milestone; engagementId: string; onSaved: () => Promise<void> }) {
  const [on, setOn] = useState(m.occurred_on ?? "");
  const [value, setValue] = useState(m.value_aud == null ? "" : String(m.value_aud));
  const [source, setSource] = useState(m.source ?? "");
  const [message, setMessage] = useState("");
  useEffect(() => {
    setOn(m.occurred_on ?? "");
    setValue(m.value_aud == null ? "" : String(m.value_aud));
    setSource(m.source ?? "");
  }, [m.occurred_on, m.value_aud, m.source]);

  const save = async () => {
    setMessage("");
    const { error } = await api.PUT("/api/v1/engagements/{engagement_id}/milestones/{kind}", {
      params: { path: { engagement_id: engagementId, kind: m.kind } },
      body: { occurred_on: on, value_aud: value === "" ? null : Number(value), source: source.trim() || null },
    });
    if (error) {
      const detail = (error as { detail?: unknown }).detail;
      setMessage(typeof detail === "string" ? detail : "That could not be saved.");
      return;
    }
    await onSaved();
    setMessage("Saved");
  };

  return (
    <li className="milestone">
      <strong>{m.label}</strong>{" "}
      {m.occurred_on ? (
        <span className="muted">
          {m.occurred_on}
          {m.value_aud != null && ` · ${money(m.value_aud)}`} · {m.source}
        </span>
      ) : (
        <span className="muted">not recorded</span>
      )}
      <div className="edit">
        <input type="date" value={on} onChange={(e) => setOn(e.target.value)} aria-label={`${m.label} date`} />
        <input className="narrow" type="number" min={0} value={value} onChange={(e) => setValue(e.target.value)} placeholder="Value (AUD)" aria-label={`${m.label} value`} />
        <input value={source} onChange={(e) => setSource(e.target.value)} placeholder="Source (for example bank statement)" aria-label={`${m.label} source`} />
        <button className="button" disabled={!on} onClick={() => void save()}>Save {m.label.toLowerCase()}</button>
      </div>
      {m.history.length > 0 && (
        <p className="muted small">
          Earlier: {m.history.map((h) => `${h.occurred_on}${h.value_aud != null ? ` (${money(h.value_aud)})` : ""}`).join(", ")}
        </p>
      )}
      {message && <p role="status" className={message === "Saved" ? "muted" : "error"}>{message}</p>}
    </li>
  );
}

export function MilestonesPanel({ engagementId }: { engagementId: string }) {
  const [data, setData] = useState<Milestones | null>(null);
  const load = useCallback(async () => {
    const { data } = await api.GET("/api/v1/engagements/{engagement_id}/milestones", { params: { path: { engagement_id: engagementId } } });
    if (data) setData(data);
  }, [engagementId]);
  useEffect(() => {
    void load();
  }, [load]);
  if (!data) return null;
  const d = data.id_check_deadline;
  return (
    <section className="panel">
      <h2>Milestones</h2>
      <p className="muted">Each milestone keeps its own date, value and source. A retainer is not settlement or closed revenue.</p>
      <div className="deadline" role="region" aria-label="ID-check deadline">
        {d.date ? (
          <>
            <strong>ID-check deadline: {d.date}</strong> <span className="pill">computed</span>
            <p className="muted small">{d.rule}. {d.note}</p>
          </>
        ) : (
          <p className="muted">No ID-check deadline yet. {d.reason}</p>
        )}
      </div>
      <ul className="plain">
        {data.milestones.map((m) => (
          <Row key={m.kind} m={m} engagementId={engagementId} onSaved={load} />
        ))}
      </ul>
    </section>
  );
}
