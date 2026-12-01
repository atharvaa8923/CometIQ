import hashlib
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import Organization, PasswordReset, StudentProfile, User
from ..schemas import CompanyRegisterIn, LoginIn, RegisterIn, user_out
from ..security import audit, create_token, current_user, hash_password, verify_password
from ..services import tasks

router = APIRouter(prefix="/api/auth", tags=["auth"])


_failures: dict[tuple[str, str], list[float]] = {}
WINDOW = 15 * 60


def _limited(key: tuple[str, str]) -> bool:
    now = time.time()
    hits = [t for t in _failures.get(key, []) if now - t < WINDOW]
    _failures[key] = hits
    return len(hits) >= get_settings().LOGIN_RATE_LIMIT


@router.get("/public-config")
def public_config():
    """Unauthenticated: tells the login/register pages whether demo accounts exist and which roles are open."""
    from ..integrations import sso

    s = get_settings()
    allowed = s.allowed_roles()
    return {"demo": s.SEED_DEMO, "pilot_roles": sorted(allowed) if allowed else None,
            "sso": {"enabled": sso.enabled(), "name": s.SSO_PROVIDER_NAME, "required": bool(sso.enabled() and s.SSO_REQUIRED),
                    "domains": sorted(sso.domains()) if sso.enabled() else []}}


def _sso_required_for(email: str) -> bool:
    from ..integrations import sso

    s = get_settings()
    return bool(sso.enabled() and s.SSO_REQUIRED and sso.institutional(email)
                and email.lower() != (s.BOOTSTRAP_ADMIN_EMAIL or "").lower())   # the bootstrap admin keeps a password (break-glass)


def _role_allowed(role: str) -> bool:
    allowed = get_settings().allowed_roles()
    return not allowed or role in allowed


@router.post("/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    key = (request.client.host if request.client else "?", body.email.strip().lower())
    if _limited(key):
        raise HTTPException(429, "Too many failed attempts. Try again in 15 minutes.")
    if _sso_required_for(body.email.strip()):
        raise HTTPException(403, f"Sign in with {get_settings().SSO_PROVIDER_NAME} instead")
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.strip().lower()))
    if not user or not verify_password(body.password, user.password_hash):
        _failures.setdefault(key, []).append(time.time())
        raise HTTPException(401, "Invalid email or password")
    _failures.pop(key, None)
    if not _role_allowed(user.role):
        raise HTTPException(403, "This CometIQ pilot is currently open to faculty only")
    if not user.is_active:
        raise HTTPException(403, "Account disabled")
    audit(db, user, "login")
    db.commit()
    return {"token": create_token(user), "user": user_out(user)}


@router.post("/register", status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if not _role_allowed(body.role if body.join_code else "admin"):
        raise HTTPException(403, "Registration for this role is closed during the pilot")
    if not body.accept_terms:
        raise HTTPException(400, "Please accept the privacy notice and terms of use")
    email = body.email.lower()
    if _sso_required_for(email):
        raise HTTPException(403, f"Use {get_settings().SSO_PROVIDER_NAME} to join with an institutional email")
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(409, "Email already registered")
    role = body.role
    if body.join_code:
        org = db.scalar(select(Organization).where(Organization.join_code == body.join_code.strip().upper()))
        if not org:
            raise HTTPException(404, "Invalid organization join code")
    elif body.org_name:
        slug = re.sub(r"[^a-z0-9]+", "-", body.org_name.lower()).strip("-")[:60] or "org"
        if db.scalar(select(Organization.id).where(Organization.slug == slug)):
            slug = f"{slug}-{secrets.token_hex(2)}"
        org = Organization(name=body.org_name.strip(), slug=slug, join_code=f"COMET-{secrets.token_hex(3).upper()}")
        db.add(org)
        db.flush()
        role = "admin"  # creator of a new organization administers it
    else:
        raise HTTPException(400, "Provide an organization join code or a new organization name")
    if role == "employer" and len((body.company or "").strip()) < 2:
        raise HTTPException(400, "Enter your company's name")
    user = User(org_id=org.id, email=email, full_name=body.full_name.strip(), role=role,
                company=body.company, password_hash=hash_password(body.password))
    if role == "employer":   # every new company waits for an administrator's approval
        from ..services import companies

        c = companies.create_pending(db, org.id, body.company, None)
        user.company, user.company_id = c.name, c.id
    from .privacy import POLICY_VERSION

    user.consent_version, user.consent_at = POLICY_VERSION, datetime.now(timezone.utc)
    db.add(user)
    db.flush()
    if role == "student":
        db.add(StudentProfile(user_id=user.id))
    audit(db, user, "register", role=role)
    db.commit()
    db.refresh(user)
    return {"token": create_token(user), "user": user_out(user)}


@router.post("/register-company", status_code=201)
def register_company(body: CompanyRegisterIn, db: Session = Depends(get_db)):
    """Companies sign up without the university's join code. They can sign in at once, but see no students and
    post no jobs until an administrator approves the company."""
    from ..integrations.accounts import AccountError, home_org
    from ..services import companies

    if not _role_allowed("employer"):
        raise HTTPException(403, "Company sign-up is not open yet")
    if not body.accept_terms:
        raise HTTPException(400, "Please accept the privacy notice and terms of use")
    email = body.email.lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(409, "Email already registered")
    try:
        org = home_org(db)
    except AccountError as e:
        raise HTTPException(503, str(e))
    c = companies.create_pending(db, org.id, body.company_name, body.website)
    user = User(org_id=org.id, email=email, full_name=body.full_name.strip(), role="employer", company=c.name, company_id=c.id,
                password_hash=hash_password(body.password))
    from .privacy import POLICY_VERSION

    user.consent_version, user.consent_at = POLICY_VERSION, datetime.now(timezone.utc)
    db.add(user)
    db.flush()
    audit(db, user, "register.company", company=c.name)
    db.commit()
    db.refresh(user)
    return {"token": create_token(user), "user": user_out(user)}


# ── Single sign-on (OpenID Connect) ───────────────────────────────────────────
@router.get("/sso/login", include_in_schema=False)
def sso_login(next: str = "/app"):
    from fastapi.responses import RedirectResponse

    from ..integrations import sso

    if not sso.enabled():
        raise HTTPException(404, "Single sign-on is not configured")
    try:
        url, cookie = sso.start(next)
    except sso.SSOError as e:
        return RedirectResponse(_login_error(str(e)), status_code=303)
    resp = RedirectResponse(url, status_code=303)
    resp.set_cookie(sso.COOKIE, cookie, max_age=sso.STATE_TTL_S, httponly=True, samesite="lax", path="/api/auth/sso",
                    secure=get_settings().APP_URL.startswith("https://"))
    return resp


def _login_error(msg: str) -> str:
    from urllib.parse import quote

    return f"{get_settings().APP_URL.rstrip('/')}/login?sso_error={quote(msg)}"


@router.get("/sso/callback", include_in_schema=False)
def sso_callback(request: Request, code: str = "", state: str = "", error: str = "", error_description: str = "",
                 db: Session = Depends(get_db)):
    """The identity provider redirects here. The CometIQ session token goes to the app in the URL fragment (#), which
    browsers never send to servers, so it does not end up in proxy or access logs."""
    from urllib.parse import quote

    from fastapi.responses import RedirectResponse

    from ..integrations import sso

    def fail(msg: str):
        r = RedirectResponse(_login_error(msg), status_code=303)
        r.delete_cookie(sso.COOKIE, path="/api/auth/sso")
        return r

    if not sso.enabled():
        return fail("Single sign-on is not configured")
    if error:
        return fail("Sign-in was cancelled" if error == "access_denied" else f"Sign-in failed: {(error_description or error)[:200]}")
    try:
        st = sso.read_state(request.cookies.get(sso.COOKIE), state)
        tokens = sso.exchange(code, st["verifier"])
        claims = sso.verify_id_token(tokens["id_token"], st["nonce"])
        user, _ = sso.sign_in(db, claims)
        db.commit()
    except sso.SSOError as e:
        db.rollback()
        return fail(str(e))
    resp = RedirectResponse(f"{get_settings().APP_URL.rstrip('/')}/sso/complete#token={create_token(user)}&next={quote(st['next'])}",
                            status_code=303)
    resp.delete_cookie(sso.COOKIE, path="/api/auth/sso")
    return resp


@router.get("/me")
def me(user: User = Depends(current_user)):
    return user_out(user)


# ── Password reset & account settings ─────────────────────────────────────────


class ForgotIn(BaseModel):
    email: str


@router.post("/forgot-password")
def forgot_password(body: ForgotIn, request: Request, db: Session = Depends(get_db)):
    """Always answers the same way so the endpoint can't be used to discover accounts."""
    key = (request.client.host if request.client else "?", "forgot:" + body.email.strip().lower())
    if _limited(key):
        raise HTTPException(429, "Too many requests. Try again later.")
    _failures.setdefault(key, []).append(time.time())  # counts toward the limit (max N emails per 15 min)
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.strip().lower(), User.is_active))
    if user:
        s = get_settings()
        token = secrets.token_urlsafe(32)
        db.add(PasswordReset(user_id=user.id, token_hash=hashlib.sha256(token.encode()).hexdigest(),
                             expires_at=datetime.now(timezone.utc) + timedelta(minutes=s.PASSWORD_RESET_MINUTES)))
        audit(db, user, "auth.reset_requested")
        db.commit()
        tasks.enqueue(db, "email.send", {
            "to": user.email, "title": "Reset your CometIQ password",
            "paragraphs": [f"Hi {user.full_name.split()[0]},",
                           f"Someone asked to reset the password for your CometIQ account. The link works once and expires in {s.PASSWORD_RESET_MINUTES} minutes.",
                           "If this wasn't you, ignore this email — your password stays the same."],
            "cta": "Choose a new password", "url": f"{s.APP_URL.rstrip('/')}/reset-password?token={token}"},
            org_id=user.org_id, user_id=user.id)
    return {"ok": True, "message": "If that email has an account, a reset link is on its way."}


class ResetIn(BaseModel):
    token: str
    password: str = Field(min_length=8, max_length=128)


@router.post("/reset-password")
def reset_password(body: ResetIn, db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    pr = db.scalar(select(PasswordReset).where(PasswordReset.token_hash == hashlib.sha256(body.token.encode()).hexdigest()))
    exp = pr.expires_at.replace(tzinfo=timezone.utc) if pr and pr.expires_at.tzinfo is None else (pr.expires_at if pr else None)
    if not pr or pr.used_at or exp < now:
        raise HTTPException(400, "This reset link is invalid or has expired. Request a new one.")
    user = db.get(User, pr.user_id)
    user.password_hash = hash_password(body.password)
    user.password_changed_at = now
    for other in db.scalars(select(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None))):
        other.used_at = now  # every outstanding link dies with this reset
    audit(db, user, "auth.password_reset")
    db.commit()
    return {"token": create_token(user), "user": user_out(user)}


class ChangePwIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/change-password")
def change_password(body: ChangePwIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    user.password_changed_at = datetime.now(timezone.utc)
    audit(db, user, "auth.password_changed")
    db.commit()
    return {"token": create_token(user)}  # other devices are signed out; this one gets a fresh token


class SettingsIn(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=200)
    email_notifications: bool | None = None


@router.patch("/me")
def update_me(body: SettingsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.full_name:
        user.full_name = body.full_name.strip()
    if body.email_notifications is not None:
        user.email_notifications = body.email_notifications
    db.commit()
    return user_out(user)
