import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { components } from "../api/schema";

type Report = components["schemas"]["CreditReport"];

const day = (d: Date) => d.toISOString().slice(0, 10);
const when = (iso: string) => new Date(iso).toLocaleString("en-AU", { dateStyle: "medium", timeStyle: "short" });

export function CreditPage() {
  const today = new Date();
  const [start, setStart] = useState(day(new Date(today.getTime() - 30 * 86400000)));
  const [end, setEnd] = useState(day(today));
  const [report, setReport] = useState<Report | null>(null);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    const { data, error } = await api.GET("/api/v1/credits", { params: { query: { from: start, to: end } } });
    if (error) {
      const d = (error as { detail?: unknown }).detail;
      setMessage(typeof d === "string" ? d : "That period could not be read.");
      return;
    }
    if (data) setReport(data);
  }, [start, end]);
  useEffect(() => {
    void load();
  }, [load]);

  const reverse = async (id: string) => {
    setMessage("");
    const { error } = await api.POST("/api/v1/credits/{credit_id}/reverse", { params: { path: { credit_id: id } }, body: { reason: reasons[id] ?? "" } });
    if (error) {
      const d = (error as { detail?: unknown }).detail;
      setMessage(typeof d === "string" ? d : "A reversal needs a reason.");
      return;
    }
    await load();
    setMessage("Reversed. The original stays in the list.");
  };

  return (
    <>
      <h1>Credit</h1>
      <p className="muted">Who qualified, booked and held appointments, kept apart from who owns each engagement. This is a list for review, not a payment calculation. Entries are never edited; a mistake is reversed with a reason.</p>
      <div className="edit">
        <input type="date" value={start} onChange={(e) => setStart(e.target.value)} aria-label="From" />
        <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} aria-label="To" />
      </div>
      {message && <p role="status" className={message.startsWith("Reversed") ? "muted" : "error"}>{message}</p>}
      {report && (
        <>
          <section className="panel">
            <h2>Held appointments in this period</h2>
            <p className="muted small">{report.definition}</p>
            <ul className="plain">
              {report.eligible_held.map((h) => (
                <li key={h.entry_id} className="milestone">
                  <strong>{h.credited_to}</strong> · <Link to={`/engagements/${h.engagement_id}`}>{h.household_name}</Link> <span className="muted">· appointment {when(h.scheduled_at)}</span>
                </li>
              ))}
              {report.eligible_held.length === 0 && <li className="muted">No held appointments in this period.</li>}
            </ul>
            <h2>Totals by person</h2>
            <ul className="plain">
              {report.totals.map((t) => (
                <li key={t.credited_to}>
                  <strong>{t.credited_to}</strong> <span className="muted">· qualified {t.qualified} · booked {t.booked} · held {t.held}</span>
                </li>
              ))}
              {report.totals.length === 0 && <li className="muted">Nothing credited. Credit is kept only when the agency has a setter role (Settings).</li>}
            </ul>
          </section>
          <section className="panel">
            <h2>Entries</h2>
            <ul className="plain">
              {report.entries.map((e) => (
                <li key={e.id} className="milestone">
                  <strong>{e.is_reversal ? "Reversal of " : ""}{e.kind}</strong> · {e.credited_to}{" "}
                  {e.reversed && <span className="pill bad">reversed</span>} <span className="muted small">{when(e.created_at)}</span>
                  {e.reason && <p className="muted small">Reason: {e.reason}</p>}
                  {!e.is_reversal && !e.reversed && (
                    <div className="edit">
                      <input value={reasons[e.id] ?? ""} onChange={(ev) => setReasons({ ...reasons, [e.id]: ev.target.value })} placeholder="Reason for reversing" aria-label={`Reason to reverse ${e.kind} for ${e.credited_to}`} />
                      <button className="button" onClick={() => void reverse(e.id)}>Reverse</button>
                    </div>
                  )}
                </li>
              ))}
              {report.entries.length === 0 && <li className="muted">No entries.</li>}
            </ul>
          </section>
        </>
      )}
    </>
  );
}
