"""Company verification helpers: email/website domains, free-mail detection, review flags and the approval gate."""
from urllib.parse import urlparse

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Company, User

# Consumer mailbox providers: a company account on one of these can't be tied to an employer.
FREE_EMAIL_DOMAINS = frozenset("""
gmail.com googlemail.com yahoo.com yahoo.co.uk yahoo.co.in ymail.com rocketmail.com hotmail.com hotmail.co.uk outlook.com
live.com msn.com aol.com icloud.com me.com mac.com proton.me protonmail.com pm.me gmx.com gmx.net gmx.de mail.com zoho.com
yandex.com yandex.ru qq.com 163.com 126.com sina.com hey.com fastmail.com tutanota.com tuta.io mail.ru inbox.com
""".split())

PENDING_MESSAGE = ("Your company is waiting for approval by the university's career team. "
                   "You can post jobs and see students once it is approved.")


def email_domain(email: str) -> str:
    return email.rsplit("@", 1)[-1].strip().lower()


def website_domain(website: str | None) -> str | None:
    if not website or not website.strip():
        return None
    w = website.strip()
    host = urlparse(w if "://" in w else f"https://{w}").hostname or ""
    host = host.lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host or None


def normalize_website(website: str | None) -> str | None:
    d = website_domain(website)
    return f"https://{d}" if d else None


def is_free_email(email_or_domain: str) -> bool:
    return email_domain(email_or_domain) in FREE_EMAIL_DOMAINS


def domains_match(a: str | None, b: str | None) -> bool:
    """True when one domain is the other or a subdomain of it (careers.acme.com ~ acme.com)."""
    if not a or not b:
        return False
    return a == b or a.endswith("." + b) or b.endswith("." + a)


def flags(c: Company, member_emails: list[str] | None = None) -> list[dict]:
    """Reasons an admin should look twice before approving."""
    out = []
    site = website_domain(c.website)
    if not site:
        out.append({"code": "no_website", "message": "No company website given"})
    if c.email_domain and c.email_domain in FREE_EMAIL_DOMAINS:
        out.append({"code": "free_email", "message": f"Signed up with a free email address ({c.email_domain})"})
    elif site and c.email_domain and not domains_match(c.email_domain, site):
        out.append({"code": "domain_mismatch", "message": f"Email domain {c.email_domain} doesn't match website {site}"})
    others = sorted({email_domain(e) for e in member_emails or []} - ({c.email_domain} if c.email_domain else set()))
    if others:
        out.append({"code": "mixed_domains", "message": f"Recruiters also use: {', '.join(others)}"})
    return out


def find_by_domain(db: Session, org_id: str, domain: str) -> Company | None:
    return db.scalar(select(Company).where(Company.org_id == org_id, Company.email_domain == domain,
                                           Company.status != "rejected").order_by(Company.created_at))


def find_by_name(db: Session, org_id: str, name: str) -> Company | None:
    return db.scalar(select(Company).where(Company.org_id == org_id, func.lower(Company.name) == name.strip().lower())
                     .order_by(Company.created_at))


def is_approved(db: Session, user: User) -> bool:
    if user.role == "admin":
        return True
    if user.role != "employer" or not user.company_id:
        return False
    c = db.get(Company, user.company_id)
    return bool(c and c.status == "approved")


def require_approved(db: Session, user: User) -> None:
    if not is_approved(db, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, PENDING_MESSAGE)
