import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ErrorBox, Field, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { useAuth, type User } from "../lib/auth";
import { AuthShell } from "./Login";

interface Invite { email: string; company: string; organization: string }

/** A recruiter accepts a colleague's invitation: the account joins the already-approved company. */
export default function JoinTeam() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const { signIn } = useAuth();
  const nav = useNavigate();
  const [inv, setInv] = useState<Invite | null>(null);
  const [err, setErr] = useState<string | null>(token ? null : "This link is missing its token. Ask your colleague to send a new invitation.");
  const [f, setF] = useState({ full_name: "", password: "" });
  const [agree, setAgree] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (token) api.get<Invite>(`/companies/invites/${encodeURIComponent(token)}`).then(setInv).catch((e) => setErr((e as Error).message));
  }, [token]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try {
      signIn(await api.post<{ token: string; user: User }>("/companies/invites/accept", { token, ...f, accept_terms: agree }));
      nav("/match");
    } catch (x) { setErr((x as Error).message); setBusy(false); }
  };

  return (
    <AuthShell title={inv ? `Join ${inv.company} on CometIQ` : "Join your team"}>
      <ErrorBox error={err} />
      {!inv ? (token && !err ? <Spinner /> : null) : (
        <form onSubmit={submit} className="space-y-3">
          <p className="text-sm text-slate-600">You're recruiting for <b>{inv.company}</b> with {inv.organization}. Your company is already approved, so you can start right away.</p>
          <Field label="Email"><input className="input" value={inv.email} disabled /></Field>
          <Field label="Full name"><input className="input" required minLength={2} value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
          <Field label="Password" hint="At least 8 characters"><input className="input" type="password" minLength={8} required autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
          <label className="flex items-start gap-2 text-sm text-slate-600"><input type="checkbox" required className="mt-1 accent-comet-600" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
            <span>I agree to the <Link to="/privacy" target="_blank" className="font-semibold text-comet-700 underline">Privacy Notice</Link> and <Link to="/terms" target="_blank" className="font-semibold text-comet-700 underline">Terms of Use</Link>.</span></label>
          <button className="btn-accent w-full" disabled={busy}>{busy ? "Creating…" : "Create my account"}</button>
        </form>)}
      <p className="mt-4 text-center text-sm text-slate-500">Already have an account? <Link to="/login" className="font-semibold text-comet-700">Sign in</Link></p>
    </AuthShell>
  );
}
