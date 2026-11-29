import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { components } from "../api/schema";
import { ReadinessTemplate } from "./ReadinessTemplate";
import { BrandsSettings } from "./BrandsSettings";
import { DataPanel } from "./DataPanel";

type Config = components["schemas"]["AgencyConfig"];
type Stage = components["schemas"]["StageSetting"];

export function SettingsPage() {
  const [config, setConfig] = useState<Config | null>(null);
  const [stages, setStages] = useState<Stage[]>([]);
  const [roles, setRoles] = useState<string[]>([]);
  const [outcomes, setOutcomes] = useState<string[]>([]);
  const [message, setMessage] = useState("");
  const [picked, setPicked] = useState("");

  const adopt = (c: Config) => {
    setConfig(c);
    setPicked(c.profile);
    setStages(c.stages.map((s) => ({ key: s.key, label: s.label, enabled: s.enabled })));
    setRoles(c.roles.map((r) => r.key));
    setOutcomes(c.appointment_outcomes.map((o) => o.key));
  };
  const load = useCallback(async () => {
    const { data } = await api.GET("/api/v1/agency/config");
    if (data) adopt(data);
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const fail = (error: unknown) => {
    const detail = (error as { detail?: unknown } | undefined)?.detail;
    setMessage(typeof detail === "string" ? detail : "That could not be saved.");
  };
  const choose = async (profile: string) => {
    setMessage("");
    setPicked(profile);
    const { data, error } = await api.PUT("/api/v1/agency/profile", { body: { profile } });
    if (error) {
      if (config) setPicked(config.profile);
      return fail(error);
    }
    if (data) adopt(data);
    setMessage("Profile applied. Your earlier edits were replaced by its starting settings.");
  };
  const save = async () => {
    setMessage("");
    const { data, error } = await api.PUT("/api/v1/agency/config", { body: { stages, roles, appointment_outcomes: outcomes } });
    if (error) return fail(error);
    if (data) adopt(data);
    setMessage("Saved");
  };
  const toggle = (list: string[], set: (v: string[]) => void, key: string) =>
    set(list.includes(key) ? list.filter((k) => k !== key) : [...list, key]);
  const phase = (key: string) => config?.stages.find((s) => s.key === key)?.group;
  const move = (i: number, by: -1 | 1) => {
    const j = i + by;
    const next = [...stages];
    const a = next[i];
    const b = next[j];
    if (!a || !b || phase(a.key) !== phase(b.key)) return;
    next[i] = b;
    next[j] = a;
    setStages(next);
  };

  if (!config) return null;
  return (
    <>
      <h1>Settings</h1>
      <p className="muted">Start from a profile, then tailor the labels, roles and outcomes your agency uses. The underlying records stay the same for every agency.</p>

      <section className="panel">
        <h2>Profile</h2>
        <div role="radiogroup" aria-label="Profile">
          {config.profiles.map((p) => (
            <label key={p.key} className="choice">
              <input type="radio" name="profile" checked={picked === p.key} onChange={() => void choose(p.key)} aria-label={p.label} />{" "}
              <strong>{p.label}</strong> <span className="muted">{p.description}</span>
            </label>
          ))}
        </div>
        {config.customised && <p className="muted small">Customised from the {config.profile.replace("_", " ")} starting settings. Choosing a profile again resets your edits.</p>}
      </section>

      <section className="panel">
        <h2>Pipeline stages</h2>
        <ul className="plain">
          {stages.map((s, i) => (
            <li key={s.key} className="edit">
              <input type="checkbox" checked={s.enabled} onChange={(e) => setStages(stages.map((x) => (x.key === s.key ? { ...x, enabled: e.target.checked } : x)))} aria-label={`Use ${s.key}`} />
              <input value={s.label} onChange={(e) => setStages(stages.map((x) => (x.key === s.key ? { ...x, label: e.target.value } : x)))} aria-label={`Label for ${s.key}`} />
              <span className="pill plain">{phase(s.key)}</span>
              <button className="button" onClick={() => move(i, -1)} aria-label={`Move ${s.label} up`}>↑</button>
              <button className="button" onClick={() => move(i, 1)} aria-label={`Move ${s.label} down`}>↓</button>
            </li>
          ))}
        </ul>
      </section>

      <section className="panel">
        <h2>Roles</h2>
        {config.available_roles.map((r) => (
          <label key={r.key} className="choice">
            <input type="checkbox" checked={roles.includes(r.key)} disabled={r.key === "agent"} onChange={() => toggle(roles, setRoles, r.key)} aria-label={`Role ${r.label}`} /> {r.label}
          </label>
        ))}
        <h2>Appointment outcomes</h2>
        {config.available_outcomes.map((o) => (
          <label key={o.key} className="choice">
            <input type="checkbox" checked={outcomes.includes(o.key)} disabled={o.key === "held"} onChange={() => toggle(outcomes, setOutcomes, o.key)} aria-label={`Outcome ${o.label}`} /> {o.label}
          </label>
        ))}
      </section>

      <p>
        <button className="button primary" onClick={() => void save()}>Save settings</button>
      </p>
      <BrandsSettings />
      <DataPanel />
      <ReadinessTemplate />
      {message && <p role="status" className={message.startsWith("Saved") || message.startsWith("Profile") ? "muted" : "error"}>{message}</p>}
    </>
  );
}
