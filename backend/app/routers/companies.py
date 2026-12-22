"""Companies: admin review (approve, reject, delete, merge) and recruiter teams (invite colleagues)."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import Application, Company, CompanyInvite, Job, User
from ..schemas import user_out
from ..security import audit, create_token, hash_password, require_roles
from ..services import companies as companysvc
from ..services import tasks
from ..services.notify import notify

router = APIRouter(prefix="/api/companies", tags=["companies"])
admin_only = require_roles("admin")
employer_only = require_roles("employer")
INVITE_DAYS = 14


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def _members(db: Session, company_id: str) -> list[User]:
    return list(db.scalars(select(User).where(User.company_id == company_id).order_by(User.created_at)))


def company_out(db: Session, c: Company, with_members: bool = True) -> dict:
    members = _members(db, c.id)
    ids = [m.id for m in members]
    jobs = db.scalar(select(func.count()).select_from(Job).where(Job.employer_id.in_(ids))) if ids else 0
    out = {"id": c.id, "name": c.name, "website": c.website, "email_domain": c.email_domain, "status": c.status,
           "allow_free_email": c.allow_free_email, "created_at": c.created_at, "reviewed_at": c.reviewed_at,
           "flags": companysvc.flags(c, [m.email for m in members]), "member_count": len(members), "job_count": jobs or 0}
    if with_members:
        out["members"] = [{"id": m.id, "full_name": m.full_name, "email": m.email, "is_active": m.is_active,
                           "created_at": m.created_at} for m in members]
    return out


def _org_company(db: Session, admin: User, cid: str) -> Company:
    c = db.get(Company, cid)
    if not c or c.org_id != admin.org_id:
        raise HTTPException(404, "Company not found")
    return c


# ── Admin: review ─────────────────────────────────────────────────────────────
@router.get("")
def list_companies(status: str = "", user: User = Depends(admin_only), db: Session = Depends(get_db)):
    q = select(Company).where(Company.org_id == user.org_id)
    if status:
        q = q.where(Company.status == status)
    rows = db.scalars(q.order_by((Company.status != "pending"), Company.created_at.desc()))
    return [company_out(db, c) for c in rows]


class CompanyPatch(BaseModel):
    status: str | None = Field(None, pattern="^(pending|approved|rejected)$")
    allow_free_email: bool | None = None
    name: str | None = Field(None, min_length=2, max_length=200)
    website: str | None = Field(None, max_length=300)


@router.patch("/{cid}")
def update_company(cid: str, body: CompanyPatch, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    c = _org_company(db, user, cid)
    if body.name:
        c.name = body.name.strip()
        db.execute(update(User).where(User.company_id == c.id).values(company=c.name))
        ids = [m.id for m in _members(db, c.id)]
        if ids:
            db.execute(update(Job).where(Job.employer_id.in_(ids)).values(company=c.name))
    if "website" in body.model_fields_set:
        c.website = companysvc.normalize_website(body.website)
    if body.allow_free_email is not None:
        c.allow_free_email = body.allow_free_email
    if body.status and body.status != c.status:
        c.status, c.reviewed_by, c.reviewed_at = body.status, user.id, datetime.now(timezone.utc)
        for m in _members(db, c.id):
            if body.status == "approved":
                notify(db, m, "company.approved", f"{c.name} is approved on CometIQ",
                       "You can now post jobs, see ranked students and invite colleagues from CometMatch → Team.", "/match")
            elif body.status == "rejected":
                notify(db, m, "company.rejected", f"{c.name} was not approved",
                       "The university's career team did not approve this company account. Reply to them if you think this is a mistake.")
    audit(db, user, "company.update", company=c.name, **body.model_dump(exclude_none=True))
    db.commit()
    return company_out(db, c)


def _drop_jobs(db: Session, member_ids: list[str]) -> int:
    if not member_ids:
        return 0
    job_ids = list(db.scalars(select(Job.id).where(Job.employer_id.in_(member_ids))))
    if job_ids:
        db.execute(delete(Application).where(Application.job_id.in_(job_ids)))
        for j in db.scalars(select(Job).where(Job.id.in_(job_ids))):
            db.delete(j)  # ORM delete so job skills cascade on every database
    return len(job_ids)


@router.delete("/{cid}")
def delete_company(cid: str, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    """For spam sign-ups: removes the company, its recruiter accounts and the jobs they posted."""
    from .privacy import erase

    c = _org_company(db, user, cid)
    members = _members(db, c.id)
    if any(m.role != "employer" for m in members):
        raise HTTPException(400, "This company has non-employer accounts linked. Change or unlink them first.")
    jobs = _drop_jobs(db, [m.id for m in members])
    db.flush()
    for m in members:
        erase(db, m)
    db.flush()
    name = c.name
    db.delete(c)
    audit(db, user, "company.delete", company=name, accounts=len(members), jobs=jobs)
    db.commit()
    return {"deleted": name, "accounts": len(members), "jobs": jobs}


class MergeIn(BaseModel):
    into_id: str


@router.post("/{cid}/merge")
def merge_company(cid: str, body: MergeIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    """For duplicates: moves recruiters, jobs and invitations into another company, then removes this one."""
    src, dst = _org_company(db, user, cid), _org_company(db, user, body.into_id)
    if src.id == dst.id:
        raise HTTPException(400, "Choose a different company to merge into")
    ids = [m.id for m in _members(db, src.id)]
    db.execute(update(User).where(User.company_id == src.id).values(company_id=dst.id, company=dst.name))
    if ids:
        db.execute(update(Job).where(Job.employer_id.in_(ids)).values(company=dst.name))
    db.execute(update(CompanyInvite).where(CompanyInvite.company_id == src.id).values(company_id=dst.id))
    if not dst.website and src.website:
        dst.website = src.website
    if not dst.email_domain and src.email_domain:
        dst.email_domain = src.email_domain
    name = src.name
    db.flush()
    db.delete(src)
    audit(db, user, "company.merge", source=name, into=dst.name, accounts=len(ids))
    db.commit()
    return {"merged": name, "into": company_out(db, dst), "moved_accounts": len(ids)}


# ── Recruiters: my company and team invitations ───────────────────────────────
def _my_company(db: Session, user: User) -> Company:
    c = db.get(Company, user.company_id) if user.company_id else None
    if not c:
        raise HTTPException(404, "Your account isn't linked to a company. Contact the university's career team.")
    return c


@router.get("/me")
def my_company(user: User = Depends(employer_only), db: Session = Depends(get_db)):
    c = _my_company(db, user)
    now = datetime.now(timezone.utc)
    invites = db.scalars(select(CompanyInvite).where(CompanyInvite.company_id == c.id, CompanyInvite.accepted_at.is_(None))
                         .order_by(CompanyInvite.created_at.desc()))
    out = company_out(db, c)
    out.pop("flags")  # review notes are for admins
    out["invites"] = [{"id": i.id, "email": i.email, "expires_at": i.expires_at} for i in invites if _aware(i.expires_at) > now]
    out["can_invite"] = c.status == "approved"
    return out


class InviteIn(BaseModel):
    email: EmailStr


def _check_invite_email(db: Session, c: Company, email: str) -> None:
    dom = companysvc.email_domain(email)
    if companysvc.is_free_email(dom) and not c.allow_free_email:
        raise HTTPException(400, "Invite colleagues at their company email address. Free email providers need approval from the career team.")
    if c.email_domain and not companysvc.is_free_email(c.email_domain) and not c.allow_free_email \
            and not companysvc.domains_match(dom, c.email_domain):
        raise HTTPException(400, f"Colleagues must use an @{c.email_domain} email address")
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(409, "That email already has a CometIQ account")


@router.post("/me/invites", status_code=201)
def invite(body: InviteIn, user: User = Depends(employer_only), db: Session = Depends(get_db)):
    c = _my_company(db, user)
    if c.status != "approved":
        raise HTTPException(403, companysvc.PENDING_MESSAGE)
    email = body.email.lower()
    _check_invite_email(db, c, email)
    now = datetime.now(timezone.utc)
    for old in db.scalars(select(CompanyInvite).where(CompanyInvite.company_id == c.id, CompanyInvite.email == email,
                                                      CompanyInvite.accepted_at.is_(None))):
        db.delete(old)  # re-inviting replaces the earlier link
    token = secrets.token_urlsafe(32)
    inv = CompanyInvite(company_id=c.id, email=email, token_hash=hashlib.sha256(token.encode()).hexdigest(),
                        invited_by=user.id, expires_at=now + timedelta(days=INVITE_DAYS))
    db.add(inv)
    audit(db, user, "company.invite", company=c.name, email=email)
    db.commit()
    url = f"{get_settings().APP_URL.rstrip('/')}/join-team?token={token}"
    tasks.enqueue(db, "email.send", {
        "to": email, "title": f"Join {c.name} on CometIQ",
        "paragraphs": [f"{user.full_name} invited you to recruit for {c.name} with {user.org.name} on CometIQ.",
                       f"The link works once and expires in {INVITE_DAYS} days. Your account is approved as soon as you create it."],
        "cta": "Create my account", "url": url}, org_id=user.org_id, user_id=user.id)
    return {"id": inv.id, "email": email, "expires_at": inv.expires_at}


@router.delete("/me/invites/{iid}")
def revoke_invite(iid: int, user: User = Depends(employer_only), db: Session = Depends(get_db)):
    c = _my_company(db, user)
    inv = db.get(CompanyInvite, iid)
    if not inv or inv.company_id != c.id or inv.accepted_at:
        raise HTTPException(404, "Invitation not found")
    db.delete(inv)
    audit(db, user, "company.invite_revoked", email=inv.email)
    db.commit()
    return {"ok": True}


def _valid_invite(db: Session, token: str) -> CompanyInvite:
    inv = db.scalar(select(CompanyInvite).where(CompanyInvite.token_hash == hashlib.sha256(token.encode()).hexdigest()))
    if not inv or inv.accepted_at or _aware(inv.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(400, "This invitation is invalid or has expired. Ask your colleague to send a new one.")
    c = db.get(Company, inv.company_id)
    if not c or c.status != "approved":
        raise HTTPException(400, "This company is not approved on CometIQ right now.")
    return inv


@router.get("/invites/{token}")
def invite_info(token: str, db: Session = Depends(get_db)):
    """Unauthenticated: what the join-team page shows before sign-up."""
    inv = _valid_invite(db, token)
    c = db.get(Company, inv.company_id)
    from ..models import Organization

    return {"email": inv.email, "company": c.name, "organization": db.get(Organization, c.org_id).name}


class AcceptIn(BaseModel):
    token: str
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=128)
    accept_terms: bool = False


@router.post("/invites/accept", status_code=201)
def accept_invite(body: AcceptIn, db: Session = Depends(get_db)):
    if not body.accept_terms:
        raise HTTPException(400, "Please accept the privacy notice and terms of use")
    inv = _valid_invite(db, body.token)
    c = db.get(Company, inv.company_id)
    if db.scalar(select(User.id).where(func.lower(User.email) == inv.email)):
        raise HTTPException(409, "Email already registered")
    from .privacy import POLICY_VERSION

    now = datetime.now(timezone.utc)
    u = User(org_id=c.org_id, email=inv.email, full_name=body.full_name.strip(), role="employer", company=c.name,
             company_id=c.id, password_hash=hash_password(body.password), consent_version=POLICY_VERSION, consent_at=now)
    db.add(u)
    inv.accepted_at = now
    db.flush()
    audit(db, u, "company.invite_accepted", company=c.name)
    db.commit()
    db.refresh(u)
    return {"token": create_token(u), "user": user_out(u)}
