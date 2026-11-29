import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { components } from "../api/schema";

type Today = components["schemas"]["Today"];

const when = (iso: string) => new Date(iso).toLocaleString("en-AU", { dateStyle: "medium", timeStyle: "short" });

export function TodayPage() {
  const [data, setData] = useState<Today | null>(null);
  const [stale, setStale] = useState("");
  const [stalled, setStalled] = useState("14");

  const load = useCallback(async () => {
    const query: { stale_days?: number; stalled_days?: number } = { stalled_days: Number(stalled) || 0 };
    if (stale.trim()) query.stale_days = Number(stale);
    const { data } = await api.GET("/api/v1/today", { params: { query } });
    if (data) setData(data);
  }, [stale, stalled]);
  useEffect(() => {
    void load();
  }, [load]);

  return (
    <>
      <div className="eyebrow">Today</div>
      <h1>{data ? data.message : "Today"}</h1>
      <p className="muted">What needs a person across enquiries, appointments, delivery and readiness. Fix the cause and the item leaves the list. Nothing here is advice.</p>
      <div className="edit">
        <input className="narrow" type="number" min={0} value={stalled} onChange={(e) => setStalled(e.target.value)} aria-label="Days before a held appointment with no signed agreement is listed" />
        <input className="narrow" type="number" min={0} value={stale} onChange={(e) => setStale(e.target.value)} placeholder="Days without an update" aria-label="Days without an update before an engagement is listed" />
      </div>
      {data && data.coming_up.length > 0 && (
        <section className="panel">
          <h2>Coming up</h2>
          <ul className="plain">
            {data.coming_up.map((c) => (
              <li key={c.appointment_id}>
                <strong>{when(c.scheduled_at)}</strong> · <Link to={`/engagements/${c.engagement_id}`}>{c.household_name}</Link> <span className="muted">· host {c.host}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {data?.groups.map((g) => (
        <section className="panel" key={g.key} aria-label={g.title}>
          <h2>
            {g.title} <span className={g.informational ? "pill" : "pill warn"}>{g.count}</span>
          </h2>
          <ul className="plain">
            {g.items.map((i, n) => (
              <li key={n} className="milestone">
                {i.engagement_id ? <Link to={`/engagements/${i.engagement_id}`}><strong>{i.household_name ?? i.title}</strong></Link> : <strong>{i.title}</strong>}{" "}
                {i.overdue && <span className="pill bad">overdue</span>}
                <p className="muted small">{i.engagement_id && i.title !== i.household_name ? `${i.title} · ` : ""}{i.detail}</p>
                {g.key === "enquiry_needs_review" && <Link to="/enquiries">Review in Enquiries</Link>}
              </li>
            ))}
          </ul>
        </section>
      ))}
      {data && data.groups.length === 0 && <p className="muted">All clear. Nothing is waiting on a person.</p>}
    </>
  );
}
