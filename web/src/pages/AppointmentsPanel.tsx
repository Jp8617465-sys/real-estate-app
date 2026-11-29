import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { components } from "../api/schema";

type Appointment = components["schemas"]["Appointment"];
type Config = components["schemas"]["AgencyConfig"];

const when = (iso: string) => new Date(iso).toLocaleString("en-AU", { dateStyle: "medium", timeStyle: "short" });
const detailOf = (error: unknown) => {
  const d = (error as { detail?: unknown } | undefined)?.detail;
  return typeof d === "string" ? d : "That could not be saved.";
};

function Row({ a, config, onChanged, say }: { a: Appointment; config: Config; onChanged: () => Promise<void>; say: (m: string) => void }) {
  const [next, setNext] = useState("");
  const outcomes = config.appointment_outcomes.map((o) => o.key).filter((k) => k !== "rescheduled");
  const canReschedule = config.appointment_outcomes.some((o) => o.key === "rescheduled");

  const choose = async (outcome: string) => {
    const { data, error } = await api.PUT("/api/v1/appointments/{appointment_id}/outcome", { params: { path: { appointment_id: a.id } }, body: { outcome } });
    if (error) return say(detailOf(error));
    await onChanged();
    say(data?.handed_off_to ? `Marked ${outcome.replace("_", " ")}. The engagement now belongs to ${data.handed_off_to}.` : `Marked ${outcome.replace("_", " ")}.`);
  };
  const reschedule = async () => {
    const { error } = await api.POST("/api/v1/appointments/{appointment_id}/reschedule", { params: { path: { appointment_id: a.id } }, body: { scheduled_at: new Date(next).toISOString() } });
    if (error) return say(detailOf(error));
    setNext("");
    await onChanged();
    say("Rescheduled.");
  };

  return (
    <li className="milestone">
      <strong>{when(a.scheduled_at)}</strong> <span className={a.outcome ? "pill" : "pill plain"}>{a.status.replace("_", " ")}</span>
      <p className="muted small">
        Booked by {a.booked_by} · host {a.host}
        {a.attendee ? ` · with ${a.attendee}` : ""}
        {a.outcome_changed_at ? ` · outcome set by ${a.outcome_changed_by}` : ""}
      </p>
      <div className="edit">
        {outcomes.map((o) => (
          <button key={o} className="button" disabled={a.outcome === o} onClick={() => void choose(o)} aria-label={`Mark ${o.replace("_", " ")} for ${when(a.scheduled_at)}`}>
            Mark {o.replace("_", " ")}
          </button>
        ))}
        {canReschedule && !a.outcome && (
          <>
            <input type="datetime-local" value={next} onChange={(e) => setNext(e.target.value)} aria-label={`New time for ${when(a.scheduled_at)}`} />
            <button className="button" disabled={!next} onClick={() => void reschedule()}>Reschedule</button>
          </>
        )}
      </div>
    </li>
  );
}

export function AppointmentsPanel({ engagementId, onChanged }: { engagementId: string; onChanged: () => void }) {
  const [items, setItems] = useState<Appointment[]>([]);
  const [config, setConfig] = useState<Config | null>(null);
  const [form, setForm] = useState({ booked_by: "", host: "", attendee: "", at: "" });
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    const [a, c] = await Promise.all([
      api.GET("/api/v1/engagements/{engagement_id}/appointments", { params: { path: { engagement_id: engagementId } } }),
      api.GET("/api/v1/agency/config"),
    ]);
    if (a.data) setItems(a.data);
    if (c.data) setConfig(c.data);
  }, [engagementId]);
  useEffect(() => {
    void load();
  }, [load]);
  const changed = async () => {
    await load();
    onChanged();
  };

  const book = async () => {
    setMessage("");
    const { error } = await api.POST("/api/v1/engagements/{engagement_id}/appointments", {
      params: { path: { engagement_id: engagementId } },
      body: { booked_by: form.booked_by, host: form.host, attendee: form.attendee.trim() || null, scheduled_at: new Date(form.at).toISOString(), kind: "discovery_call" },
    });
    if (error) return setMessage(detailOf(error));
    setForm({ ...form, at: "", attendee: "" });
    await load();
    setMessage("Booked. Booking does not change who owns the engagement.");
  };

  if (!config) return null;
  const hasSetterCloser = config.roles.some((r) => r.key === "setter") && config.roles.some((r) => r.key === "closer");
  return (
    <section className="panel">
      <h2>Appointments</h2>
      <p className="muted">
        {hasSetterCloser
          ? "Booking never changes the owner. Marking an appointment held hands the engagement to its host."
          : "Each appointment records who booked it, who hosts it and whether it was held."}
      </p>
      <ul className="plain">
        {items.map((a) => (
          <Row key={a.id} a={a} config={config} onChanged={changed} say={setMessage} />
        ))}
        {items.length === 0 && <li className="muted">No appointments yet.</li>}
      </ul>
      <div className="edit">
        <input value={form.booked_by} onChange={(e) => setForm({ ...form, booked_by: e.target.value })} placeholder="Booked by" aria-label="Booked by" />
        <input value={form.host} onChange={(e) => setForm({ ...form, host: e.target.value })} placeholder="Host" aria-label="Host" />
        <input value={form.attendee} onChange={(e) => setForm({ ...form, attendee: e.target.value })} placeholder="Attendee (optional)" aria-label="Attendee" />
        <input type="datetime-local" value={form.at} onChange={(e) => setForm({ ...form, at: e.target.value })} aria-label="Appointment time" />
        <button className="button primary" disabled={!form.booked_by.trim() || !form.host.trim() || !form.at} onClick={() => void book()}>Book appointment</button>
      </div>
      {message && <p role="status" className={message.startsWith("Booked") || message.startsWith("Marked") || message.startsWith("Rescheduled") ? "muted" : "error"}>{message}</p>}
    </section>
  );
}
