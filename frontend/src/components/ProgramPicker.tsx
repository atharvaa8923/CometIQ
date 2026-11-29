import { Search } from "lucide-react";
import { useId, useMemo, useState } from "react";

export interface ProgramOption { id: string; name: string; type: string; concentrations: { id: string; name: string }[] }

// Degree programs first: most students look for a master's degree, not one of the many certificates.
const GROUPS: [string, string][] = [["MS", "Master's degrees"], ["MBA", "MBA"], ["Executive MS", "Executive master's"],
  ["Double Degree", "Double degrees"], ["Certificate", "Certificates"]];

/** Searchable, grouped program dropdown. Typing filters the list (e.g. "analytics", "finance"). */
export function ProgramPicker({ programs, value, onChange, label = "Program", required }: {
  programs: ProgramOption[] | null | undefined; value: string; onChange: (id: string) => void; label?: string; required?: boolean;
}) {
  const id = useId();
  const [q, setQ] = useState("");
  const groups = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    const match = (p: ProgramOption) => !words.length || words.every((w) => `${p.name} ${p.type}`.toLowerCase().includes(w));
    const known = new Set(GROUPS.map(([t]) => t));
    const all: [string, string][] = [...GROUPS, ...[...new Set((programs ?? []).map((p) => p.type))].filter((t) => !known.has(t)).map((t) => [t, t] as [string, string])];
    return all.map(([type, title]) => ({ title, items: (programs ?? []).filter((p) => p.type === type && (match(p) || p.id === value))
      .sort((a, b) => a.name.localeCompare(b.name)) })).filter((g) => g.items.length);
  }, [programs, q, value]);
  const chosen = programs?.find((p) => p.id === value);
  const shown = groups.reduce((n, g) => n + g.items.length, 0);
  return (
    <div className="space-y-1.5">
      <label className="label" htmlFor={`${id}-select`}>{label}</label>
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden />
        <input className="input pl-9" type="search" placeholder="Search programs, e.g. analytics, finance, MBA" aria-label={`Search ${label.toLowerCase()}s`}
          value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <select id={`${id}-select`} className="input" required={required} value={value} onChange={(e) => onChange(e.target.value)} disabled={!programs}>
        <option value="">{!programs ? "Loading programs…" : shown ? `Select your program (${shown} ${q ? "matching" : "available"})…` : "No program matches your search"}</option>
        {groups.map((g) => (
          <optgroup key={g.title} label={g.title}>
            {g.items.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </optgroup>))}
      </select>
      {chosen && <p className="text-xs text-slate-600" role="status">Selected: <b>{chosen.name}</b> · {chosen.type}
        {chosen.concentrations.length ? ` · ${chosen.concentrations.length} concentrations to choose from` : " · no concentrations"}</p>}
    </div>);
}
