import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { components } from "../api/schema";

type Item = components["schemas"]["TemplateView"];

export function ReadinessTemplate() {
  const [items, setItems] = useState<Item[]>([]);
  const [custom, setCustom] = useState("");
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    const { data } = await api.GET("/api/v1/agency/readiness-template");
    if (data) setItems(data);
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const save = async (next: Item[]) => {
    setMessage("");
    const { data, error } = await api.PUT("/api/v1/agency/readiness-template", { body: { items: next.map((i) => ({ key: i.key, label: i.label, enabled: i.enabled })) } });
    if (error) {
      const d = (error as { detail?: unknown }).detail;
      return setMessage(typeof d === "string" ? d : "That could not be saved.");
    }
    if (data) setItems(data);
    setMessage("Checklist saved.");
  };
  const addCustom = async () => {
    const slug = custom.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 40);
    if (!slug) return;
    await save([...items, { key: `custom:${slug}`, label: custom.trim(), enabled: true, default: false }]);
    setCustom("");
  };

  return (
    <section className="panel">
      <h2>Readiness checklist</h2>
      <p className="muted small">What should be recorded before and while you act for a buyer. Requirements differ by state, so tailor it with your adviser. A coordination record, not advice.</p>
      <ul className="plain">
        {items.map((i, n) => (
          <li key={i.key} className="edit">
            <input type="checkbox" checked={i.enabled} onChange={(e) => setItems(items.map((x, m) => (m === n ? { ...x, enabled: e.target.checked } : x)))} aria-label={`Use checklist item ${i.key}`} />
            <input value={i.label} onChange={(e) => setItems(items.map((x, m) => (m === n ? { ...x, label: e.target.value } : x)))} aria-label={`Label for checklist item ${i.key}`} />
          </li>
        ))}
      </ul>
      <div className="edit">
        <input value={custom} onChange={(e) => setCustom(e.target.value)} placeholder="Add your own item" aria-label="New checklist item" />
        <button className="button" disabled={!custom.trim()} onClick={() => void addCustom()}>Add item</button>
        <button className="button primary" onClick={() => void save(items)}>Save checklist</button>
      </div>
      {message && <p role="status" className={message.endsWith("saved.") ? "muted" : "error"}>{message}</p>}
    </section>
  );
}
