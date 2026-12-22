"""Roadmap 3a: partner companies' must-have skills in CometGap, per course and per program."""
import io

from openpyxl import load_workbook

PW = "password123"
BT = "Bloomberg Terminal"  # no demo partner asks for it and no MSBA course teaches it


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _employer(client, tokens, email, company):
    client.post("/api/admin/users", headers=tokens["admin"], json={"full_name": "Partner Recruiter", "email": email, "role": "employer",
                                                                    "password": PW, "company": company})
    r = client.post("/api/auth/login", json={"email": email, "password": PW}).json()
    return _h(r["token"]), r["user"]["company_id"]


def _job(client, h, title, skills, is_open=True):
    body = {"title": title, "description": "Partner role", "skills": [{"name": n, "importance": i} for n, i in skills.items()]}
    jid = client.post("/api/match/employer/jobs", headers=h, json=body).json()["id"]
    if not is_open:
        assert client.put(f"/api/match/employer/jobs/{jid}", headers=h, json={**body, "is_open": False}).status_code == 200
    return jid


def _skill(r, name):
    return next((s for s in r["skills"] if s["name"] == name), None)


def test_partner_demand_counts_approved_open_must_haves(client, tokens):
    qa, _ = _employer(client, tokens, "pd@quartzco.com", "QuartzCo")
    ba, _ = _employer(client, tokens, "pd@basaltco.com", "Basalt & <Sons>")
    ga, gcid = _employer(client, tokens, "pd@graniteco.com", "GraniteCo")
    _job(client, qa, "Markets Analyst", {BT: "required", "Taxation": "preferred"})
    _job(client, qa, "Old Markets Analyst", {BT: "required"}, is_open=False)  # closed: not counted
    _job(client, ba, "R&D <Analyst>", {BT: "required", "Taxation": "required"})
    _job(client, ga, "Pending Analyst", {BT: "required"})
    assert client.patch(f"/api/companies/{gcid}", headers=tokens["admin"], json={"status": "pending"}).status_code == 200

    r = client.get("/api/gap/partner-demand", headers=tokens["faculty"]).json()
    bt = _skill(r, BT)
    assert (bt["company_count"], bt["job_count"]) == (2, 2)  # not the closed job, not the pending company
    assert bt["companies"] == ["Basalt & <Sons>", "QuartzCo"]
    assert _skill(r, "Taxation")["companies"] == ["Basalt & <Sons>"]  # QuartzCo only prefers it
    assert r["company_count"] >= 5 and bt["company_share"] == round(2 / r["company_count"], 4)
    assert [s["company_count"] for s in r["skills"]] == sorted((s["company_count"] for s in r["skills"]), reverse=True)

    progs = client.get("/api/programs", headers=tokens["faculty"]).json()
    msba = next(p for p in progs if "Business Analytics and Artificial Intelligence" in p["name"])
    p = client.get(f"/api/gap/partner-demand?program_id={msba['id']}", headers=tokens["faculty"]).json()
    pbt = _skill(p, BT)
    assert pbt["program_coverage"] == 0 and not pbt["taught_in"] and p["untaught"] >= 1
    assert pbt["note"].startswith("2 partner companies require Bloomberg Terminal; no course in the program teaches it")
    sql = _skill(p, "SQL")  # all three demo partners require SQL, and BUAN 6320 teaches it
    assert sql["company_count"] >= 3 and sql["program_coverage"] == 1 and "BUAN 6320" in sql["taught_in"]

    assert client.get("/api/gap/partner-demand", headers=tokens["student"]).status_code == 403
    assert client.get("/api/gap/partner-demand", headers=tokens["employer"]).status_code == 403
    assert client.get("/api/gap/partner-demand?program_id=nope", headers=tokens["faculty"]).status_code == 404


def test_course_report_shows_partner_demand(client, tokens):
    h = tokens["faculty"]
    hb, _ = _employer(client, tokens, "pd@obsidianco.com", "ObsidianCo")
    _job(client, hb, "Equity Analyst", {BT: "required"})
    text = ("Investment Analytics. Students build models with Excel and SQL. Week 4: Bloomberg terminal lab. "
            "Week 5: more Bloomberg data pulls for the term project. Final project presentation.")
    r = client.post("/api/gap/syllabi", headers=h, data={"title": "Investment Analytics", "code": "FIN 9998", "target": "Data Analyst", "text": text})
    a = client.get(f"/api/gap/analyses/{r.json()['analysis_id']}", headers=h).json()
    pd = a["partner_demand"]
    assert _skill(pd, BT)["status"] == "covered" and "this course covers it" in _skill(pd, BT)["note"]
    py = _skill(pd, "Python")  # every demo partner requires Python; this syllabus doesn't teach it
    assert py["status"] == "missing" and py["market_demand"] is not None and py["note"].startswith(f"{py['company_count']} partner companies")
    assert sum(pd["counts"].values()) == len(pd["skills"])
    assert "Partner employers:" in a["summary"]
    partner_recs = [x for x in a["recommendations"] if x["source"] == "partner"]
    assert partner_recs and partner_recs[0]["title"].endswith("for partner employers")
    assert a["partner_snapshot"]["company_count"] == pd["company_count"]

    # live: a partner posting after the analysis shows up without re-running it
    _job(client, hb, "Tax Analyst", {"Forensic Accounting": "required"})
    again = client.get(f"/api/gap/analyses/{a['id']}", headers=h).json()["partner_demand"]
    assert _skill(again, "Forensic Accounting")["status"] == "missing"

    xl = load_workbook(io.BytesIO(client.get(f"/api/gap/analyses/{a['id']}/export.xlsx", headers=h).content))
    assert "Partner demand" in xl.sheetnames and BT in [c.value for c in xl["Partner demand"]["A"]]
    pdf = client.get(f"/api/gap/analyses/{a['id']}/export.pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_pdfs_escape_company_and_job_names(client, tokens):
    """Recruiter-entered text goes into reportlab markup: unescaped, '<Sons>' vanished and an unclosed '<' was a 500."""
    hb, _ = _employer(client, tokens, "pd2@basaltco.com", "Basalt & <Sons>")
    jid = _job(client, hb, "R&D <Lead", {BT: "required"})
    client.put(f"/api/match/employer/jobs/{jid}/ranking-feedback", headers=hb, json={"rating": 3, "comment": "<b>ok</b> & fine"})
    assert client.get("/api/admin/pilot-report/export?format=pdf", headers=tokens["admin"]).status_code == 200
    syl = client.get("/api/gap/syllabi", headers=tokens["admin"]).json()[0]
    assert client.get(f"/api/gap/analyses/{syl['latest']['id']}/export.pdf", headers=tokens["admin"]).status_code == 200
