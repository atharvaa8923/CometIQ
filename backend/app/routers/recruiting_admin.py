"""Admin view of recruiting: companies (approve / suspend), every job they post, who is eligible, what they did."""
import io
from collections import Counter, defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Application, Company, EmployerActivity, Job, User
from ..security import audit, require_roles
from ..services import companies as cosvc
from ..services.notify import notify

router = APIRouter(prefix="/api/admin", tags=["admin-recruiting"])
admin = require_roles("admin")
PIPELINE = ("applied", "shortlisted", "interview", "offer", "hired", "rejected")


@router.get("/companies")
def list_companies(status: str = "", user: User = Depends(admin), db: Session = Depends(get_db)):
    q = select(Company).where(Company.org_id == user.org_id)
    if status:
        q = q.where(Company.status == status)
    rows = list(db.scalars(q.order_by(Company.status != "pending", Company.created_at.desc())))
    people = defaultdict(list)
    for u in db.scalars(select(User).where(User.company_id.in_([c.id for c in rows]))):
        people[u.company_id].append({"id": u.id, "name": u.full_name, "email": u.email, "active": u.is_active})
    jobs = Counter(); open_jobs = Counter()
    for cid, is_open in db.execute(select(User.company_id, Job.is_open).join(Job, Job.employer_id == User.id)
                                   .where(User.company_id.in_([c.id for c in rows]))).all():
        jobs[cid] += 1
        open_jobs[cid] += bool(is_open)
    acts = defaultdict(Counter)
    for cid, action, n in db.execute(select(EmployerActivity.company_id, EmployerActivity.action, func.count())
                                     .where(EmployerActivity.org_id == user.org_id).group_by(EmployerActivity.company_id, EmployerActivity.action)).all():
        acts[cid][action] = n
    return [cosvc.out(c) | {"people": people[c.id], "jobs": jobs[c.id], "open_jobs": open_jobs[c.id],
                            "students_viewed": acts[c.id]["viewed"], "shortlisted": acts[c.id]["shortlisted"], "hired": acts[c.id]["hired"]}
            for c in rows]


class StatusIn(BaseModel):
    status: str = Field(pattern="^(approved|suspended|pending)$")
    note: str | None = Field(default=None, max_length=2000)


@router.post("/companies/{cid}/status")
def set_company_status(cid: str, body: StatusIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    c = db.get(Company, cid)
    if not c or c.org_id != user.org_id:
        raise HTTPException(404, "Company not found")
    if body.status == "suspended" and not (body.note or "").strip():
        raise HTTPException(400, "Write the reason for suspending the company")
    c.status, c.status_note = body.status, (body.note or "").strip() or c.status_note
    c.decided_by, c.decided_at = user.id, datetime.now(timezone.utc)
    if body.status == "suspended":   # its postings stop being visible to students
        for j in db.scalars(select(Job).join(User, User.id == Job.employer_id).where(User.company_id == c.id, Job.is_open)):
            j.is_open = False
    msg = {"approved": (f"{c.name} is approved", "Your company can now post jobs and see students who are open to opportunities."),
           "suspended": (f"{c.name} is suspended", f"Your company's access to CometIQ is suspended: {c.status_note}"),
           "pending": (f"{c.name} is under review again", "The university is reviewing your company's access.")}[body.status]
    for u in db.scalars(select(User).where(User.company_id == c.id)):
        notify(db, u, f"company.{body.status}", msg[0], msg[1], "/match")
    audit(db, user, f"company.{body.status}", company=c.name, note=body.note)
    db.commit()
    return cosvc.out(c)


def _job_rows(db: Session, user: User) -> list[dict]:
    from .match import _candidates

    jobs = list(db.scalars(select(Job).join(User, User.id == Job.employer_id).where(Job.org_id == user.org_id, User.company_id.is_not(None))
                           .order_by(Job.posted_at.desc())))
    owners = {u.id: u for u in db.scalars(select(User).where(User.id.in_([j.employer_id for j in jobs])))}
    names = dict(db.execute(select(Company.id, Company.name).where(Company.org_id == user.org_id)).all())
    pipe = defaultdict(Counter)
    for jid, st, n in db.execute(select(Application.job_id, Application.status, func.count()).group_by(Application.job_id, Application.status)).all():
        pipe[jid][st] = n
    out = []
    for j in jobs:
        res = _candidates(j, 0, 500, user, db)
        cands = res["candidates"]
        eligible = [c for c in cands if c["eligible"] and c["score"] >= 50]
        owner = owners.get(j.employer_id)
        out.append({"id": j.id, "title": j.title, "company": names.get(owner.company_id) if owner else j.company, "posted_at": j.posted_at,
                    "is_open": j.is_open, "posted_by": owner.full_name if owner else None,
                    "must_have": res["must_have"], "required": [s.skill.name for s in j.skills if s.importance == "required"],
                    "students_considered": len(cands), "eligible": len(eligible),
                    "top_matches": [{"id": c["student"]["id"], "name": c["student"]["name"], "score": c["score"],
                                     "program": c["student"]["program"]} for c in eligible[:3]],
                    "pipeline": {s: pipe[j.id][s] for s in PIPELINE}})
    return out


def _activity(db: Session, user: User, limit: int = 200) -> list[dict]:
    S = User.__table__.alias("s")
    E = User.__table__.alias("e")
    rows = db.execute(select(EmployerActivity, Company.name, Job.title, S.c.full_name, E.c.full_name)
                      .join(Company, Company.id == EmployerActivity.company_id)
                      .join(S, S.c.id == EmployerActivity.student_id).outerjoin(E, E.c.id == EmployerActivity.employer_id)
                      .outerjoin(Job, Job.id == EmployerActivity.job_id).where(EmployerActivity.org_id == user.org_id)
                      .order_by(EmployerActivity.created_at.desc()).limit(min(limit, 1000))).all()
    return [{"at": a.created_at, "company": co, "recruiter": rec, "student": stu, "job": title, "action": a.action}
            for a, co, title, stu, rec in rows]


@router.get("/recruiting")
def recruiting(user: User = Depends(admin), db: Session = Depends(get_db)):
    """Everything companies do in CometIQ: totals, every job with its eligible students, and the activity log."""
    jobs = _job_rows(db, user)
    statuses = Counter(db.scalars(select(Company.status).where(Company.org_id == user.org_id)))
    acts = Counter(db.scalars(select(EmployerActivity.action).where(EmployerActivity.org_id == user.org_id)))
    reached = db.scalar(select(func.count(func.distinct(EmployerActivity.student_id))).where(EmployerActivity.org_id == user.org_id)) or 0
    return {"summary": {"companies": sum(statuses.values()), "pending": statuses["pending"], "approved": statuses["approved"],
                        "suspended": statuses["suspended"], "jobs": len(jobs), "open_jobs": sum(j["is_open"] for j in jobs),
                        "eligible_matches": sum(j["eligible"] for j in jobs), "students_reached": reached,
                        "shortlisted": acts["shortlisted"], "interviews": acts["interview"], "offers": acts["offer"], "hired": acts["hired"]},
            "jobs": jobs, "activity": _activity(db, user)}


@router.get("/recruiting.xlsx")
def recruiting_xlsx(user: User = Depends(admin), db: Session = Depends(get_db)):
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Companies"
    ws.append(["Company", "Status", "Website", "Joined", "People", "Jobs", "Open jobs", "Students viewed", "Shortlisted", "Hired"])
    for c in list_companies("", user, db):
        ws.append([c["name"], c["status"], c["website"], str(c["created_at"])[:10], ", ".join(p["name"] for p in c["people"]),
                   c["jobs"], c["open_jobs"], c["students_viewed"], c["shortlisted"], c["hired"]])
    js = wb.create_sheet("Jobs")
    js.append(["Company", "Job", "Posted", "Open", "Must-have skills", "Students considered", "Eligible (≥50% fit)", "Top matches",
               *[s.capitalize() for s in PIPELINE]])
    for j in _job_rows(db, user):
        js.append([j["company"], j["title"], str(j["posted_at"])[:10], "yes" if j["is_open"] else "no", ", ".join(j["must_have"]),
                   j["students_considered"], j["eligible"], "; ".join(f"{m['name']} ({m['score']:.0f}%)" for m in j["top_matches"]),
                   *[j["pipeline"][s] for s in PIPELINE]])
    a = wb.create_sheet("Activity")
    a.append(["When", "Company", "Recruiter", "Student", "Job", "Action"])
    for r in _activity(db, user, 1000):
        a.append([str(r["at"])[:16], r["company"], r["recruiter"], r["student"], r["job"], r["action"]])
    for sheet in wb.worksheets:
        for cell in sheet[1]:
            cell.font = Font(bold=True)
    buf = io.BytesIO()
    wb.save(buf)
    audit(db, user, "recruiting.export")
    db.commit()
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="CometIQ-recruiting.xlsx"'})
