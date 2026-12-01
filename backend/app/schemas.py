from pydantic import BaseModel, EmailStr, Field


class LoginIn(BaseModel):
    email: str
    password: str


class CompanyRegisterIn(BaseModel):
    company_name: str = Field(min_length=2, max_length=200)
    website: str | None = Field(default=None, max_length=300)
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    accept_terms: bool = False


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(pattern="^(faculty|student|employer|advisor)$")
    join_code: str | None = None       # join an existing organization
    org_name: str | None = None        # or create a new one (you become its admin)
    company: str | None = None
    accept_terms: bool = False             # privacy notice + terms (required)


def user_out(u) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role, "company": u.company,
            "email_notifications": u.email_notifications, "consent_version": u.consent_version,
            "sso": (u.password_hash or "").startswith("!sso:"),
            "company_account": {"name": u.company_ref.name, "status": u.company_ref.status} if u.role == "employer" and u.company_ref else None,
            "org": {"id": u.org.id, "name": u.org.name, "slug": u.org.slug, "plan": u.org.plan}}
