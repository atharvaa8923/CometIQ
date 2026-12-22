from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AuditLog, Company, Organization, StudentProfile, User
from ..security import audit, hash_password, require_roles
from .dashboard import org_counts

router = APIRouter(prefix="/api/admin", tags=["admin"])
admin_only = require_roles("admin")


@router.get("/org")
def org_info(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    o = db.get(Organization, user.org_id)
    return {"id": o.id, "name": o.name, "slug": o.slug, "join_code": o.join_code, "plan": o.plan, **org_counts(db, o.id)}


@router.get("/users")
def list_users(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    rows = db.scalars(select(User).where(User.org_id == user.org_id).order_by(User.created_at.desc()))
    return [{"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role, "company": u.company,
             "company_id": u.company_id, "is_active": u.is_active, "created_at": u.created_at} for u in rows]


class NewUser(BaseModel):
    full_name: str = Field(min_length=2)
    email: EmailStr
    role: str = Field(pattern="^(admin|faculty|student|employer|advisor)$")
    password: str = Field(min_length=8)
    company: str | None = None
    company_id: str | None = None


def _admin_company(db: Session, admin: User, company_id: str | None, name: str | None, email: str) -> Company | None:
    """An existing company by id or name, or a new one. Companies an admin adds are approved."""
    from datetime import datetime, timezone

    from ..services import companies as companysvc

    if company_id:
        c = db.get(Company, company_id)
        if not c or c.org_id != admin.org_id:
            raise HTTPException(404, "Company not found")
        return c
    if not name or not name.strip():
        return None
    c = companysvc.find_by_name(db, admin.org_id, name)
    if c:
        return c
    dom = companysvc.email_domain(email)
    c = Company(org_id=admin.org_id, name=name.strip(), email_domain=dom, status="approved",
                allow_free_email=companysvc.is_free_email(dom), reviewed_by=admin.id, reviewed_at=datetime.now(timezone.utc))
    db.add(c)
    db.flush()
    return c


@router.post("/users", status_code=201)
def create_user(body: NewUser, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    if db.scalar(select(User.id).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(409, "Email already registered")
    company = _admin_company(db, user, body.company_id, body.company, body.email.lower()) if body.role == "employer" else None
    u = User(org_id=user.org_id, email=body.email.lower(), full_name=body.full_name, role=body.role,
             company=company.name if company else body.company, company_id=company.id if company else None,
             password_hash=hash_password(body.password))
    db.add(u)
    db.flush()
    if u.role == "student":
        db.add(StudentProfile(user_id=u.id, open_to_match=False))
    audit(db, user, "user.create", email=u.email, role=u.role)
    db.commit()
    return {"id": u.id}


class PatchUser(BaseModel):
    role: str | None = Field(default=None, pattern="^(admin|faculty|student|employer|advisor)$")
    is_active: bool | None = None
    company_id: str | None = None  # link an employer to a company


@router.patch("/users/{uid}")
def patch_user(uid: str, body: PatchUser, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u or u.org_id != user.org_id:
        raise HTTPException(404, "User not found")
    if u.id == user.id and (body.is_active is False or (body.role and body.role != "admin")):
        raise HTTPException(400, "You cannot demote or disable yourself")
    if body.role:
        u.role = body.role
        if u.role == "student" and not db.get(StudentProfile, u.id):
            db.add(StudentProfile(user_id=u.id, open_to_match=False))
    if body.company_id:
        c = _admin_company(db, user, body.company_id, None, u.email)
        u.company_id, u.company = c.id, c.name
    if body.is_active is not None:
        u.is_active = body.is_active
    audit(db, user, "user.update", target=u.email, **body.model_dump(exclude_none=True))
    db.commit()
    return {"ok": True}


@router.get("/pilot-report")
def pilot_report(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    """CometMatch pilot numbers: opt-ins, eligible per job, shortlists, interviews and ranking feedback."""
    from ..services import pilot

    return pilot.build(db, user.org_id)


@router.get("/pilot-report/export")
def pilot_report_export(format: str = "pdf", user: User = Depends(admin_only), db: Session = Depends(get_db)):
    from datetime import date

    from fastapi.responses import Response

    from ..services import pilot, reports

    if format not in ("pdf", "xlsx"):
        raise HTTPException(400, "format must be pdf or xlsx")
    d = pilot.build(db, user.org_id)
    audit(db, user, "pilot_report.export", format=format)
    db.commit()
    name = f"cometmatch-pilot-report-{date.today():%Y-%m-%d}"
    if format == "pdf":
        return Response(reports.pilot_pdf(d), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})
    return Response(reports.pilot_xlsx(d), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})


@router.get("/audit")
def audit_log(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    rows = db.execute(select(AuditLog, User.email).outerjoin(User, User.id == AuditLog.user_id)
                      .where(AuditLog.org_id == user.org_id).order_by(AuditLog.id.desc()).limit(200)).all()
    return [{"id": a.id, "action": a.action, "user": e, "detail": a.detail, "at": a.created_at} for a, e in rows]


# ── Integrations: job sources, AI and Nebula health ───────────────────────────
from fastapi import BackgroundTasks  # noqa: E402

from ..db import SessionLocal  # noqa: E402
from ..models import SyncRun  # noqa: E402
from ..services import ai, nebula  # noqa: E402
from ..services import sync as syncsvc  # noqa: E402


def _run_out(r: SyncRun) -> dict:
    return {"id": r.id, "trigger": r.trigger, "status": r.status, "results": r.results, "started_at": r.started_at, "finished_at": r.finished_at}


@router.get("/integrations")
def integrations(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    from ..config import get_settings
    from ..models import Job

    s = get_settings()
    counts = dict(db.execute(select(Job.source, func.count()).where(Job.is_open).group_by(Job.source)).all())
    runs = db.scalars(select(SyncRun).order_by(SyncRun.id.desc()).limit(10))
    return {"job_sources": {k: {**v, "open_jobs": counts.get(k, 0)} for k, v in syncsvc.configured_sources().items()},
            "jobs_by_source": counts, "nightly": {"enabled": s.JOB_SYNC_ENABLED, "hour_utc": s.JOB_SYNC_HOUR_UTC,
                                                  "location": s.JOB_SYNC_LOCATION, "expire_days": s.JOB_EXPIRE_DAYS},
            "runs": [_run_out(r) for r in runs],
            "ai": {"enabled": ai.enabled(), "model": s.AI_MODEL}, "nebula": {"enabled": nebula.enabled()}}


def _manual_sync(run_id: int) -> None:
    with SessionLocal() as db:
        run = db.get(SyncRun, run_id)
        if run:
            syncsvc.run_sync(db, run)


@router.post("/jobs/sync-now", status_code=202)
def sync_now(bg: BackgroundTasks, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    if db.scalar(select(SyncRun.id).where(SyncRun.status == "running")):
        raise HTTPException(409, "A sync is already running")
    run = syncsvc.start_run(db, "manual")
    audit(db, user, "jobs.sync_now")
    db.commit()
    bg.add_task(_manual_sync, run.id)
    return _run_out(run)


@router.post("/ai/test")
def ai_test(user: User = Depends(admin_only)):
    """One tiny Claude call to confirm the API key works."""
    from pydantic import BaseModel as _BM

    if not ai.enabled():
        return {"ok": False, "message": "ANTHROPIC_API_KEY is not set — CometIQ is using its built-in engine."}

    class _Ping(_BM):
        skills: list[str]

    res = ai.structured("Extract the skills named in the text.", "Text: SQL, Tableau and Python.", _Ping, effort="low", max_tokens=1000)
    if res is None:
        return {"ok": False, "message": "Claude call failed — check the server log for the API error (key, model access or network)."}
    return {"ok": True, "message": f"Claude responded with {len(res.skills)} skills: {', '.join(res.skills)}"}


@router.post("/catalog/import-nebula", status_code=202)
def import_nebula_catalog(graduate_only: bool = False, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    """Import every UTD course (titles, descriptions, credits, prerequisites) from Nebula in the background."""
    from ..models import Task
    from ..services import tasks as tasksvc

    if not nebula.enabled():
        raise HTTPException(400, "Set NEBULA_API_KEY first")
    if db.scalar(select(Task.id).where(Task.kind == "catalog.nebula_import", Task.status.in_(("queued", "running")))):
        raise HTTPException(409, "An import is already running")
    t = tasksvc.enqueue(db, "catalog.nebula_import", {"graduate_only": graduate_only}, user.org_id, user.id)
    audit(db, user, "catalog.import_nebula", graduate_only=graduate_only)
    db.commit()
    return {"task_id": t.id, "status": t.status, "result": t.result}
