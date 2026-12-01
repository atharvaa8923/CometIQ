"""Companies: sign-up and admin approval, job upload, must-have skills and filters, activity log, admin recruiting view."""
import io

from sqlalchemy import select

from app.db import SessionLocal

JD = """Junior Data Analyst
Lone Star Analytics · Dallas, TX

We are hiring a Junior Data Analyst to build dashboards and reports.
Requirements:
- Strong SQL (joins, aggregation)
- Python for data cleaning (pandas)
- Tableau dashboards
Nice to have: Excel modeling, statistics.
"""


def _company(client, name="Acme Insights", email="recruiter@acme-insights.com"):
    r = client.post("/api/auth/register-company", json={"company_name": name, "website": "https://acme-insights.com",
                                                          "full_name": "Riley Recruiter", "email": email,
                                                          "password": "Recruiter-Pass-2026", "accept_terms": True})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}, r.json()["user"]


def _company_id(client, adm, name):
    return next(c["id"] for c in client.get("/api/admin/companies", headers=adm).json() if c["name"] == name)


def test_company_signup_waits_for_approval(client, tokens):
    adm = tokens["admin"]
    h, user = _company(client)
    assert user["role"] == "employer" and user["company_account"] == {"name": "Acme Insights", "status": "pending"}
    for method, path in (("GET", "/api/match/employer/jobs"), ("GET", "/api/match/employer/talent"), ("POST", "/api/match/employer/extract")):
        r = client.request(method, path, headers=h, json={"title": "x"} if method == "POST" else None)
        assert r.status_code == 403 and "waiting for approval" in r.json()["detail"], (path, r.text)
    assert "students" not in client.get("/api/search?q=jordan", headers=h).json()["results"]
    # the admin is told and approves
    notes = client.get("/api/notifications", headers=adm).json()
    items = notes if isinstance(notes, list) else notes.get("items", [])
    assert any("Acme Insights" in n["title"] for n in items)
    cid = _company_id(client, adm, "Acme Insights")
    assert client.post(f"/api/admin/companies/{cid}/status", headers=adm, json={"status": "approved"}).json()["status"] == "approved"
    assert client.get("/api/match/employer/jobs", headers=h).status_code == 200
    assert client.get("/api/auth/me", headers=h).json()["company_account"]["status"] == "approved"
    assert client.get("/api/admin/companies", headers=tokens["faculty"]).status_code == 403


def test_join_code_employers_are_pending_too(client, tokens):
    r = client.post("/api/auth/register", json={"email": "hr@joincode-co.com", "password": "Join-Code-Pass-1", "full_name": "HR Person",
                                                 "role": "employer", "join_code": "COMET-UTD", "company": "JoinCode Co", "accept_terms": True})
    assert r.status_code == 201 and r.json()["user"]["company_account"]["status"] == "pending"
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/match/employer/jobs", headers=h).status_code == 403


def test_upload_post_and_rank_with_must_haves_and_filters(client, tokens):
    from app.models import Program, User

    adm, stu = tokens["admin"], tokens["student"]
    h, _ = _company(client, "Rank Co", "talent@rank-co.com")
    client.post(f"/api/admin/companies/{_company_id(client, adm, 'Rank Co')}/status", headers=adm, json={"status": "approved"})

    # upload a job description: title and skills are proposed, nothing saved yet
    p = client.post("/api/match/employer/parse-job", headers=h, files={"file": ("jd.txt", io.BytesIO(JD.encode()), "text/plain")}).json()
    assert p["title"] == "Junior Data Analyst" and {"SQL", "Python", "Tableau"} <= {s["name"] for s in p["skills"]}
    from docx import Document

    d = Document()
    for line in JD.splitlines():
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    pw = client.post("/api/match/employer/parse-job", headers=h, files={"file": ("jd.docx", io.BytesIO(buf.getvalue()),
                     "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}).json()
    assert pw["title"] == "Junior Data Analyst" and "SQL" in {s["name"] for s in pw["skills"]}
    bad = client.post("/api/match/employer/parse-job", headers=h, files={"file": ("x.txt", io.BytesIO(b"hi"), "text/plain")})
    assert bad.status_code in (400, 422)   # too short to be a job description

    # rank first without must-haves, to learn what the demo student has
    skills = [{"name": s["name"], "importance": s["importance"], "must_have": False} for s in p["skills"]]
    job = client.post("/api/match/employer/jobs", headers=h, json={"title": p["title"], "description": p["description"], "skills": skills}).json()
    jid = job["id"]
    base = client.get(f"/api/match/employer/jobs/{jid}/candidates", headers=h).json()
    me = client.get("/api/auth/me", headers=stu).json()
    row = next(c for c in base["candidates"] if c["student"]["id"] == me["id"])
    assert row["eligible"] and base["must_have"] == []
    has = [x["skill"] for x in row["matched"] + row["partial"] if x["level"] >= 0.5]
    lacks = [x["skill"] for x in row["missing"]]
    assert has, "the demo student should have at least one of the job's skills"

    # must-have a skill the student has → eligible; must-have one they lack → not eligible, and filtered out on request
    skills_ok = [s | {"must_have": s["name"] == has[0]} for s in skills]
    client.put(f"/api/match/employer/jobs/{jid}", headers=h, json={"title": p["title"], "description": p["description"], "skills": skills_ok})
    r = client.get(f"/api/match/employer/jobs/{jid}/candidates", headers=h).json()
    assert r["must_have"] == [has[0]] and next(c for c in r["candidates"] if c["student"]["id"] == me["id"])["eligible"]
    if lacks:
        skills_no = [s | {"must_have": s["name"] in (has[0], lacks[0])} for s in skills]
        client.put(f"/api/match/employer/jobs/{jid}", headers=h, json={"title": p["title"], "description": p["description"], "skills": skills_no})
        r = client.get(f"/api/match/employer/jobs/{jid}/candidates", headers=h).json()
        mine = next(c for c in r["candidates"] if c["student"]["id"] == me["id"])
        assert not mine["eligible"] and mine["missing_must_have"] == [lacks[0]]
        only = client.get(f"/api/match/employer/jobs/{jid}/candidates?only_eligible=true", headers=h).json()
        assert all(c["eligible"] for c in only["candidates"]) and me["id"] not in {c["student"]["id"] for c in only["candidates"]}
        client.put(f"/api/match/employer/jobs/{jid}", headers=h, json={"title": p["title"], "description": p["description"], "skills": skills_ok})

    # filters: graduation term, program, STEM
    prof = client.get("/api/path/profile", headers=stu).json()
    client.put("/api/path/profile", headers=stu, json={k: prof[k] for k in ("program_id", "concentration_id", "career_goal", "start_term",
                                                                          "credits_per_term", "include_summer")} | {"expected_graduation": "Spring 2027"})
    ids = lambda q: {c["student"]["id"] for c in client.get(f"/api/match/employer/jobs/{jid}/candidates{q}", headers=h).json()["candidates"]}  # noqa: E731
    assert me["id"] in ids("?graduating_by=Fall%202027") and me["id"] not in ids("?graduating_by=Fall%202026")
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.id == me["id"]))
        other = db.scalar(select(Program.id).where(Program.org_id == u.org_id, Program.id != prof["program_id"]))
        stem = db.get(Program, prof["program_id"]).is_stem if prof["program_id"] else False
    if prof["program_id"]:
        assert me["id"] in ids(f"?program_id={prof['program_id']}") and me["id"] not in ids(f"?program_id={other}")
        assert (me["id"] in ids("?stem_only=true")) == stem
    # saving the profile without the field keeps the graduation term
    client.put("/api/path/profile", headers=stu, json={k: prof[k] for k in ("program_id", "concentration_id", "career_goal", "start_term",
                                                                          "credits_per_term", "include_summer")})
    assert client.get("/api/path/profile", headers=stu).json()["expected_graduation"] == "Spring 2027"

    # activity: a view (once per day), a shortlist; the student sees the company, the admin sees everything
    client.post(f"/api/match/employer/jobs/{jid}/candidates/{me['id']}/explain", headers=h)
    client.post(f"/api/match/employer/jobs/{jid}/candidates/{me['id']}/explain", headers=h)
    client.post(f"/api/match/employer/jobs/{jid}/candidates/{me['id']}", headers=h, json={"status": "shortlisted"})
    interest = client.get("/api/match/me/interest", headers=stu).json()
    mine = [i for i in interest if i["company"] == "Rank Co"]
    assert [i["action"] for i in mine] == ["shortlisted", "viewed"] and all(i["job"] == "Junior Data Analyst" for i in mine)
    assert "recruiter" not in str(mine[0]).lower()
    with SessionLocal() as db:   # the student was told once that Rank Co looked at them
        from app.models import Notification
        seen = db.scalars(select(Notification.title).where(Notification.user_id == me["id"], Notification.kind == "match.viewed")).all()
        assert seen.count("Rank Co viewed your profile") == 1

    rec = client.get("/api/admin/recruiting", headers=adm).json()
    assert rec["summary"]["shortlisted"] >= 1 and rec["summary"]["students_reached"] >= 1
    jrow = next(j for j in rec["jobs"] if j["id"] == jid)
    assert jrow["company"] == "Rank Co" and jrow["must_have"] == [has[0]] and jrow["pipeline"]["shortlisted"] == 1
    assert any(a["company"] == "Rank Co" and a["action"] == "shortlisted" and a["student"] for a in rec["activity"])
    co = next(c for c in client.get("/api/admin/companies", headers=adm).json() if c["name"] == "Rank Co")
    assert co["jobs"] == 1 and co["shortlisted"] == 1 and co["students_viewed"] == 1
    x = client.get("/api/admin/recruiting.xlsx", headers=adm)
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["Companies", "Jobs", "Activity"] and any(r[0].value == "Rank Co" for r in wb["Jobs"].iter_rows(min_row=2))


def test_suspending_a_company_cuts_access_and_closes_its_jobs(client, tokens):
    adm = tokens["admin"]
    h, _ = _company(client, "Pause Co", "hr@pause-co.com")
    cid = _company_id(client, adm, "Pause Co")
    client.post(f"/api/admin/companies/{cid}/status", headers=adm, json={"status": "approved"})
    jid = client.post("/api/match/employer/jobs", headers=h, json={"title": "Analyst", "description": "SQL and Excel reporting"}).json()["id"]
    assert client.post(f"/api/admin/companies/{cid}/status", headers=adm, json={"status": "suspended"}).status_code == 400   # needs a reason
    client.post(f"/api/admin/companies/{cid}/status", headers=adm, json={"status": "suspended", "note": "Unverified recruiter"})
    r = client.get("/api/match/employer/jobs", headers=h)
    assert r.status_code == 403 and "suspended" in r.json()["detail"]
    from app.models import Job

    with SessionLocal() as db:
        assert db.get(Job, jid).is_open is False


def test_deleting_a_student_removes_their_company_activity(client, tokens):
    from app.models import EmployerActivity

    adm = tokens["admin"]
    h, _ = _company(client, "Erase Co", "hr@erase-co.com")
    client.post(f"/api/admin/companies/{_company_id(client, adm, 'Erase Co')}/status", headers=adm, json={"status": "approved"})
    r = client.post("/api/auth/register", json={"email": "leaving.student@utdallas.edu", "password": "Leaving-Pass-123", "full_name": "Leaving Student",
                                                 "role": "student", "join_code": "COMET-UTD", "accept_terms": True}).json()
    sh, sid = {"Authorization": f"Bearer {r['token']}"}, r["user"]["id"]
    jid = client.post("/api/match/employer/jobs", headers=h, json={"title": "Analyst", "description": "SQL reporting"}).json()["id"]
    client.post(f"/api/match/employer/jobs/{jid}/candidates/{sid}", headers=h, json={"status": "shortlisted"})
    assert client.get("/api/match/me/interest", headers=sh).json()
    assert client.get("/api/privacy/export", headers=sh).json()["company_interest"]
    client.post("/api/privacy/delete-account", headers=sh, json={"password": "Leaving-Pass-123", "confirm": "DELETE"})
    with SessionLocal() as db:
        assert not db.scalars(select(EmployerActivity).where(EmployerActivity.student_id == sid)).first()
