import { Clock, ShieldOff } from "lucide-react";
import { Card, PageHeader } from "../../components/ui";
import { useAuth } from "../../lib/auth";
import EmployerMatch from "./EmployerMatch";
import StudentMatch from "./StudentMatch";

/** Companies see students only after the university approves them: until then, show where they stand. */
export function CompanyStatus({ name, status }: { name: string; status: string }) {
  const suspended = status === "suspended";
  return (
    <div className="space-y-5">
      <PageHeader icon={suspended ? <ShieldOff className="h-5 w-5" /> : <Clock className="h-5 w-5" />} accent="navy" title="CometMatch"
        subtitle={`${name} · ${suspended ? "access suspended" : "waiting for approval"}`} />
      <Card>
        {suspended ? (
          <p className="text-sm text-slate-700">Your company's access to CometIQ is suspended. Your job postings are hidden from students. Contact the university's CometIQ administrator to restore access.</p>
        ) : (
          <div className="space-y-3 text-sm text-slate-700">
            <p><b>Thanks for signing up.</b> The university reviews every company before it can post jobs or see students. You'll get a notification (the bell, top right) as soon as {name} is approved.</p>
            <p>Once approved you can:</p>
            <ul className="list-disc space-y-1 pl-5">
              <li>upload a job description (PDF or Word) and let CometIQ pick out the skills;</li>
              <li>mark the must-have skills;</li>
              <li>see students ranked by verified skills, filtered by program, STEM and graduation term;</li>
              <li>shortlist, interview and track hires.</li>
            </ul>
          </div>)}
      </Card>
    </div>);
}

export default function MatchHome() {
  const { user } = useAuth();
  if (user?.role === "student") return <StudentMatch />;
  if (user?.role === "employer" && user.company_account?.status !== "approved")
    return <CompanyStatus name={user.company_account?.name ?? user.company ?? "Your company"} status={user.company_account?.status ?? "pending"} />;
  return <EmployerMatch />;
}
