import { Building2 } from "lucide-react";
import { Badge, Card, Spinner } from "../../components/ui";
import { useApi } from "../../lib/hooks";
import { StatusTag, type Status } from "../../lib/viz";

/** Roadmap 3a: partner companies' must-have skills, shown next to the general market data in CometGap. */
interface PartnerSkill {
  skill_id: number; name: string; category: string; is_emerging: boolean; companies: string[]; company_count: number; company_share: number;
  jobs: { title: string; company: string }[]; job_count: number; note: string;
}
export interface CoursePartnerDemand {
  rule: string; company_count: number; job_count: number; counts: Record<Status, number>;
  skills: (PartnerSkill & { status: Status; mentions: number; market_demand: number | null; taught_in: string[] })[];
}
interface ProgramPartnerDemand {
  rule: string; company_count: number; job_count: number; program: string; untaught: number;
  skills: (PartnerSkill & { taught_in: string[]; touched_in: string[]; program_coverage: number; elsewhere: string[] })[];
}

const pl = (k: number, word: string, plural = `${word}s`) => `${k} ${k === 1 ? word : plural}`;
const jobsTitle = (s: PartnerSkill) => s.jobs.map((j) => `${j.title} (${j.company})`).join("\n");

function CompanyBar({ s, total }: { s: PartnerSkill; total: number }) {
  return (
    <div className="flex items-center gap-2" title={`Must-have in: \n${jobsTitle(s)}`}>
      <div className="h-2.5 flex-1 rounded-r bg-slate-100"><div className="h-2.5 rounded-r bg-flame-500" style={{ width: `${(100 * s.company_count) / Math.max(total, 1)}%` }} /></div>
      <span className="w-12 text-right text-xs font-semibold text-slate-700">{s.company_count} of {total}</span>
    </div>
  );
}

function NoPartners() {
  return <p className="text-sm text-slate-500">No approved partner company has an open job yet. Their must-have skills show here as soon as they post jobs in CometMatch.</p>;
}

/** One course (a syllabus report): which partner must-haves it covers, beside the market share of each skill. */
export function CoursePartnerCard({ d, target }: { d: CoursePartnerDemand; target: string }) {
  return (
    <Card title={<span className="flex items-center gap-2"><Building2 className="h-4 w-4 text-flame-500" />Partner employer demand</span>}
      actions={d.company_count > 0 && <span className="text-xs text-slate-500">{pl(d.company_count, "company", "companies")} · {pl(d.job_count, "open job")}</span>}>
      {!d.skills.length ? <NoPartners /> : (<>
        <p className="mb-3 text-xs text-slate-500">Must-have skills in open jobs from UTD's approved partner companies, with the share of {target} postings that ask for each.</p>
        <div className="space-y-1">
          <div className="grid grid-cols-[minmax(130px,190px)_1fr_52px_86px] gap-3 px-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            <span>Must-have skill</span><span>Partner companies</span><span className="text-right">Market</span><span>In syllabus</span></div>
          {d.skills.map((s) => (
            <div key={s.name} className="grid grid-cols-[minmax(130px,190px)_1fr_52px_86px] items-center gap-3 rounded px-1 py-1 text-sm hover:bg-slate-50" title={s.note}>
              <div className="min-w-0"><div className="truncate font-medium text-slate-700">{s.name}</div>
                <div className="truncate text-[11px] text-slate-500">{s.companies.join(", ")}</div></div>
              <CompanyBar s={s} total={d.company_count} />
              <span className="text-right text-xs text-slate-500">{s.market_demand === null ? "—" : `${Math.round(s.market_demand * 100)}%`}</span>
              <StatusTag s={s.status} />
            </div>))}
        </div>
        {d.skills.some((s) => s.status !== "covered") && (
          <ul className="mt-4 space-y-1.5 border-t border-slate-100 pt-3 text-sm" aria-label="Partner must-haves this course doesn't cover">
            {d.skills.filter((s) => s.status !== "covered").slice(0, 5).map((s) => <li key={s.name} className="text-slate-700">{s.note}</li>)}
          </ul>)}
        <p className="mt-3 text-[11px] text-slate-500">{d.rule} Market = weighted share of current {target} postings. Updated live as companies post and close jobs.</p>
      </>)}
    </Card>
  );
}

const COVER = [{ v: 1, label: "taught", color: "green" }, { v: 0.5, label: "touched on", color: "orange" }, { v: 0, label: "not taught", color: "red" }];

/** A whole program: which of its courses teach each partner must-have (e.g. "3 partner companies require dbt; no course in the program teaches it"). */
export function ProgramPartnerCard({ programId }: { programId: string }) {
  const { data: d, loading } = useApi<ProgramPartnerDemand>(programId ? `/gap/partner-demand?program_id=${programId}` : null);
  return (
    <Card padded={false} title={<span className="flex items-center gap-2"><Building2 className="h-4 w-4 text-flame-500" />Partner employer demand across the program</span>}
      actions={d && d.company_count > 0 && <span className="text-xs text-slate-500">{pl(d.company_count, "approved company", "approved companies")} · {pl(d.job_count, "open job")}</span>}>
      {loading || !d ? <div className="p-5"><Spinner /></div> : !d.skills.length ? <div className="p-5"><NoPartners /></div> : (<>
        {d.untaught > 0 && (
          <ul className="space-y-1 border-b border-slate-100 bg-red-50/60 px-5 py-3 text-sm text-red-900" aria-label="Partner must-haves the program doesn't teach">
            {d.skills.filter((s) => s.program_coverage === 0).map((s) => <li key={s.name}>{s.note}</li>)}
          </ul>)}
        <div className="overflow-x-auto"><table className="table-base">
          <thead><tr><th>Must-have skill</th><th className="w-56">Partner companies</th><th>In the program</th><th>Outside the program</th></tr></thead>
          <tbody>{d.skills.map((s) => {
            const c = COVER.find((x) => x.v === s.program_coverage)!;
            return (
              <tr key={s.name}>
                <td><div className="font-medium">{s.name}</div><div className="text-xs text-slate-500">{s.category}</div></td>
                <td><CompanyBar s={s} total={d.company_count} /><div className="mt-0.5 text-[11px] text-slate-500">{s.companies.join(", ")}</div></td>
                <td><Badge color={c.color}>{c.label}</Badge> <span className="text-xs text-slate-600">{[...s.taught_in, ...s.touched_in.map((x) => `${x} (touched on)`)].join(", ")}</span></td>
                <td className="text-xs text-slate-600">{s.elsewhere.length ? s.elsewhere.join(", ") : <span className="text-slate-500">—</span>}</td>
              </tr>);
          })}</tbody>
        </table></div>
        <p className="px-5 py-3 text-xs text-slate-500">{d.rule} Courses count as teaching a skill from the catalog, or from an uploaded syllabus when one is linked (same rule as the heatmap above).</p>
      </>)}
    </Card>
  );
}
