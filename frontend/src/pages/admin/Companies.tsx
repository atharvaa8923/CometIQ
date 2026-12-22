import { AlertTriangle, Building2, Check, GitMerge, Trash2, X } from "lucide-react";
import { useState } from "react";
import { Badge, Card, Empty, ErrorBox, Field, Modal, PageHeader, Spinner } from "../../components/ui";
import { api } from "../../lib/api";
import { useApi } from "../../lib/hooks";
import { useToast } from "../../lib/toast";

interface Company {
  id: string; name: string; website: string | null; email_domain: string | null; status: "pending" | "approved" | "rejected";
  allow_free_email: boolean; created_at: string; flags: { code: string; message: string }[]; member_count: number; job_count: number;
  members: { id: string; full_name: string; email: string; is_active: boolean }[];
}
const STATUS_COLOR = { pending: "orange", approved: "green", rejected: "red" } as const;

export default function Companies() {
  const toast = useToast();
  const [status, setStatus] = useState("");
  const { data, loading, reload } = useApi<Company[]>(`/companies${status ? `?status=${status}` : ""}`);
  const all = useApi<Company[]>("/companies");
  const [merge, setMerge] = useState<Company | null>(null);
  const [into, setInto] = useState("");
  const [err, setErr] = useState<string | null>(null);

  const refresh = () => { reload(); all.reload(); };
  const patch = async (c: Company, body: Record<string, unknown>, msg: string) => {
    try { await api.patch(`/companies/${c.id}`, body); toast(msg); refresh(); } catch (e) { toast((e as Error).message, "error"); }
  };
  const remove = async (c: Company) => {
    if (!confirm(`Delete ${c.name}? This permanently removes its ${c.member_count} recruiter account(s), ${c.job_count} job(s) and their applications. Use it for spam sign-ups.`)) return;
    try { const r = await api.del<{ accounts: number; jobs: number }>(`/companies/${c.id}`); toast(`Deleted ${c.name}: ${r.accounts} account(s), ${r.jobs} job(s)`); refresh(); }
    catch (e) { toast((e as Error).message, "error"); }
  };
  const doMerge = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try { await api.post(`/companies/${merge!.id}/merge`, { into_id: into }); toast(`${merge!.name} merged`); setMerge(null); setInto(""); refresh(); }
    catch (x) { setErr((x as Error).message); }
  };

  return (
    <div>
      <PageHeader icon={<Building2 className="h-5 w-5" />} title="Companies" subtitle="Approve employers before they can post jobs or see students. Look twice at flagged sign-ups." />
      <Card padded={false} title={
        <select className="input w-44 py-1" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by status">
          <option value="">All companies</option><option value="pending">Waiting for approval</option><option value="approved">Approved</option><option value="rejected">Rejected</option>
        </select>}>
        {loading ? <Spinner /> : !data?.length ? <div className="p-5"><Empty icon={<Building2 className="h-8 w-8" />} title="No companies here">Employers appear when they sign up with the join code.</Empty></div> : (
          <table className="table-base"><thead><tr><th>Company</th><th>Checks</th><th>Recruiters</th><th>Status</th><th /></tr></thead>
            <tbody>{data.map((c) => (
              <tr key={c.id}>
                <td className="font-medium">{c.name}
                  <div className="text-xs text-slate-500">{c.website ? <a className="underline" href={c.website} target="_blank" rel="noreferrer">{c.website.replace(/^https?:\/\//, "")}</a> : "No website"} · email @{c.email_domain ?? "—"}</div></td>
                <td className="max-w-xs text-xs">{c.flags.length ? <ul className="space-y-1">{c.flags.map((f) => (
                  <li key={f.code} className="flex gap-1 text-amber-800"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />{f.message}</li>))}</ul>
                  : <span className="text-green-700">Email matches website</span>}
                  <label className="mt-1 flex items-center gap-1.5 text-slate-600"><input type="checkbox" className="accent-comet-600" checked={c.allow_free_email}
                    onChange={(e) => patch(c, { allow_free_email: e.target.checked }, e.target.checked ? "Free email addresses allowed" : "Free email addresses blocked")} />Allow free email addresses</label></td>
                <td className="text-xs text-slate-600">{c.members.map((m) => <div key={m.id}>{m.full_name} · {m.email}</div>)}<div className="text-slate-500">{c.job_count} job(s)</div></td>
                <td><Badge color={STATUS_COLOR[c.status]}>{c.status === "pending" ? "Waiting" : c.status}</Badge></td>
                <td className="whitespace-nowrap text-right">
                  {c.status !== "approved" && <button className="btn-ghost btn-sm text-green-700" onClick={() => patch(c, { status: "approved" }, `${c.name} approved`)}><Check className="h-4 w-4" />Approve</button>}
                  {c.status !== "rejected" && <button className="btn-ghost btn-sm" onClick={() => patch(c, { status: "rejected" }, `${c.name} rejected`)}><X className="h-4 w-4" />Reject</button>}
                  <button className="btn-ghost btn-sm" onClick={() => { setMerge(c); setErr(null); }} aria-label={`Merge ${c.name}`}><GitMerge className="h-4 w-4" />Merge</button>
                  <button className="btn-ghost btn-sm text-red-700" onClick={() => remove(c)} aria-label={`Delete ${c.name}`}><Trash2 className="h-4 w-4" />Delete</button>
                </td>
              </tr>))}</tbody></table>)}
      </Card>
      <Modal open={!!merge} onClose={() => setMerge(null)} title={`Merge ${merge?.name ?? ""}`}>
        <form onSubmit={doMerge} className="space-y-3">
          <ErrorBox error={err} />
          <p className="text-sm text-slate-600">Its recruiters, jobs and invitations move to the company you choose, and <b>{merge?.name}</b> is removed.</p>
          <Field label="Merge into"><select className="input" required value={into} onChange={(e) => setInto(e.target.value)}>
            <option value="">Choose a company…</option>
            {all.data?.filter((c) => c.id !== merge?.id).map((c) => <option key={c.id} value={c.id}>{c.name} ({c.email_domain ?? "no domain"}, {c.status})</option>)}</select></Field>
          <button className="btn-primary w-full" disabled={!into}>Merge</button>
        </form>
      </Modal>
    </div>
  );
}
