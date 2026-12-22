"""Roadmap section 1: student opt-in, company verification, delete/merge, one eligibility rule, teammate invites."""
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Application, Company, Job, Task, User
from app.services import companies as companysvc
from app.services.match import eligibility, fit_label

PW = "password123"


def _register(client, email, role="employer", **extra):
    body = {"full_name": "Pat Example", "email": email, "password": PW, "role": role, "join_code": "COMET-UTD",
            "accept_terms": True, **extra}
    return client.post("/api/auth/register", json=body)


def _h(r):
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _invite_token(email: str) -> str:
    with SessionLocal() as db:
        t = db.scalars(select(Task).where(Task.kind == "email.send").order_by(Task.created_at.desc())).all()
        url = next(x.payload["url"] for x in t if x.payload.get("to") == email)
    return url.split("token=", 1)[1]


def _first_job(client, h):
    return client.get("/api/match/employer/jobs", headers=h).json()[0]["id"]


# ── 1.1 Student opt-in ─────────────────────────────────────────────────────────
def test_students_are_hidden_until_they_opt_in(client, tokens):
    r = _register(client, "optin.student@utdallas.edu", role="student")
    h, sid = _h(r), r.json()["user"]["id"]
    me = client.get("/api/match/me", headers=h).json()
    assert me["open_to_match"] is False and me["needs_match_consent"] is True
    assert "Grades or GPA" in me["employer_never_sees"] and "Your graduation term" in me["employer_sees"]

    def visible():
        talent = client.get("/api/match/employer/talent", headers=tokens["employer"]).json()["results"]
        cands = client.get(f"/api/match/employer/jobs/{_first_job(client, tokens['employer'])}/candidates",
                           headers=tokens["employer"]).json()["candidates"]
        return sid in [x["student"]["id"] for x in talent], sid in [x["student"]["id"] for x in cands]

    assert visible() == (False, False)
    # an employer can't shortlist a student who hasn't opted in
    jid = _first_job(client, tokens["employer"])
    assert client.post(f"/api/match/employer/jobs/{jid}/candidates/{sid}", headers=tokens["employer"],
                       json={"status": "shortlisted"}).status_code == 404

    # saving the headline alone is not consent
    client.put("/api/match/me", headers=h, json={"headline": "MSBA"})
    assert client.get("/api/match/me", headers=h).json()["needs_match_consent"] is True

    client.put("/api/match/me", headers=h, json={"open_to_match": True, "graduation_term": "Spring 2027"})
    me = client.get("/api/match/me", headers=h).json()
    assert me["open_to_match"] is True and me["needs_match_consent"] is False and me["headline"] == "MSBA"
    assert visible() == (True, True)
    cand = next(c for c in client.get(f"/api/match/employer/jobs/{jid}/candidates", headers=tokens["employer"]).json()["candidates"]
                if c["student"]["id"] == sid)
    assert cand["student"]["graduation_term"] == "Spring 2027" and "grade" not in str(cand["student"]).lower()

    client.put("/api/match/me", headers=h, json={"open_to_match": False})
    me = client.get("/api/match/me", headers=h).json()
    assert me["open_to_match"] is False and me["needs_match_consent"] is False  # answered: don't ask again
    assert visible() == (False, False)


# ── 1.2 Company verification ───────────────────────────────────────────────────
def test_domain_helpers():
    assert companysvc.website_domain("https://www.Acme.com/careers") == "acme.com"
    assert companysvc.website_domain("acme.com") == "acme.com"
    assert companysvc.domains_match("careers.acme.com", "acme.com") and not companysvc.domains_match("acme.co", "acme.com")
    assert companysvc.is_free_email("someone@GMAIL.com") and not companysvc.is_free_email("hr@acme.com")
    c = Company(name="Google", website="https://google.com", email_domain="hacker.io")
    assert [f["code"] for f in companysvc.flags(c)] == ["domain_mismatch"]
    c = Company(name="Google", website=None, email_domain="gmail.com")
    assert [f["code"] for f in companysvc.flags(c)] == ["no_website", "free_email"]


def test_employer_signup_checks_and_approval(client, tokens):
    assert _register(client, "recruiter@gmail.com", company="Acme", company_website="acme.com").status_code == 400
    assert _register(client, "recruiter@acme-corp.com").status_code == 400  # company name required
    r = _register(client, "lee@acme-corp.com", company="Acme Corp", company_website="https://www.google.com")
    assert r.status_code == 201, r.text
    h, user = _h(r), r.json()["user"]
    assert user["company_status"] == "pending" and user["company"] == "Acme Corp"

    # pending: no students, no posting, no graph names
    for path in ("/api/match/employer/jobs", "/api/match/employer/talent", "/api/match/employer/pipeline"):
        res = client.get(path, headers=h)
        assert res.status_code == 403 and "waiting for approval" in res.json()["detail"]
    assert client.post("/api/match/employer/jobs", headers=h, json={"title": "Analyst"}).status_code == 403
    graph = client.get("/api/graph/map", headers=h).json()
    assert not [n for n in graph["nodes"] if n["type"] == "student"]

    # a colleague can't create a second copy of the company
    dup = _register(client, "kim@acme-corp.com", company="ACME")
    assert dup.status_code == 409 and "invite you" in dup.json()["detail"]

    # the admin is told, and sees why to look twice
    notes = client.get("/api/notifications", headers=tokens["admin"]).json()
    assert any("Acme Corp" in n["title"] for n in (notes["items"] if isinstance(notes, dict) else notes))
    rows = client.get("/api/companies?status=pending", headers=tokens["admin"]).json()
    acme = next(c for c in rows if c["id"] == user["company_id"])
    assert [f["code"] for f in acme["flags"]] == ["domain_mismatch"] and acme["members"][0]["email"] == "lee@acme-corp.com"
    assert client.get("/api/companies", headers=tokens["employer"]).status_code == 403

    assert client.patch(f"/api/companies/{acme['id']}", headers=tokens["admin"], json={"status": "approved"}).json()["status"] == "approved"
    assert client.get("/api/auth/me", headers=h).json()["company_status"] == "approved"
    assert client.post("/api/match/employer/jobs", headers=h, json={"title": "Data Analyst", "description": "SQL, Python"}).status_code == 201


def test_admin_created_employer_is_approved(client, tokens):
    r = client.post("/api/admin/users", headers=tokens["admin"], json={"full_name": "Free Mail", "email": "owner@yahoo.com",
                                                                        "role": "employer", "password": PW, "company": "Family Bakery"})
    assert r.status_code == 201
    login = client.post("/api/auth/login", json={"email": "owner@yahoo.com", "password": PW}).json()
    assert login["user"]["company_status"] == "approved"
    assert client.get("/api/match/employer/jobs", headers={"Authorization": f"Bearer {login['token']}"}).status_code == 200


# ── 1.5 Teammates ──────────────────────────────────────────────────────────────
def test_teammate_invites(client, tokens):
    r = _register(client, "owner@teamco.com", company="TeamCo", company_website="teamco.com")
    h, cid = _h(r), r.json()["user"]["company_id"]
    assert client.post("/api/companies/me/invites", headers=h, json={"email": "mate@teamco.com"}).status_code == 403  # pending
    client.patch(f"/api/companies/{cid}", headers=tokens["admin"], json={"status": "approved"})

    assert client.post("/api/companies/me/invites", headers=h, json={"email": "mate@other.com"}).status_code == 400
    assert client.post("/api/companies/me/invites", headers=h, json={"email": "mate@gmail.com"}).status_code == 400
    assert client.post("/api/companies/me/invites", headers=h, json={"email": "student@cometiq.app"}).status_code in (400, 409)
    inv = client.post("/api/companies/me/invites", headers=h, json={"email": "Mate@TeamCo.com"})
    assert inv.status_code == 201, inv.text
    mine = client.get("/api/companies/me", headers=h).json()
    assert mine["can_invite"] and [i["email"] for i in mine["invites"]] == ["mate@teamco.com"] and "flags" not in mine

    token = _invite_token("mate@teamco.com")
    assert client.get(f"/api/companies/invites/{token}").json() == {"email": "mate@teamco.com", "company": "TeamCo",
                                                                     "organization": "The University of Texas at Dallas"}
    assert client.post("/api/companies/invites/accept", json={"token": token, "full_name": "Mate", "password": PW}).status_code == 400  # terms
    acc = client.post("/api/companies/invites/accept", json={"token": token, "full_name": "Mate One", "password": PW, "accept_terms": True})
    assert acc.status_code == 201 and acc.json()["user"]["company_status"] == "approved" and acc.json()["user"]["role"] == "employer"
    assert client.get("/api/match/employer/jobs", headers=_h(acc)).status_code == 200  # no second approval
    assert client.post("/api/companies/invites/accept", json={"token": token, "full_name": "Mate Two", "password": PW,
                                                              "accept_terms": True}).status_code == 400  # single use
    assert client.get("/api/companies/me", headers=h).json()["member_count"] == 2

    # admin exception for free email providers; revoking an invite
    client.patch(f"/api/companies/{cid}", headers=tokens["admin"], json={"allow_free_email": True})
    gm = client.post("/api/companies/me/invites", headers=h, json={"email": "contractor@gmail.com"}).json()
    assert client.delete(f"/api/companies/me/invites/{gm['id']}", headers=h).json() == {"ok": True}
    assert client.get(f"/api/companies/invites/{_invite_token('contractor@gmail.com')}").status_code == 400


# ── 1.3 Delete and merge ───────────────────────────────────────────────────────
def test_merge_and_delete_companies(client, tokens):
    a = _register(client, "one@dupe-a.com", company="Dupe Inc")
    b = _register(client, "two@dupe-b.com", company="Dupe Incorporated")
    ca, cb = a.json()["user"]["company_id"], b.json()["user"]["company_id"]
    for cid in (ca, cb):
        client.patch(f"/api/companies/{cid}", headers=tokens["admin"], json={"status": "approved"})
    client.post("/api/match/employer/jobs", headers=_h(b), json={"title": "BI Analyst", "description": "SQL"})

    assert client.post(f"/api/companies/{cb}/merge", headers=tokens["admin"], json={"into_id": cb}).status_code == 400
    m = client.post(f"/api/companies/{cb}/merge", headers=tokens["admin"], json={"into_id": ca}).json()
    assert m["moved_accounts"] == 1 and m["into"]["member_count"] == 2 and m["into"]["job_count"] == 1
    assert client.get("/api/auth/me", headers=_h(b)).json()["company"] == "Dupe Inc"
    with SessionLocal() as db:
        assert db.get(Company, cb) is None
        assert {j.company for j in db.scalars(select(Job).where(Job.employer_id == b.json()["user"]["id"]))} == {"Dupe Inc"}

    spam = _register(client, "ceo@spam-co.biz", company="Google")
    sh, scid = _h(spam), spam.json()["user"]["company_id"]
    client.patch(f"/api/companies/{scid}", headers=tokens["admin"], json={"status": "approved"})
    jid = client.post("/api/match/employer/jobs", headers=sh, json={"title": "Analyst", "description": "SQL"}).json()["id"]
    st = client.get("/api/match/me", headers=tokens["student"])  # demo student has opted in
    assert st.status_code == 200
    client.post(f"/api/match/jobs/{jid}/apply", headers=tokens["student"], json={})
    d = client.delete(f"/api/companies/{scid}", headers=tokens["admin"]).json()
    assert d == {"deleted": "Google", "accounts": 1, "jobs": 1}
    with SessionLocal() as db:
        assert db.get(Job, jid) is None and db.get(Company, scid) is None
        assert not db.scalars(select(Application).where(Application.job_id == jid)).all()
        assert not db.scalars(select(User).where(User.email == "ceo@spam-co.biz")).all()
    assert client.get("/api/auth/me", headers=sh).status_code == 401


# ── 1.4 One eligibility rule ───────────────────────────────────────────────────
def test_eligibility_rule():
    assert eligibility([1.0, 0.6], 40) == "eligible"
    assert eligibility([1.0, 0.5], 50) == "strong"
    assert eligibility([1.0, 0.3], 90) is None  # a must-have skill below half level
    assert eligibility([], 10) == "eligible"  # no must-haves


def test_strong_fit_requires_every_must_have():
    assert fit_label(73) == "Strong fit" and fit_label(73, eligible=False) == "Good fit"
    assert fit_label(45, eligible=False) == "Stretch" and fit_label(10) == "Low fit"


def test_candidates_report_eligibility(client, tokens):
    jid = _first_job(client, tokens["employer"])
    full = client.get(f"/api/match/employer/jobs/{jid}/candidates", headers=tokens["employer"]).json()
    assert set(full["eligibility_rule"]) == {"eligible", "strong"}
    for c in full["candidates"]:
        assert c["eligibility"] in ("strong", "eligible", None)
        # the fit label and eligibility tell the same story
        assert bool(c["missing_required"]) == (c["eligibility"] is None)
        if c["label"] == "Strong fit":
            assert c["eligibility"] == "strong"
        if c["eligibility"] is None and c["score"] >= 70:
            assert c["label"] == "Good fit"
        if c["eligibility"] == "strong":
            assert c["score"] >= 50 and c["eligibility_label"] == "Strong eligible"
    assert full["counts"]["eligible"] == sum(1 for c in full["candidates"] if c["eligibility"])
    only = client.get(f"/api/match/employer/jobs/{jid}/candidates?eligible_only=true", headers=tokens["employer"]).json()
    assert all(c["eligibility"] or c["application"] for c in only["candidates"])
    jobs = client.get("/api/match/jobs", headers=tokens["student"]).json()["items"]
    assert all("eligibility" in j for j in jobs)
    assert not [j for j in jobs if j["label"] == "Strong fit" and not j["eligibility"]]
