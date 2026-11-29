import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { components } from "../api/schema";

type Brand = components["schemas"]["BrandView"];

export function BrandsSettings() {
  const [brands, setBrands] = useState<Brand[]>([]);
  const [form, setForm] = useState({ key: "", name: "", members: "" });
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    const { data } = await api.GET("/api/v1/agency/brands");
    if (data) setBrands(data);
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const fail = (error: unknown) => {
    const d = (error as { detail?: unknown } | undefined)?.detail;
    setMessage(typeof d === "string" ? d : "That could not be saved.");
  };
  const add = async () => {
    setMessage("");
    const members = form.members.split(",").map((m) => m.trim()).filter(Boolean);
    const { error } = await api.POST("/api/v1/agency/brands", { body: { key: form.key.trim(), name: form.name, members } });
    if (error) return fail(error);
    setForm({ key: "", name: "", members: "" });
    await load();
    setMessage("Brand added.");
  };
  const toggle = async (b: Brand) => {
    setMessage("");
    const { error } = await api.PUT("/api/v1/agency/brands/{key}", { params: { path: { key: b.key } }, body: { name: b.name, members: b.members, active: !b.active } });
    if (error) return fail(error);
    await load();
    setMessage(b.active ? "Brand switched off. It takes no new enquiries." : "Brand switched on.");
  };

  return (
    <section className="panel">
      <h2>Brands and teams</h2>
      <p className="muted small">Run more than one brand in the same agency. An enquiry that names a brand lands in it; boards and reports can be filtered by brand. A brand can be switched off but not removed.</p>
      <ul className="plain">
        {brands.map((b) => (
          <li key={b.key} className="edit">
            <strong>{b.name}</strong> <span className="muted small">({b.key}) · team: {b.members.join(", ") || "none"}</span> {!b.active && <span className="pill bad">off</span>}
            <button className="button" onClick={() => void toggle(b)} aria-label={`${b.active ? "Switch off" : "Switch on"} ${b.name}`}>{b.active ? "Switch off" : "Switch on"}</button>
          </li>
        ))}
        {brands.length === 0 && <li className="muted">No brands. The agency works as one.</li>}
      </ul>
      <div className="edit">
        <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Brand name" aria-label="Brand name" />
        <input value={form.key} onChange={(e) => setForm({ ...form, key: e.target.value })} placeholder="Key (for example main_brand)" aria-label="Brand key" />
        <input value={form.members} onChange={(e) => setForm({ ...form, members: e.target.value })} placeholder="Team (comma separated)" aria-label="Brand team" />
        <button className="button primary" disabled={!form.name.trim() || !form.key.trim()} onClick={() => void add()}>Add brand</button>
      </div>
      {message && <p role="status" className={message.startsWith("Brand") ? "muted" : "error"}>{message}</p>}
    </section>
  );
}
