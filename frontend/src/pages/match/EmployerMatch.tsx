import { BriefcaseBusiness, ChevronDown, ChevronUp, Clock, Mail, MessageSquare, Plus, Sparkles, Users, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, Card, Empty, ErrorBox, Field, Modal, PageHeader, Spinner, Tabs } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useApi } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import { AiExplain, Breakdown, ELIGIBILITY_HELP, EligibilityBadge, FitBadge, MissingMustHaves, type MatchResult } from "./Breakdown";
import TalentSearch from "./TalentSearch";

interface EJob { id: string; title: string; location: string | null; employment_type: string; is_open: boolean; applications: number; skills: { name: string; importance: string }[] }
interface Cand extends MatchResult { student: { id: string; name: string; headline: string | null; program: string | null; concentration: string | null; career_goal: string | null; graduation_term: string | null; has_resume: boolean }; application: { status: string; initiated_by: string } | null }
type Pipeline = Record<string, { id: string; score: number; student: { id: string; name: string }; job: { id: string; title: string }; initiated_by: string }[]>;
const STAGES = ["applied", "shortlisted", "interview", "offer", "hired", "rejected"] as const;
const STATUS_COLOR: Record<string, string> = { applied: "blue", shortlisted: "purple", interview: "orange", offer: "green", hired: "green", rejected: "red" };

function PostJob({ open, onClose, onPosted }: { open: boolean; onClose: () => void; onPosted: () => void }) {
  const [f, setF] = useState({ title: "", location: "", employment_type: "Full-time", description: "" });
  const [skills, setSkills] = useState<{ name: string; importance: string }[] | null>(null);
  const [all, setAll] = useState<string[]>([]);
  const [add, setAdd] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) api.get<{ name: string }[]>("/skills").then((s) => setAll(s.map((x) => x.name))); }, [open]);
  const extract = async () => {
    setBusy(true); setErr(null);
    try { const r = await api.post<{ skills: { name: string; importance: string }[] }>("/match/employer/extract", { title: f.title, description: f.description }); setSkills(r.skills); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const post = async () => {
    setBusy(true);
    try { await api.post("/match/employer/jobs", { ...f, skills }); onPosted(); onClose(); setSkills(null); setF({ title: "", location: "", employment_type: "Full-time", description: "" }); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Modal open={open} onClose={onClose} title="Post a job" wide>
      <div className="space-y-3">
        <ErrorBox error={err} />
        <div className="grid gap-3 md:grid-cols-3">
          <Field label="Title"><input className="input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
          <Field label="Location"><input className="input" value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} /></Field>
          <Field label="Type"><select className="input" value={f.employment_type} onChange={(e) => setF({ ...f, employment_type: e.target.value })}>{["Full-time", "Internship", "Part-time", "Contract"].map((t) => <option key={t}>{t}</option>)}</select></Field>
        </div>
        <Field label="Description" hint="Put nice-to-haves under a 'Preferred' heading — CometIQ marks them as preferred skills."><textarea className="input h-40" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        {!skills ? <button className="btn-primary" onClick={extract} disabled={busy || f.title.length < 2}><Sparkles className="h-4 w-4" />{busy ? "Extracting…" : "Extract skills"}</button> : (
          <div className="space-y-3 rounded-lg border border-slate-200 p-4">
            <div className="label">Skills we'll match on — click to toggle required/preferred</div>
            <div className="flex flex-wrap gap-1.5">{skills.map((s, i) => (
              <span key={s.name} className={`chip cursor-pointer ${s.importance === "required" ? "bg-comet-100 text-comet-800" : "bg-slate-100 text-slate-600"}`}
                onClick={() => setSkills(skills.map((x, k) => (k === i ? { ...x, importance: x.importance === "required" ? "preferred" : "required" } : x)))}>
                {s.name} · {s.importance}<button onClick={(e) => { e.stopPropagation(); setSkills(skills.filter((_, k) => k !== i)); }} aria-label={`Remove ${s.name}`}><X className="h-3 w-3" /></button></span>))}</div>
            <div className="flex gap-2"><input className="input" list="all-skills" placeholder="Add a skill…" value={add} onChange={(e) => setAdd(e.target.value)} />
              <datalist id="all-skills">{all.map((n) => <option key={n} value={n} />)}</datalist>
              <button className="btn-ghost" onClick={() => { if (all.includes(add) && !skills.some((s) => s.name === add)) { setSkills([...skills, { name: add, importance: "required" }]); setAdd(""); } }}><Plus className="h-4 w-4" /></button></div>
            <button className="btn-accent w-full" onClick={post} disabled={busy || !skills.length}>Post job & find candidates</button>
          </div>)}
      </div>
    </Modal>
  );
}

const RATING_LABEL = ["", "Not useful", "Slightly useful", "Somewhat useful", "Useful", "Very useful"];

/** "Was this ranking useful?" — the pilot's measure of whether companies agree with the top of the list. */
function RankingFeedback({ jid }: { jid: string }) {
  const toast = useToast();
  const fb = useApi<{ rating: number | null; comment: string | null }>(`/match/employer/jobs/${jid}/ranking-feedback`);
  const [rating, setRating] = useState<number | null>(null);
  const [comment, setComment] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  useEffect(() => { setRating(null); setComment(null); setEditing(false); }, [jid]);
  const current = rating ?? fb.data?.rating ?? null;
  const save = async () => {
    if (!current) return;
    try {
      await api.put(`/match/employer/jobs/${jid}/ranking-feedback`, { rating: current, comment: comment ?? fb.data?.comment ?? null });
      toast("Thanks — your feedback helps the university improve the ranking"); setEditing(false); setRating(null); setComment(null); fb.reload();
    } catch (e) { toast((e as Error).message, "error"); }
  };
  if (fb.loading || !fb.data) return null;
  if (fb.data.rating && !editing) {
    return (
      <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 bg-slate-50 px-5 py-3 text-sm text-slate-600">
        <MessageSquare className="h-4 w-4 text-comet-700" aria-hidden />You rated this ranking <b className="text-slate-800">{fb.data.rating}/5 · {RATING_LABEL[fb.data.rating]}</b>.
        <button className="btn-ghost btn-sm" onClick={() => setEditing(true)}>Change</button>
      </div>);
  }
  return (
    <div className="space-y-3 border-t border-slate-100 bg-slate-50 px-5 py-4">
      <fieldset>
        <legend className="text-sm font-semibold text-slate-800">Was this ranking useful?</legend>
        <p className="text-xs text-slate-500">Do the students at the top match who you would pick? Your answer goes to the university's career team.</p>
        <div className="mt-2 flex flex-wrap gap-2" role="radiogroup" aria-label="Ranking usefulness, 1 to 5">
          {[1, 2, 3, 4, 5].map((n) => (
            <button key={n} type="button" role="radio" aria-checked={current === n} onClick={() => setRating(n)} title={RATING_LABEL[n]}
              className={`flex w-24 flex-col items-center rounded-lg border px-2 py-1.5 text-xs ${current === n ? "border-comet-700 bg-comet-700 text-white" : "border-slate-300 bg-white text-slate-700 hover:border-comet-500"}`}>
              <span className="text-base font-bold">{n}</span>{RATING_LABEL[n]}</button>))}
        </div>
      </fieldset>
      {current && <div className="flex flex-wrap items-end gap-2">
        <label className="min-w-64 flex-1"><span className="label">Anything we should know? (optional)</span>
          <input className="input" maxLength={2000} placeholder="e.g. #2 lacks the SQL depth we need" value={comment ?? fb.data.comment ?? ""} onChange={(e) => setComment(e.target.value)} /></label>
        <button className="btn-primary" onClick={save}>Send feedback</button>
      </div>}
    </div>);
}

interface MyCompany { id: string; name: string; status: string; can_invite: boolean; members: { id: string; full_name: string; email: string }[];
  invites: { id: number; email: string; expires_at: string }[] }

function Team() {
  const toast = useToast();
  const co = useApi<MyCompany>("/companies/me");
  const [email, setEmail] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const invite = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try { await api.post("/companies/me/invites", { email }); toast(`Invitation sent to ${email}`); setEmail(""); co.reload(); }
    catch (x) { setErr((x as Error).message); }
  };
  const revoke = async (id: number) => { await api.del(`/companies/me/invites/${id}`); toast("Invitation withdrawn"); co.reload(); };
  if (co.loading || !co.data) return co.error ? <ErrorBox error={co.error} /> : <Spinner />;
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card title={<span className="flex items-center gap-2"><Users className="h-4 w-4" />{co.data.name} recruiters</span>}>
        <ul className="divide-y divide-slate-100 text-sm">{co.data.members.map((m) => <li key={m.id} className="py-2"><div className="font-medium text-slate-800">{m.full_name}</div><div className="text-xs text-slate-500">{m.email}</div></li>)}</ul>
      </Card>
      <Card title={<span className="flex items-center gap-2"><Mail className="h-4 w-4" />Invite a colleague</span>}>
        <form onSubmit={invite} className="space-y-3">
          <ErrorBox error={err} />
          <p className="text-sm text-slate-600">Colleagues join {co.data.name} straight away, with no second approval. Use their work email address.</p>
          <div className="flex gap-2"><input className="input" type="email" required placeholder="colleague@company.com" value={email} onChange={(e) => setEmail(e.target.value)} aria-label="Colleague email" />
            <button className="btn-primary" disabled={!co.data.can_invite}>Invite</button></div>
        </form>
        {co.data.invites.length > 0 && <ul className="mt-4 space-y-1 text-sm">{co.data.invites.map((i) => (
          <li key={i.id} className="flex items-center justify-between rounded-md bg-slate-50 px-3 py-1.5"><span>{i.email} <span className="text-xs text-slate-500">· expires {new Date(i.expires_at).toLocaleDateString()}</span></span>
            <button className="btn-ghost btn-sm" onClick={() => revoke(i.id)}>Withdraw</button></li>))}</ul>}
      </Card>
    </div>
  );
}

export default function EmployerMatch() {
  const { user } = useAuth();
  if (user?.role === "employer" && user.company_status !== "approved") {
    return (
      <div className="space-y-5">
        <PageHeader icon={<BriefcaseBusiness className="h-5 w-5" />} accent="navy" title="CometMatch" subtitle="Find students whose verified skills fit your roles" />
        <Card><div className="flex gap-4" role="status">
          <Clock className="h-8 w-8 shrink-0 text-flame-500" aria-hidden />
          <div className="space-y-1 text-sm text-slate-700">
            <div className="text-base font-semibold text-slate-800">{user.company_status === "rejected" ? `${user.company ?? "Your company"} was not approved` : `${user.company ?? "Your company"} is waiting for approval`}</div>
            {user.company_status === "rejected"
              ? <p>The university's career team did not approve this company account. Contact them if you think this is a mistake.</p>
              : <p>The university's career team checks every new company before it can post jobs or see students. You'll get an email as soon as it's approved.</p>}
          </div></div></Card>
      </div>);
  }
  return <ApprovedEmployerMatch />;
}

function ApprovedEmployerMatch() {
  const toast = useToast();
  const [tab, setTab] = useState<"jobs" | "cands" | "talent" | "pipeline" | "team">("cands");
  const jobs = useApi<EJob[]>("/match/employer/jobs");
  const [jid, setJid] = useState("");
  const [open, setOpen] = useState(false);
  const [exp, setExp] = useState<string | null>(null);
  useEffect(() => { if (!jid && jobs.data?.length) setJid(jobs.data[0].id); }, [jobs.data, jid]);
  const [eligibleOnly, setEligibleOnly] = useState(false);
  const cands = useApi<{ candidates: Cand[]; counts: { eligible: number; strong_eligible: number } }>(jid ? `/match/employer/jobs/${jid}/candidates?eligible_only=${eligibleOnly}` : null);
  const pipe = useApi<Pipeline>("/match/employer/pipeline");
  const setStatus = async (sid: string, status: string) => {
    await api.post(`/match/employer/jobs/${jid}/candidates/${sid}`, { status }); toast(`Candidate moved to ${status}`); cands.reload(); pipe.reload(); jobs.reload();
  };

  return (
    <div className="space-y-5">
      <PageHeader icon={<BriefcaseBusiness className="h-5 w-5" />} accent="navy" title="CometMatch" subtitle="Find students whose verified skills fit your roles"
        actions={<button className="btn-accent" onClick={() => setOpen(true)}><Plus className="h-4 w-4" />Post a job</button>} />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "cands", label: "Ranked candidates" }, { id: "talent", label: "Talent search" }, { id: "jobs", label: `My jobs${jobs.data ? ` (${jobs.data.length})` : ""}` }, { id: "pipeline", label: "Hiring pipeline" }, { id: "team", label: "Team" }]} />

      {tab === "cands" && (!jobs.data?.length ? <Empty icon={<BriefcaseBusiness className="h-8 w-8" />} title="Post your first job">CometIQ extracts the skills and ranks matching students instantly.</Empty> : (
        <Card padded={false} title={<div className="flex flex-wrap items-center gap-3">
          <select className="input w-96 py-1.5" value={jid} onChange={(e) => setJid(e.target.value)} aria-label="Job">{jobs.data.map((j) => <option key={j.id} value={j.id}>{j.title} — {j.location}</option>)}</select>
          <label className="flex items-center gap-2 text-sm font-normal" title={ELIGIBILITY_HELP}><input type="checkbox" className="accent-comet-600" checked={eligibleOnly} onChange={(e) => setEligibleOnly(e.target.checked)} />Eligible only</label>
          {cands.data && <span className="text-xs font-normal text-slate-500" title={ELIGIBILITY_HELP}>{cands.data.counts.eligible} eligible · {cands.data.counts.strong_eligible} strong eligible</span>}</div>}>
          {cands.loading ? <Spinner /> : (
            <ul className="divide-y divide-slate-100">{cands.data?.candidates.map((c) => (
              <li key={c.student.id} className="px-5 py-4">
                <div className="flex items-start gap-4">
                  <FitBadge score={c.score} label={c.label} />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2"><span className="font-semibold text-slate-800">{c.student.name}</span><EligibilityBadge value={c.eligibility} />{c.application && <Badge color={STATUS_COLOR[c.application.status]}>{c.application.status}</Badge>}</div>
                    <div className="text-xs text-slate-500">{c.student.headline} · {c.student.program ?? "Program not set"}{c.student.concentration ? ` (${c.student.concentration})` : ""}{c.student.graduation_term ? ` · graduates ${c.student.graduation_term}` : ""}</div>
                    <MissingMustHaves skills={c.missing_required} />
                    <div className="mt-1 text-xs text-slate-600">{c.summary}</div>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <select className="input w-36 py-1.5 text-xs" value={c.application?.status ?? ""} onChange={(e) => e.target.value && setStatus(c.student.id, e.target.value)} aria-label={`Status for ${c.student.name}`}>
                      <option value="">Move to…</option>{STAGES.map((s) => <option key={s} value={s}>{s === "shortlisted" ? "Shortlist / invite" : s[0].toUpperCase() + s.slice(1)}</option>)}</select>
                    <button className="btn-ghost btn-sm" onClick={() => setExp(exp === c.student.id ? null : c.student.id)} aria-expanded={exp === c.student.id}>
                      {exp === c.student.id ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}Why</button>
                  </div>
                </div>
                {exp === c.student.id && <div className="mt-4 space-y-4 rounded-lg bg-slate-50 p-4"><AiExplain path={`/match/employer/jobs/${jid}/candidates/${c.student.id}/explain`} /><Breakdown m={c} /></div>}
              </li>))}</ul>)}
          {jid && <RankingFeedback jid={jid} />}
        </Card>))}

      {tab === "team" && <Team />}

      {tab === "talent" && <TalentSearch jobs={(jobs.data ?? []).map((j) => ({ id: j.id, title: j.title }))} />}

      {tab === "jobs" && (
        <div className="grid gap-4 md:grid-cols-2">{jobs.data?.map((j) => (
          <Card key={j.id} title={j.title} actions={<Badge color={j.is_open ? "green" : "slate"}>{j.is_open ? "Open" : "Closed"}</Badge>}>
            <div className="text-sm text-slate-500">{j.location} · {j.employment_type} · {j.applications} candidates in pipeline</div>
            <div className="mt-3 flex flex-wrap gap-1">{j.skills.map((s) => <Badge key={s.name} color={s.importance === "required" ? "green" : "slate"}>{s.name}</Badge>)}</div>
            <button className="btn-ghost btn-sm mt-4" onClick={() => { setJid(j.id); setTab("cands"); }}>View candidates</button>
          </Card>))}</div>)}

      {tab === "pipeline" && (
        <div className="grid gap-3 md:grid-cols-3 xl:grid-cols-6">{STAGES.map((s) => (
          <div key={s} className="rounded-xl bg-slate-100 p-3">
            <div className="mb-2 flex items-center justify-between text-xs font-bold uppercase tracking-wide text-slate-600">{s}<span>{pipe.data?.[s]?.length ?? 0}</span></div>
            <div className="space-y-2">{pipe.data?.[s]?.map((a) => (
              <div key={a.id} className="rounded-lg bg-white p-2.5 text-sm shadow-card"><div className="font-semibold text-slate-800">{a.student.name}</div>
                <div className="text-xs text-slate-500">{a.job.title}</div><div className="mt-1 text-xs font-semibold text-comet-700">{Math.round(a.score)}% fit</div></div>))}</div>
          </div>))}</div>)}

      <PostJob open={open} onClose={() => setOpen(false)} onPosted={() => { toast("Job posted"); jobs.reload(); }} />
    </div>
  );
}
