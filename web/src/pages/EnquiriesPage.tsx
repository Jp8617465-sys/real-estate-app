import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { components } from "../api/schema";

type Enquiry = components["schemas"]["EnquiryView"];

const OUTCOME_LABEL: Record<string, string> = {
  opportunity_opened: "Opportunity opened",
  logged_on_open_engagement: "Logged on open engagement",
  needs_review: "Needs review",
};
const when = (iso: string) => new Date(iso).toLocaleString("en-AU", { dateStyle: "medium", timeStyle: "short" });

export function EnquiriesPage() {
  const [items, setItems] = useState<Enquiry[]>([]);
  const [filter, setFilter] = useState("");
  const [form, setForm] = useState({ source: "", brand: "", name: "", email: "", mobile: "", message: "" });
  const [message, setMessage] = useState("");
  const [fix, setFix] = useState<Record<string, { name: string; email: string; mobile: string; reason: string }>>({});

  const load = useCallback(async () => {
    const { data } = await api.GET("/api/v1/enquiries", { params: { query: filter ? { outcome: filter } : {} } });
    if (data) setItems(data);
  }, [filter]);
  useEffect(() => {
    void load();
  }, [load]);

  const send = async () => {
    setMessage("");
    const clean = (v: string) => v.trim() || null;
    const { data, error } = await api.POST("/api/v1/enquiries", {
      body: { source: form.source, brand: clean(form.brand), name: clean(form.name), email: clean(form.email), mobile: clean(form.mobile), message: clean(form.message) },
    });
    if (error) {
      const d = (error as { detail?: unknown }).detail;
      return setMessage(typeof d === "string" ? d : "Say where the enquiry came from.");
    }
    setForm({ ...form, name: "", email: "", mobile: "", message: "" });
    await load();
    setMessage(data ? data.reason : "Received.");
  };

  const fixOf = (id: string) => fix[id] ?? { name: "", email: "", mobile: "", reason: "" };
  const setFixOf = (id: string, patch: Partial<{ name: string; email: string; mobile: string; reason: string }>) => setFix({ ...fix, [id]: { ...fixOf(id), ...patch } });
  const resolve = async (id: string, dismiss: boolean) => {
    setMessage("");
    const f = fixOf(id);
    const clean = (v: string) => v.trim() || null;
    const { data, error } = await api.POST("/api/v1/enquiries/{enquiry_id}/resolve", {
      params: { path: { enquiry_id: id } },
      body: dismiss ? { dismiss: true, reason: clean(f.reason) } : { dismiss: false, name: clean(f.name), email: clean(f.email), mobile: clean(f.mobile) },
    });
    if (error) {
      const d = (error as { detail?: unknown }).detail;
      return setMessage(typeof d === "string" ? d : "That could not be saved.");
    }
    await load();
    setMessage(dismiss ? "Dismissed." : data ? data.reason : "Completed.");
  };

  return (
    <>
      <h1>Enquiries</h1>
      <p className="muted">Enquiries arrive from a website, a phone note or a CRM. Each keeps its source and brand, opens an opportunity or is logged on the client&apos;s open engagement, and never overwrites a record. The CRM feed here is a synthetic sample, not a live connection.</p>

      <section className="panel">
        <h2>Log an enquiry</h2>
        <div className="edit">
          <input value={form.source} onChange={(e) => setForm({ ...form, source: e.target.value })} placeholder="Source (for example website form)" aria-label="Source" />
          <input value={form.brand} onChange={(e) => setForm({ ...form, brand: e.target.value })} placeholder="Brand (optional)" aria-label="Brand" />
          <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Name" aria-label="Name" />
          <input value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} placeholder="Email" aria-label="Email" />
          <input value={form.mobile} onChange={(e) => setForm({ ...form, mobile: e.target.value })} placeholder="Mobile" aria-label="Mobile" />
          <input value={form.message} onChange={(e) => setForm({ ...form, message: e.target.value })} placeholder="Message (optional)" aria-label="Message" />
          <button className="button primary" disabled={!form.source.trim()} onClick={() => void send()}>Log enquiry</button>
        </div>
        {message && <p role="status" className={message.toLowerCase().includes("missing") || message.toLowerCase().includes("say why") || message.toLowerCase().includes("give the") ? "error" : "muted"}>{message}</p>}
      </section>

      <section className="panel">
        <h2>Received</h2>
        <div className="edit">
          <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Show">
            <option value="">All enquiries</option>
            <option value="needs_review">Needs review</option>
            <option value="opportunity_opened">Opportunity opened</option>
            <option value="logged_on_open_engagement">Logged on open engagement</option>
          </select>
        </div>
        <ul className="plain">
          {items.map((e) => (
            <li key={e.id} className="milestone">
              <strong>{e.name ?? "No name given"}</strong> <span className={e.outcome === "needs_review" && !e.resolved_at ? "pill warn" : "pill plain"}>{e.resolved_at ? "Resolved" : OUTCOME_LABEL[e.outcome] ?? e.outcome}</span>
              <p className="muted small">
                {when(e.received_at)} · {e.source}
                {e.brand ? ` · ${e.brand}` : ""}
                {e.email ? ` · ${e.email}` : ""}
                {e.mobile ? ` · ${e.mobile}` : ""}
                {e.engagement_id && <> · <Link to={`/engagements/${e.engagement_id}`}>Open engagement</Link></>}
              </p>
              <p className="muted small">{e.reason}</p>
              {e.resolution && <p className="muted small">{e.resolution}</p>}
              {e.outcome === "needs_review" && !e.resolved_at && (
                <div className="edit">
                  <input value={fixOf(e.id).name} onChange={(ev) => setFixOf(e.id, { name: ev.target.value })} placeholder="Name" aria-label={`Name for ${e.name ?? "enquiry"} ${e.id.slice(0, 4)}`} />
                  <input value={fixOf(e.id).email} onChange={(ev) => setFixOf(e.id, { email: ev.target.value })} placeholder="Email" aria-label={`Email for ${e.name ?? "enquiry"} ${e.id.slice(0, 4)}`} />
                  <input value={fixOf(e.id).mobile} onChange={(ev) => setFixOf(e.id, { mobile: ev.target.value })} placeholder="Mobile" aria-label={`Mobile for ${e.name ?? "enquiry"} ${e.id.slice(0, 4)}`} />
                  <button className="button" onClick={() => void resolve(e.id, false)} aria-label={`Complete ${e.name ?? "enquiry"} ${e.id.slice(0, 4)}`}>Complete</button>
                  <input value={fixOf(e.id).reason} onChange={(ev) => setFixOf(e.id, { reason: ev.target.value })} placeholder="Reason to dismiss" aria-label={`Dismiss reason for ${e.name ?? "enquiry"} ${e.id.slice(0, 4)}`} />
                  <button className="button" onClick={() => void resolve(e.id, true)} aria-label={`Dismiss ${e.name ?? "enquiry"} ${e.id.slice(0, 4)}`}>Dismiss</button>
                </div>
              )}
            </li>
          ))}
          {items.length === 0 && <li className="muted">No enquiries.</li>}
        </ul>
      </section>
    </>
  );
}
