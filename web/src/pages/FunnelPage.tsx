import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { components } from "../api/schema";

type Funnel = components["schemas"]["Funnel"];

const day = (d: Date) => d.toISOString().slice(0, 10);
const pct = (r: number | null | undefined) => (r == null ? "" : `${Math.round(r * 100)}% of the step before`);

export function FunnelPage() {
  const today = new Date();
  const [start, setStart] = useState(day(new Date(today.getTime() - 30 * 86400000)));
  const [end, setEnd] = useState(day(today));
  const [source, setSource] = useState("");
  const [stalled, setStalled] = useState("14");
  const [data, setData] = useState<Funnel | null>(null);
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    setMessage("");
    const { data, error } = await api.GET("/api/v1/funnel", { params: { query: { from: start, to: end, source: source.trim() || null, stalled_days: Number(stalled) || 0 } } });
    if (error) {
      const d = (error as { detail?: unknown }).detail;
      setMessage(typeof d === "string" ? d : "That period could not be read.");
      return;
    }
    if (data) setData(data);
  }, [start, end, source, stalled]);
  useEffect(() => {
    void load();
  }, [load]);

  const top = Math.max(1, ...(data?.steps.map((s) => s.count) ?? [1]));
  return (
    <>
      <h1>Conversion</h1>
      <p className="muted">How enquiries became booked, held and signed clients, and what needs a person. Counts are engagements, not revenue or cash.</p>
      <div className="edit">
        <input type="date" value={start} onChange={(e) => setStart(e.target.value)} aria-label="From" />
        <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} aria-label="To" />
        <input value={source} onChange={(e) => setSource(e.target.value)} placeholder="Source (blank for all)" aria-label="Source" />
        <input className="narrow" type="number" min={0} value={stalled} onChange={(e) => setStalled(e.target.value)} aria-label="Days before a held appointment with no signed agreement is flagged" />
      </div>
      {message && <p role="status" className="error">{message}</p>}
      {data && (
        <>
          <section className="panel">
            <h2>Funnel</h2>
            {data.thin && data.thin_note && <p className="pill warn">{data.thin_note}</p>}
            <ul className="plain">
              {data.steps.map((s) => (
                <li key={s.key} className="milestone">
                  <strong>{s.label}</strong> · {s.count} <span className="muted small">{pct(s.rate_from_previous)}</span>
                  <div className="bar" aria-hidden="true"><div style={{ width: `${(s.count / top) * 100}%` }} /></div>
                </li>
              ))}
            </ul>
            <p className="muted small">
              {data.enquiries.received} enquiries received: {data.enquiries.opened} opened an opportunity, {data.enquiries.logged_on_open_engagement} were logged on an open engagement, {data.enquiries.needs_review} need review.
            </p>
            {data.notes.map((n) => (
              <p key={n} className="muted small">{n}</p>
            ))}
          </section>
          <section className="panel">
            <h2>Needs a person</h2>
            <ul className="plain">
              {data.exceptions.map((e, i) => (
                <li key={i} className="milestone">
                  <span className="pill plain">{e.kind.replace(/_/g, " ")}</span>{" "}
                  {e.engagement_id ? <Link to={`/engagements/${e.engagement_id}`}>{e.household_name}</Link> : null} <span className="muted">{e.detail}</span>
                </li>
              ))}
              {data.exceptions.length === 0 && <li className="muted">Nothing needs attention.</li>}
            </ul>
          </section>
        </>
      )}
    </>
  );
}
