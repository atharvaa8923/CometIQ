"""Companies: employer organizations that must be approved by an administrator before they see any student."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Company, User
from .notify import notify


def create_pending(db: Session, org_id: str, name: str, website: str | None) -> Company:
    c = Company(org_id=org_id, name=name.strip()[:200], website=(website or "").strip()[:300] or None, status="pending")
    db.add(c)
    db.flush()
    for admin in db.scalars(select(User).where(User.org_id == org_id, User.role == "admin", User.is_active)):
        notify(db, admin, "company.pending", f"New company waiting for approval: {c.name}",
               f"{c.name} signed up to recruit students through CometMatch. Review and approve it under Companies.", "/admin/companies")
    return c


def out(c: Company | None) -> dict | None:
    if c is None:
        return None
    return {"id": c.id, "name": c.name, "website": c.website, "status": c.status, "status_note": c.status_note,
            "created_at": c.created_at, "decided_at": c.decided_at}
