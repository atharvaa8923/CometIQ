"""Pilot report: the numbers a dean asks for after a CometMatch pilot (roadmap section 2).

Students who opted in, eligible students per partner job, shortlists, interviews, offers and hires, and the
companies' answers to "Was this ranking useful?". Every count uses the same rules as the live app.
"""
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Application, Company, Job, Organization, RankingFeedback, StudentProfile, User
from . import match as matchsvc


def _pct(n: int, d: int) -> float | None:
    return round(100 * n / d, 1) if d else None


def build(db: Session, org_id: str) -> dict:
    org = db.get(Organization, org_id)
    students = db.execute(select(User, StudentProfile).outerjoin(StudentProfile, StudentProfile.user_id == User.id)
                          .where(User.org_id == org_id, User.role == "student", User.is_active)).all()
    opted_in = [u.id for u, p in students if p and p.open_to_match]
    answered = sum(1 for _, p in students if p and p.match_consent_at is not None)
    profiles = {sid: matchsvc.student_profile(db, sid) for sid in {u.id for u, _ in students}}
    with_skills = sum(1 for sk, _ in profiles.values() if sk)

    companies = dict(db.execute(select(Company.status, func.count()).where(Company.org_id == org_id).group_by(Company.status)).all())
    recruiters = db.scalar(select(func.count()).select_from(User).join(Company, Company.id == User.company_id)
                           .where(User.org_id == org_id, User.role == "employer", User.is_active, Company.status == "approved")) or 0

    jobs = list(db.scalars(select(Job).where(Job.org_id == org_id, Job.employer_id.is_not(None)).order_by(Job.posted_at)))
    apps_by_job: dict[str, list[Application]] = {}
    for a in db.scalars(select(Application).where(Application.job_id.in_([j.id for j in jobs]))) if jobs else []:
        apps_by_job.setdefault(a.job_id, []).append(a)
    fb_by_job: dict[str, list[RankingFeedback]] = {}
    for f in db.scalars(select(RankingFeedback).where(RankingFeedback.org_id == org_id).order_by(RankingFeedback.updated_at)):
        fb_by_job.setdefault(f.job_id, []).append(f)

    rows, comments = [], []
    for j in jobs:
        apps = apps_by_job.get(j.id, [])
        applicants = {a.student_id for a in apps}
        visible = [sid for sid in profiles if sid in applicants or sid in opted_in]  # same set as the ranked-candidates list
        elig = [matchsvc.score_job(j, *profiles[sid])["eligibility"] for sid in visible]
        fb = fb_by_job.get(j.id, [])
        rows.append({
            "job_id": j.id, "title": j.title, "company": j.company, "is_open": j.is_open, "posted_at": j.posted_at,
            "candidates": len(visible), "eligible": sum(1 for e in elig if e), "strong_eligible": sum(1 for e in elig if e == "strong"),
            "applications": len(apps), "student_applied": sum(1 for a in apps if a.initiated_by == "student"),
            "shortlisted": sum(1 for a in apps if a.shortlisted_at), "interviews": sum(1 for a in apps if a.interview_at),
            "offers": sum(1 for a in apps if a.offer_at), "hires": sum(1 for a in apps if a.hired_at),
            "rating_avg": round(sum(f.rating for f in fb) / len(fb), 1) if fb else None, "rating_count": len(fb),
        })
        comments += [{"job": j.title, "company": j.company, "rating": f.rating, "comment": f.comment, "at": f.updated_at}
                     for f in fb if f.comment]

    ratings = [f.rating for fs in fb_by_job.values() for f in fs]
    total = lambda k: sum(r[k] for r in rows)  # noqa: E731
    return {
        "organization": org.name if org else "", "generated_at": datetime.now(timezone.utc),
        "students": {"total": len(students), "opted_in": len(opted_in), "opted_in_pct": _pct(len(opted_in), len(students)),
                     "answered": answered, "not_answered": len(students) - answered, "with_skills": with_skills},
        "companies": {"approved": companies.get("approved", 0), "pending": companies.get("pending", 0),
                      "rejected": companies.get("rejected", 0), "recruiters": recruiters},
        "totals": {"jobs": len(rows), "open_jobs": sum(1 for r in rows if r["is_open"]), "eligible": total("eligible"),
                   "strong_eligible": total("strong_eligible"), "applications": total("applications"),
                   "shortlisted": total("shortlisted"), "interviews": total("interviews"), "offers": total("offers"),
                   "hires": total("hires")},
        "ranking": {"responses": len(ratings), "average": round(sum(ratings) / len(ratings), 1) if ratings else None,
                    "distribution": {str(n): ratings.count(n) for n in range(1, 6)},
                    "useful_pct": _pct(sum(1 for r in ratings if r >= 4), len(ratings))},
        "jobs": rows, "comments": comments,
        "definitions": {
            "opted_in": "Students who said yes to “Let partner employers find me”.",
            "eligible": matchsvc.ELIGIBILITY_RULE["eligible"] + ".", "strong_eligible": matchsvc.ELIGIBILITY_RULE["strong"] + ".",
            "in_pipeline": "Applications for the job: students who applied plus students the company invited (shortlisted).",
            "stages": "Shortlisted, interviews, offers and hires count every application that ever reached that stage, "
                      "including ones later rejected. Stages before this report existed are taken from the current status.",
            "useful": "Ratings of 4 or 5 on “Was this ranking useful?”.",
        },
    }
