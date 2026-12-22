"""Roadmap section 2: 'Was this ranking useful?' feedback, stage tracking and the pilot report."""
import io
import re

from openpyxl import load_workbook
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Application

PW = "password123"


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _employer(client, tokens, email, company):
    client.post("/api/admin/users", headers=tokens["admin"], json={"full_name": "Pilot Recruiter", "email": email, "role": "employer",
                                                                    "password": PW, "company": company})
    return _h(client.post("/api/auth/login", json={"email": email, "password": PW}).json()["token"])


def _student(client, email, opt_in=True):
    r = client.post("/api/auth/register", json={"full_name": "Pilot Student", "email": email, "password": PW, "role": "student",
                                                "join_code": "COMET-UTD", "accept_terms": True}).json()
    h = _h(r["token"])
    if opt_in is not None:
        client.put("/api/match/me", headers=h, json={"open_to_match": opt_in})
    return h, r["user"]["id"]


def test_ranking_feedback(client, tokens):
    h = _employer(client, tokens, "rater@pilotco.com", "PilotCo")
    jid = client.post("/api/match/employer/jobs", headers=h, json={"title": "Pilot Analyst", "description": "SQL, Python"}).json()["id"]
    url = f"/api/match/employer/jobs/{jid}/ranking-feedback"
    assert client.get(url, headers=h).json() == {"rating": None, "comment": None}
    assert client.put(url, headers=h, json={"rating": 0}).status_code == 422
    assert client.put(url, headers=h, json={"rating": 6}).status_code == 422
    assert client.put(url, headers=h, json={"rating": 4, "comment": "  Top 3 were right  "}).json()["comment"] == "Top 3 were right"
    assert client.put(url, headers=h, json={"rating": 5}).json()["rating"] == 5  # answering again updates it
    assert client.get(url, headers=h).json()["rating"] == 5
    assert client.put(url, headers=tokens["employer"], json={"rating": 1}).status_code == 404  # not their job
    assert client.put(url, headers=tokens["student"], json={"rating": 1}).status_code == 403
    exported = client.get("/api/privacy/export", headers=h).json()
    assert [f["rating"] for f in exported["ranking_feedback"]] == [5]


def test_stages_are_kept_after_rejection(client, tokens):
    h = _employer(client, tokens, "stages@stageco.com", "StageCo")
    jid = client.post("/api/match/employer/jobs", headers=h, json={"title": "Stage Analyst", "description": "SQL"}).json()["id"]
    _, sid = _student(client, "stages.student@utdallas.edu")
    for status in ("shortlisted", "interview", "rejected"):
        assert client.post(f"/api/match/employer/jobs/{jid}/candidates/{sid}", headers=h, json={"status": status}).status_code == 200
    with SessionLocal() as db:
        a = db.scalar(select(Application).where(Application.job_id == jid, Application.student_id == sid))
        assert a.status == "rejected" and a.shortlisted_at and a.interview_at and not a.offer_at
    # jumping straight to hired marks every earlier stage
    _, sid2 = _student(client, "stages.hired@utdallas.edu")
    client.post(f"/api/match/employer/jobs/{jid}/candidates/{sid2}", headers=h, json={"status": "hired"})
    with SessionLocal() as db:
        a = db.scalar(select(Application).where(Application.job_id == jid, Application.student_id == sid2))
        assert a.shortlisted_at and a.interview_at and a.offer_at and a.hired_at


def test_pilot_report_and_exports(client, tokens):
    h = _employer(client, tokens, "report@reportco.com", "ReportCo")
    jid = client.post("/api/match/employer/jobs", headers=h, json={"title": "Report Analyst", "description": "SQL, Python, Tableau"}).json()["id"]
    sh, s1 = _student(client, "report.in@utdallas.edu", opt_in=True)
    _, s2 = _student(client, "report.out@utdallas.edu", opt_in=False)
    _student(client, "report.unasked@utdallas.edu", opt_in=None)
    client.post(f"/api/match/employer/jobs/{jid}/candidates/{s1}", headers=h, json={"status": "shortlisted"})
    assert client.post(f"/api/match/jobs/{jid}/apply", headers=sh, json={}).json()["status"] == "applied"  # accepts the invitation
    client.post(f"/api/match/employer/jobs/{jid}/candidates/{s1}", headers=h, json={"status": "interview"})
    client.put(f"/api/match/employer/jobs/{jid}/ranking-feedback", headers=h, json={"rating": 2, "comment": "Missed our SQL bar"})

    assert client.get("/api/admin/pilot-report", headers=tokens["employer"]).status_code == 403
    r = client.get("/api/admin/pilot-report", headers=tokens["admin"]).json()
    st = r["students"]
    assert st["opted_in"] + (st["total"] - st["opted_in"]) == st["total"] and st["not_answered"] >= 1
    assert st["answered"] + st["not_answered"] == st["total"]
    row = next(j for j in r["jobs"] if j["job_id"] == jid)
    cands = client.get(f"/api/match/employer/jobs/{jid}/candidates", headers=h).json()
    assert row["candidates"] == len(cands["candidates"])  # same people as the recruiter's list
    assert s2 not in [c["student"]["id"] for c in cands["candidates"]]
    assert row["eligible"] == cands["counts"]["eligible"] and row["strong_eligible"] == cands["counts"]["strong_eligible"]
    assert (row["applications"], row["shortlisted"], row["interviews"], row["offers"]) == (1, 1, 1, 0)
    assert (row["rating_avg"], row["rating_count"]) == (2, 1)
    assert {"job": "Report Analyst", "company": "ReportCo", "rating": 2, "comment": "Missed our SQL bar"}.items() <= \
        next(c for c in r["comments"] if c["job"] == "Report Analyst").items()
    t = r["totals"]
    assert t["jobs"] == len(r["jobs"]) and t["interviews"] == sum(j["interviews"] for j in r["jobs"])
    assert r["ranking"]["responses"] == sum(r["ranking"]["distribution"].values()) and r["ranking"]["distribution"]["2"] >= 1

    pdf = client.get("/api/admin/pilot-report/export?format=pdf", headers=tokens["admin"])
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and "attachment" in pdf.headers["content-disposition"]
    assert len(re.findall(rb"/Type\s*/Page[^s]", pdf.content)) == 1  # one page
    xl = client.get("/api/admin/pilot-report/export?format=xlsx", headers=tokens["admin"])
    wb = load_workbook(io.BytesIO(xl.content))
    assert wb.sheetnames == ["Summary", "Jobs", "Ranking comments"]
    assert "Report Analyst" in [c.value for c in wb["Jobs"]["A"]]
    assert client.get("/api/admin/pilot-report/export?format=doc", headers=tokens["admin"]).status_code == 400
