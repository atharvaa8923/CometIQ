import { FileDown, FileSpreadsheet, Presentation } from "lucide-react";
import { useState } from "react";
import { Badge, Card, Empty, PageHeader, Spinner, Stat } from "../../components/ui";
import { download } from "../../lib/api";
import { useApi } from "../../lib/hooks";
import { useToast } from "../../lib/toast";

interface JobRow {
  job_id: string; title: string; company: string | null; is_open: boolean; candidates: number; eligible: number; strong_eligible: number;
  applications: number; student_applied: number; shortlisted: number; interviews: number; offers: number; hires: number;
  rating_avg: number | null; rating_count: number;
}
interface Report {
  organization: string; generated_at: string;
  students: { total: number; opted_in: number; opted_in_pct: number | null; answered: number; not_answered: number; with_skills: number };
  companies: { approved: number; pending: number; rejected: number; recruiters: number };
  totals: { jobs: number; open_jobs: number; eligible: number; strong_eligible: number; applications: number; shortlisted: number; interviews: number; offers: number; hires: number };
  ranking: { responses: number; average: number | null; distribution: Record<string, number>; useful_pct: number | null };
  jobs: JobRow[]; comments: { job: string; company: string | null; rating: number; comment: string; at: string }[];
  definitions: Record<string, string>;
}

const n = (v: number | null, suffix = "") => (v === null ? "—" : `${v}${suffix}`);
const pl = (k: number, word: string, plural = `${word}s`) => `${k} ${k === 1 ? word : plural}`;

export default function PilotReport() {
  const toast = useToast();
  const { data: r, loading } = useApi<Report>("/admin/pilot-report");
  const [busy, setBusy] = useState<string | null>(null);
  const exp = async (format: "pdf" | "xlsx") => {
    setBusy(format);
    try { await download(`/admin/pilot-report/export?format=${format}`, `cometmatch-pilot-report.${format}`); }
    catch (e) { toast((e as Error).message, "error"); } finally { setBusy(null); }
  };
  const maxDist = Math.max(1, ...Object.values(r?.ranking.distribution ?? {}));

  return (
    <div className="space-y-5">
      <PageHeader icon={<Presentation className="h-5 w-5" />} title="Pilot report" subtitle="CometMatch results to share with the dean: opt-ins, eligible students, shortlists, interviews and what companies thought of the ranking."
        actions={<>
          <button className="btn-primary" onClick={() => exp("pdf")} disabled={!!busy}><FileDown className="h-4 w-4" />{busy === "pdf" ? "Preparing…" : "Download PDF (1 page)"}</button>
          <button className="btn-ghost" onClick={() => exp("xlsx")} disabled={!!busy}><FileSpreadsheet className="h-4 w-4" />{busy === "xlsx" ? "Preparing…" : "Excel"}</button></>} />
      {loading || !r ? <Spinner /> : (<>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Stat label="Students opted in" value={`${r.students.opted_in} of ${r.students.total}`} hint={`${n(r.students.opted_in_pct, "%")} · ${r.students.not_answered} not asked yet`} />
          <Stat label="Partner jobs" value={r.totals.jobs} hint={`${pl(r.companies.approved, "approved company", "approved companies")} · ${pl(r.companies.recruiters, "recruiter")}`} tone="navy" />
          <Stat label="Shortlisted → interviews" value={`${r.totals.shortlisted} → ${r.totals.interviews}`} hint={`${pl(r.totals.offers, "offer")} · ${pl(r.totals.hires, "hire")}`} tone="flame" />
          <Stat label="Ranking useful? (1–5)" value={n(r.ranking.average)} hint={`${pl(r.ranking.responses, "answer")} · ${n(r.ranking.useful_pct, "%")} rated 4–5`} tone="slate" />
        </div>

        <Card padded={false} title="Per partner job">
          {!r.jobs.length ? <div className="p-5"><Empty title="No partner jobs yet">Jobs appear here once approved companies post them in CometMatch.</Empty></div> : (
            <div className="overflow-x-auto"><table className="table-base">
              <thead><tr><th>Job</th><th className="text-right">Candidates</th><th className="text-right">Eligible</th><th className="text-right">Strong</th><th className="text-right">In pipeline</th>
                <th className="text-right">Shortlisted</th><th className="text-right">Interviews</th><th className="text-right">Offers / hires</th><th className="text-right">Useful?</th></tr></thead>
              <tbody>{r.jobs.map((j) => (
                <tr key={j.job_id}>
                  <td><div className="font-medium">{j.title} {!j.is_open && <Badge>closed</Badge>}</div><div className="text-xs text-slate-500">{j.company}</div></td>
                  <td className="text-right">{j.candidates}</td><td className="text-right">{j.eligible}</td><td className="text-right">{j.strong_eligible}</td>
                  <td className="text-right">{j.applications}</td><td className="text-right">{j.shortlisted}</td><td className="text-right">{j.interviews}</td>
                  <td className="text-right">{j.offers} / {j.hires}</td>
                  <td className="text-right">{j.rating_count ? `${j.rating_avg} (${j.rating_count})` : "—"}</td>
                </tr>))}</tbody>
              <tfoot><tr className="bg-comet-50 font-semibold"><td>Total</td><td /><td className="text-right">{r.totals.eligible}</td><td className="text-right">{r.totals.strong_eligible}</td>
                <td className="text-right">{r.totals.applications}</td><td className="text-right">{r.totals.shortlisted}</td><td className="text-right">{r.totals.interviews}</td>
                <td className="text-right">{r.totals.offers} / {r.totals.hires}</td><td className="text-right">{n(r.ranking.average)}</td></tr></tfoot>
            </table></div>)}
        </Card>

        <div className="grid gap-5 lg:grid-cols-2">
          <Card title="Was this ranking useful?">
            {!r.ranking.responses ? <p className="text-sm text-slate-500">No answers yet. Recruiters see the question under their ranked candidates.</p> : (
              <ul className="space-y-1.5" aria-label="Answers by rating">{["5", "4", "3", "2", "1"].map((k) => (
                <li key={k} className="flex items-center gap-2 text-sm"><span className="w-6 text-right font-semibold">{k}</span>
                  <div className="h-3 flex-1 rounded-r bg-slate-100"><div className="h-3 rounded-r bg-comet-600" style={{ width: `${(100 * r.ranking.distribution[k]) / maxDist}%` }} /></div>
                  <span className="w-8 text-right text-slate-600">{r.ranking.distribution[k]}</span></li>))}</ul>)}
            {r.comments.length > 0 && <ul className="mt-4 space-y-2 text-sm">{r.comments.slice().reverse().map((c, i) => (
              <li key={i} className="rounded-lg bg-slate-50 p-3"><div className="text-xs text-slate-500">{c.company} · {c.job} · {c.rating}/5</div><div className="text-slate-700">“{c.comment}”</div></li>))}</ul>}
          </Card>
          <Card title="How these numbers are counted">
            <dl className="space-y-2 text-sm">{Object.entries(r.definitions).map(([k, v]) => (
              <div key={k}><dt className="font-semibold text-slate-800">{k[0].toUpperCase() + k.slice(1).replace("_", " ")}</dt><dd className="text-slate-600">{v}</dd></div>))}</dl>
            <p className="mt-3 text-xs text-slate-500">Generated {new Date(r.generated_at).toLocaleString()} for {r.organization}.</p>
          </Card>
        </div>
      </>)}
    </div>
  );
}
