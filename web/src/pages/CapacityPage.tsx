import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { components } from "../api/schema";

type Capacity = components["schemas"]["Capacity"];

export function CapacityPage() {
  const [maxActive, setMaxActive] = useState("");
  const [staleDays, setStaleDays] = useState("");
  const [data, setData] = useState<Capacity | null>(null);
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    setMessage("");
    const query: { max_active?: number; stale_days?: number } = {};
    if (maxActive.trim()) query.max_active = Number(maxActive);
    if (staleDays.trim()) query.stale_days = Number(staleDays);
    const { data, error } = await api.GET("/api/v1/capacity", { params: { query } });
    if (error) return setMessage("Thresholds must be whole numbers: at least 1 active, and 0 or more days.");
    if (data) setData(data);
  }, [maxActive, staleDays]);
  useEffect(() => {
    void load();
  }, [load]);

  return (
    <>
      <h1>Capacity</h1>
      <p className="muted">Who is carrying how much, who has not heard from the agency lately, and what is paused and why. You set the thresholds; nothing is flagged until you do.</p>
      <div className="edit">
        <input className="narrow" type="number" min={1} value={maxActive} onChange={(e) => setMaxActive(e.target.value)} placeholder="Max active per adviser" aria-label="Maximum active engagements per adviser" />
        <input className="narrow" type="number" min={0} value={staleDays} onChange={(e) => setStaleDays(e.target.value)} placeholder="Days without an update" aria-label="Days without an update before an engagement is listed" />
      </div>
      {message && <p role="status" className="error">{message}</p>}
      {data && (
        <>
          <section className="panel">
            <h2>Advisers</h2>
            <ul className="plain">
              {data.advisers.map((a) => (
                <li key={a.owner}>
                  <strong>{a.owner}</strong> <span className="muted">· {a.active} active · {a.paused} paused</span> {a.over_threshold && <span className="pill warn">over your threshold</span>}
                </li>
              ))}
              {data.advisers.length === 0 && <li className="muted">No open engagements.</li>}
            </ul>
            <p className="muted small">
              Agreement to settlement: {data.agreement_to_settlement.mean_days ?? "not enough data"} days on average across {data.agreement_to_settlement.n} engagement(s){data.agreement_to_settlement.thin ? " (thin: fewer than 5)" : ""}.
            </p>
          </section>
          {staleDays.trim() && (
            <section className="panel">
              <h2>No recent update</h2>
              <ul className="plain">
                {data.stale.map((s) => (
                  <li key={s.engagement_id}>
                    <Link to={`/engagements/${s.engagement_id}`}>{s.household_name}</Link> <span className="muted">· {s.owner} · {s.detail}</span>
                  </li>
                ))}
                {data.stale.length === 0 && <li className="muted">Every active engagement has had an update within {staleDays} days.</li>}
              </ul>
            </section>
          )}
          <section className="panel">
            <h2>Paused</h2>
            <ul className="plain">
              {data.paused.map((p) => (
                <li key={p.engagement_id}>
                  <Link to={`/engagements/${p.engagement_id}`}>{p.household_name}</Link>{" "}
                  <span className="muted">· {p.owner} · {p.reason.replace(/_/g, " ")} · paused {p.paused_days} day(s){p.note ? ` · ${p.note}` : ""}</span>
                </li>
              ))}
              {data.paused.length === 0 && <li className="muted">Nothing is paused.</li>}
            </ul>
          </section>
          {data.definitions.map((d) => (
            <p key={d} className="muted small">{d}</p>
          ))}
        </>
      )}
    </>
  );
}
