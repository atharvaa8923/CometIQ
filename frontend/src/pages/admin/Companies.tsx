import { Building2, Download } from "lucide-react";
import { useState } from "react";
import { Badge, Card, ErrorBox, Modal, PageHeader, Spinner, Stat, Tabs } from "../../components/ui";
import { api, download } from "../../lib/api";
import { useApi } from "../../lib/hooks";
import { useToast } from "../../lib/toast";

interface Company { id: string; name: string; website: string | null; status: "pending" | "approved" | "suspended"; status_note: string | null; created_at: string;
  people: { id: string; name: string; email: string; active: boolean }[]; jobs: number; open_jobs: number; students_viewed: number; shortlisted: number; hired: number }
interface JobRow { id: string; title: string; company: string | null; posted_at: string; is_open: boolean; posted_by: string | null; must_have: string[]; required: string[];
  students_considered: number; eligible: number; top_matches: { id: string; name: string; score: number; program: string | null }[]; pipeline: Record<string, number> }
interface Act { at: string; company: string; recruiter: string | null; student: string; job: string | null; action: string }
interface Recruiting { summary: Record<string, number>; jobs: JobRow[]; activity: Act[] }

const STATUS: Record<string, string> = { pending: "yellow", approved: "green", suspended: "red" };
const PIPE = ["applied", "shortlisted", "interview", "offer", "hired", "rejected"];

export default function Companies() {
  const toast = useToast();
  const [tab, setTab] = useState<"companies" | "jobs" | "activity">("companies");
  const cos = useApi<Company[]>("/admin/companies");
  const rec = useApi<Recruiting>("/admin/recruiting");
  const [suspend, setSuspend] = useState<Company | null>(null);
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const setStatus = async (c: Company, status: string, n?: string) => {
    setErr(null);
    try {
      await api.post(`/admin/companies/${c.id}/status`, { status, note: n });
      toast(`${c.name}: ${status}`); setSuspend(null); setNote(""); cos.reload(); rec.reload();
    } catch (e) { setErr((e as Error).message); }
  };
  const s = rec.data?.summary;
  const pending = cos.data?.filter((c) => c.status === "pending").length ?? 0;
  return (
    <div className="space-y-5">
      <PageHeader icon={<Building2 className="h-5 w-5" />} accent="navy" title="Companies & recruiting" subtitle="Approve companies, see every job they post, who is eligible and what they did"
        actions={<button className="btn-ghost" onClick={() => download("/admin/recruiting.xlsx", "CometIQ-recruiting.xlsx")}><Download className="h-4 w-4" />Download Excel</button>} />
      {s ? (
        <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-6">
          <Stat label="Companies" value={s.companies} hint={`${s.approved} approved · ${s.pending} waiting${s.suspended ? ` · ${s.suspended} suspended` : ""}`} />
          <Stat label="Open jobs" value={s.open_jobs} hint={`${s.jobs} posted in total`} tone="navy" />
          <Stat label="Eligible matches" value={s.eligible_matches} hint="students with every must-have, ≥50% fit" />
          <Stat label="Students reached" value={s.students_reached} hint="viewed or contacted by a company" tone="slate" />
          <Stat label="Shortlisted" value={s.shortlisted} hint={`${s.interviews} interviews`} tone="flame" />
          <Stat label="Offers / hired" value={`${s.offers} / ${s.hired}`} tone="flame" />
        </div>) : <Spinner />}
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "companies", label: `Companies${pending ? ` (${pending} waiting)` : ""}` },
        { id: "jobs", label: "Jobs & best matches" }, { id: "activity", label: "Activity log" }]} />
      <ErrorBox error={err} />

      {tab === "companies" && (
        <Card padded={false}>
          {cos.loading ? <Spinner /> : !cos.data?.length ? <p className="p-5 text-sm text-slate-600">No companies yet. Companies sign up at /register?as=company.</p> : (
            <div className="overflow-x-auto"><table className="table-base">
              <thead><tr><th>Company</th><th>Status</th><th>People</th><th>Jobs</th><th>Students viewed</th><th>Shortlisted</th><th>Hired</th><th><span className="sr-only">Actions</span></th></tr></thead>
              <tbody>{cos.data.map((c) => (
                <tr key={c.id}>
                  <td><div className="font-medium text-slate-800">{c.name}</div>
                    <div className="text-xs text-slate-500">{c.website ? <a className="underline" href={c.website.startsWith("http") ? c.website : `https://${c.website}`} target="_blank" rel="noreferrer">{c.website}</a> : "no website"} · joined {new Date(c.created_at).toLocaleDateString()}</div>
                    {c.status_note && <div className="text-xs text-slate-500">Note: {c.status_note}</div>}</td>
                  <td><Badge color={STATUS[c.status]}>{c.status === "pending" ? "waiting for approval" : c.status}</Badge></td>
                  <td className="text-xs">{c.people.map((p) => <div key={p.id}>{p.name} <span className="text-slate-500">({p.email})</span></div>)}</td>
                  <td>{c.open_jobs} open / {c.jobs}</td><td>{c.students_viewed}</td><td>{c.shortlisted}</td><td>{c.hired}</td>
                  <td className="whitespace-nowrap text-right">
                    {c.status !== "approved" && <button className="btn-primary btn-sm" onClick={() => setStatus(c, "approved")}>Approve</button>}
                    {c.status !== "suspended" && <button className="btn-ghost btn-sm ml-2" onClick={() => { setSuspend(c); setNote(""); }}>Suspend</button>}
                  </td>
                </tr>))}</tbody></table></div>)}
        </Card>)}

      {tab === "jobs" && (
        <Card padded={false}>
          {rec.loading ? <Spinner /> : !rec.data?.jobs.length ? <p className="p-5 text-sm text-slate-600">No company has posted a job yet.</p> : (
            <ul className="divide-y divide-slate-100">{rec.data.jobs.map((j) => (
              <li key={j.id} className="px-5 py-4">
                <div className="flex flex-wrap items-center gap-2"><span className="font-semibold text-slate-800">{j.title}</span><span className="text-sm text-slate-600">· {j.company}</span>
                  <Badge color={j.is_open ? "green" : "slate"}>{j.is_open ? "open" : "closed"}</Badge>
                  <span className="text-xs text-slate-500">posted {new Date(j.posted_at).toLocaleDateString()}{j.posted_by ? ` by ${j.posted_by}` : ""}</span></div>
                {!!j.must_have.length && <div className="mt-1 text-xs text-slate-600">Must-have: <b>{j.must_have.join(", ")}</b></div>}
                <div className="mt-2 grid gap-3 md:grid-cols-3 text-sm">
                  <div><b className="text-lg text-comet-700">{j.eligible}</b> eligible of {j.students_considered} students</div>
                  <div><div className="text-xs font-semibold text-slate-600">Top matches</div>
                    {j.top_matches.length ? j.top_matches.map((m) => <div key={m.id}>{m.name} <span className="text-slate-500">· {Math.round(m.score)}%{m.program ? ` · ${m.program}` : ""}</span></div>) : <span className="text-slate-500">none yet</span>}</div>
                  <div><div className="text-xs font-semibold text-slate-600">Pipeline</div>
                    <div className="flex flex-wrap gap-1">{PIPE.map((p) => <Badge key={p} color={j.pipeline[p] ? "blue" : "slate"}>{p} {j.pipeline[p]}</Badge>)}</div></div>
                </div>
              </li>))}</ul>)}
        </Card>)}

      {tab === "activity" && (
        <Card padded={false}>
          {rec.loading ? <Spinner /> : !rec.data?.activity.length ? <p className="p-5 text-sm text-slate-600">No company has viewed or contacted a student yet.</p> : (
            <div className="max-h-[32rem] overflow-y-auto" tabIndex={0} role="region" aria-label="Company activity">
              <table className="table-base"><thead><tr><th>When</th><th>Company</th><th>Recruiter</th><th>Student</th><th>Job</th><th>Action</th></tr></thead>
                <tbody>{rec.data.activity.map((a, i) => (
                  <tr key={i}><td className="whitespace-nowrap text-slate-500">{new Date(a.at).toLocaleString()}</td><td>{a.company}</td><td>{a.recruiter ?? "—"}</td>
                    <td className="font-medium">{a.student}</td><td>{a.job ?? "—"}</td><td><Badge color={a.action === "viewed" ? "slate" : "blue"}>{a.action}</Badge></td></tr>))}
                </tbody></table></div>)}
        </Card>)}

      <Modal open={!!suspend} onClose={() => setSuspend(null)} title={`Suspend ${suspend?.name ?? ""}`}>
        <div className="space-y-3">
          <p className="text-sm text-slate-600">The company's people lose access to students and its open jobs are closed. They are told the reason.</p>
          <label className="label" htmlFor="suspend-note">Reason</label>
          <textarea id="suspend-note" className="input" rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="flex justify-end gap-2"><button className="btn-ghost" onClick={() => setSuspend(null)}>Cancel</button>
            <button className="btn-primary" disabled={!note.trim()} onClick={() => suspend && setStatus(suspend, "suspended", note)}>Suspend company</button></div>
        </div>
      </Modal>
    </div>);
}
