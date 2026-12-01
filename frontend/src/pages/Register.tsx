import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ErrorBox, Field } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { AuthShell } from "./Login";

export default function Register() {
  const { register, signInWithToken } = useAuth();
  const nav = useNavigate();
  const [mode, setMode] = useState<"join" | "company" | "create">(() => (new URLSearchParams(location.search).get("as") === "company" ? "company" : "join"));
  const [f, setF] = useState({ full_name: "", email: "", password: "", role: "student", join_code: "", org_name: "", company: "", website: "" });
  const [agree, setAgree] = useState(false);
  const [pilotRoles, setPilotRoles] = useState<string[] | null>(null);
  useEffect(() => {
    fetch("/api/auth/public-config").then((r) => r.json()).then((c) => {
      if (c.pilot_roles) { setPilotRoles(c.pilot_roles); setF((x) => (c.pilot_roles.includes(x.role) ? x : { ...x, role: c.pilot_roles.find((r: string) => r !== "admin") ?? "faculty" })); }
    }).catch(() => undefined);
  }, []);
  // companies sign up on their own tab (no join code; an administrator approves them)
  const ROLE_OPTIONS = ([["student", "Student"], ["faculty", "Faculty member"], ["advisor", "Academic advisor"]] as const)
    .filter(([r]) => !pilotRoles || pilotRoles.includes(r));
  const companiesOpen = !pilotRoles || pilotRoles.includes("employer");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      if (mode === "company") {
        const r = await api.post<{ token: string }>("/auth/register-company", { company_name: f.company, website: f.website || null,
          full_name: f.full_name, email: f.email, password: f.password, accept_terms: agree });
        await signInWithToken(r.token);
        nav("/match");
        return;
      }
      await register({
        full_name: f.full_name, email: f.email, password: f.password, accept_terms: agree,
        role: mode === "create" ? "faculty" : f.role,
        ...(mode === "join" ? { join_code: f.join_code } : { org_name: f.org_name }),
        ...(f.role === "employer" ? { company: f.company } : {}),
      });
      nav("/app");
    } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };

  return (
    <AuthShell title="Create your account">
      <div className={`mb-4 grid ${companiesOpen ? "grid-cols-3" : "grid-cols-2"} gap-1 rounded-lg bg-slate-100 p-1 text-sm font-semibold`} role="group" aria-label="Account type">
        {(["join", ...(companiesOpen ? ["company"] as const : []), "create"] as const).map((m) => (
          <button key={m} type="button" onClick={() => setMode(m)} aria-pressed={mode === m}
            className={`rounded-md py-1.5 ${mode === m ? "bg-white text-comet-800 shadow" : "text-slate-600"}`}>
            {m === "join" ? "Student / faculty" : m === "company" ? "Company" : "New institution"}
          </button>
        ))}
      </div>
      <form onSubmit={submit} className="space-y-3">
        <ErrorBox error={err} />
        <Field label="Full name"><input className="input" required value={f.full_name} onChange={set("full_name")} /></Field>
        <Field label="Email"><input className="input" type="email" required value={f.email} onChange={set("email")} /></Field>
        <Field label="Password" hint="At least 8 characters"><input className="input" type="password" minLength={8} required value={f.password} onChange={set("password")} /></Field>
        {mode === "company" ? (
          <>
            <p className="rounded-lg bg-comet-50 p-3 text-sm text-comet-800">Recruit UT Dallas students by skill. The university reviews every company before it can post jobs or see students; you'll be notified when it's approved.</p>
            <Field label="Company name"><input className="input" required minLength={2} value={f.company} onChange={set("company")} autoComplete="organization" /></Field>
            <Field label="Company website" hint="Helps the university verify you"><input className="input" type="url" placeholder="https://" value={f.website} onChange={set("website")} /></Field>
          </>
        ) : mode === "join" ? (
          <>
            {pilotRoles && <p className="rounded-lg bg-comet-50 p-3 text-sm text-comet-800">This is a pilot. Accounts are limited to: {pilotRoles.filter((r) => r !== "employer").join(", ")}.</p>}
            <Field label="I am a">
              <select className="input" value={f.role} onChange={set("role")}>
                {ROLE_OPTIONS.map(([r, l]) => <option key={r} value={r}>{l}</option>)}
              </select>
            </Field>
            <Field label="Institution join code" hint="Ask your administrator. Demo: COMET-UTD"><input className="input uppercase" required value={f.join_code} onChange={set("join_code")} /></Field>
          </>
        ) : (
          <Field label="Institution name" hint="You'll be its administrator and get a join code to invite others."><input className="input" required value={f.org_name} onChange={set("org_name")} /></Field>
        )}
        <label className="flex items-start gap-2 text-sm text-slate-600"><input type="checkbox" required className="mt-1 accent-comet-600" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
          <span>I agree to the <Link to="/privacy" target="_blank" className="font-semibold text-comet-700 underline">Privacy Notice</Link> and <Link to="/terms" target="_blank" className="font-semibold text-comet-700 underline">Terms of Use</Link>.</span></label>
        <button className="btn-accent w-full" disabled={busy}>{busy ? "Creating…" : mode === "company" ? "Create company account" : "Create account"}</button>
      </form>
      <p className="mt-4 text-center text-sm text-slate-500">Already have an account? <Link to="/login" className="font-semibold text-comet-700">Sign in</Link></p>
    </AuthShell>
  );
}
