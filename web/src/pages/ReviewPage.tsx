import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { components } from "../api/schema";
import { when } from "../format";

type Note = components["schemas"]["FeedbackView"];

const SLICES: { n: number; title: string; where: string; to: string; try: string }[] = [
  { n: 87, title: "Milestones and the ID-check date", where: "Any engagement", to: "/engagements", try: "Enter exchange and settlement dates; the computed ID-check date appears. A retainer never counts as settlement." },
  { n: 88, title: "Agency configuration and profiles", where: "Settings", to: "/settings", try: "Switch profile and watch the setter and closer roles come and go. Rename a stage; switch off one nobody is in." },
  { n: 89, title: "Appointments and the held handoff", where: "Engagement", to: "/engagements", try: "Book an appointment (the owner does not change), then mark it held (the engagement goes to the host)." },
  { n: 91, title: "Enquiry intake", where: "Enquiries", to: "/enquiries", try: "Log the same person twice; log one without contact details, then complete or dismiss it." },
  { n: 90, title: "Credit ledger", where: "Credit", to: "/credit", try: "Credit stays with the setter after the handoff. Reverse an entry with a reason." },
  { n: 95, title: "Conversion funnel", where: "Conversion", to: "/funnel", try: "Filter by source; see what needs a person." },
  { n: 93, title: "Delivery clarity", where: "Engagement", to: "/engagements", try: "Name a delivery owner, track specialist checks, approve brief changes, record an instruction." },
  { n: 97, title: "Readiness checklist", where: "Engagement and Settings", to: "/engagements", try: "Move an engagement into a search; see what is not recorded. Edit the checklist in Settings." },
  { n: 98, title: "Capacity and paused engagements", where: "Capacity", to: "/capacity", try: "Set a threshold; pause an engagement with a reason." },
  { n: 92, title: "Brands and teams", where: "Settings and Pipeline", to: "/settings", try: "Add a brand; log an enquiry naming it; filter the pipeline by brand." },
];

export function ReviewPage() {
  const [notes, setNotes] = useState<Note[]>([]);
  const [who, setWho] = useState("");
  const [text, setText] = useState<Record<number, string>>({});
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    const { data } = await api.GET("/api/v1/feedback", { params: { query: { limit: 200 } } });
    if (data) setNotes(data);
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const latest = (n: number) => notes.find((x) => x.area === `accept:#${n}`);
  const record = async (n: number, verdict: "Accepted" | "Needs change") => {
    setMessage("");
    const note = `${verdict}${text[n]?.trim() ? `: ${text[n].trim()}` : ""}`;
    const { error } = await api.POST("/api/v1/feedback", { body: { author: who, area: `accept:#${n}`, note } });
    if (error) return setMessage("That could not be saved.");
    await load();
    setMessage(`#${n} marked ${verdict.toLowerCase()}.`);
  };
  const done = SLICES.filter((s) => latest(s.n)?.note.startsWith("Accepted")).length;

  return (
    <>
      <div className="eyebrow">Trial</div>
      <h1>Review the ten slices</h1>
      <p className="muted">Try each one with the synthetic data, then mark it Accepted or Needs change. Nothing is accepted until you say so here. {done} of {SLICES.length} accepted.</p>
      <div className="edit">
        <input value={who} onChange={(e) => setWho(e.target.value)} placeholder="Your name" aria-label="Your name" />
      </div>
      {message && <p role="status" className="muted">{message}</p>}
      {SLICES.map((s) => {
        const state = latest(s.n);
        return (
          <section className="panel" key={s.n} aria-label={`Slice ${s.n}`}>
            <h2>
              {s.title} <span className="muted small">#{s.n}</span>{" "}
              {state && <span className={state.note.startsWith("Accepted") ? "pill" : "pill warn"}>{state.note.startsWith("Accepted") ? "accepted" : "needs change"}</span>}
            </h2>
            <p className="muted small">{s.where} · <Link to={s.to}>Open</Link></p>
            <p>{s.try}</p>
            {state && <p className="muted small">{state.note} · {state.author || "Anonymous"} · {when(state.created_at)}</p>}
            <div className="edit">
              <input value={text[s.n] ?? ""} onChange={(e) => setText({ ...text, [s.n]: e.target.value })} placeholder="Note (optional)" aria-label={`Note for slice ${s.n}`} />
              <button className="button primary" disabled={!who.trim()} onClick={() => void record(s.n, "Accepted")} aria-label={`Accept slice ${s.n}`}>Accept</button>
              <button className="button" disabled={!who.trim()} onClick={() => void record(s.n, "Needs change")} aria-label={`Slice ${s.n} needs change`}>Needs change</button>
            </div>
          </section>
        );
      })}
    </>
  );
}
