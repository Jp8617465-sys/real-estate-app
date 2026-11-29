import { useState } from "react";
import { api } from "../api/client";

const REASONS: [string, string][] = [
  ["finance", "Finance"],
  ["expectations", "Expectations"],
  ["supply", "Supply"],
  ["client_unresponsive", "Client unresponsive"],
  ["other", "Other"],
];

export function PausePanel({ engagementId }: { engagementId: string }) {
  const [reason, setReason] = useState("finance");
  const [note, setNote] = useState("");
  const [paused, setPaused] = useState<string | null>(null);
  const [message, setMessage] = useState("");

  const pause = async () => {
    setMessage("");
    const { data, error } = await api.POST("/api/v1/engagements/{engagement_id}/pause", { params: { path: { engagement_id: engagementId } }, body: { reason, note: note || null } });
    if (error) return setMessage(String((error as { detail?: unknown }).detail ?? "That could not be paused."));
    if (data) setPaused(data.reason);
    setMessage("Paused. It no longer counts as active.");
  };
  const resume = async () => {
    setMessage("");
    const { error } = await api.POST("/api/v1/engagements/{engagement_id}/resume", { params: { path: { engagement_id: engagementId } } });
    if (error) return setMessage(String((error as { detail?: unknown }).detail ?? "That could not be resumed."));
    setPaused(null);
    setMessage("Resumed. It counts as active again.");
  };

  return (
    <section className="panel">
      <h2>Pause</h2>
      <p className="muted small">Pause an engagement that is not being worked right now, with the reason, instead of closing it.</p>
      <div className="edit">
        <select value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Pause reason">
          {REASONS.map(([k, l]) => (
            <option key={k} value={k}>{l}</option>
          ))}
        </select>
        <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)" aria-label="Pause note" />
        <button className="button" onClick={() => void pause()}>Pause engagement</button>
        <button className="button" onClick={() => void resume()}>Resume engagement</button>
      </div>
      {paused && <p className="pill warn">Paused: {paused.replace(/_/g, " ")}</p>}
      {message && <p role="status" className={message.startsWith("Paused") || message.startsWith("Resumed") ? "muted" : "error"}>{message}</p>}
    </section>
  );
}
