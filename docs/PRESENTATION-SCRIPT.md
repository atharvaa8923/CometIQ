# CometIQ: what to say to the professor (5–7 minutes)

Live site: **https://cometiq.vercel.app**

---

## 1. The one-line answer

> "CometIQ checks whether our courses teach the skills employers are actually asking for, and helps faculty, students and employers act on it."

## 2. The problem (30 seconds)

> "Job postings change every semester, but syllabi change slowly. Right now nobody can easily answer three questions:
> - Which in-demand skills does a course actually teach?
> - Where are the gaps in a program?
> - Can a student prove they have a skill, beyond a line on a resume?
>
> CometIQ answers all three with evidence."

## 3. What it does: four parts (1–2 minutes)

> "It has four modules that share one connected set of data: **job postings → skills → courses → programs → students → employers**."

| Module | Who uses it | In simple words |
|---|---|---|
| **CometGap** | Faculty | Upload a syllabus, or import it from Canvas. CometIQ compares it with real job postings and shows which skills are covered, partly covered or missing, with the exact sentence from the syllabus as evidence. Faculty review each finding and record a decision. |
| **CometForge** | Faculty | Drafts an improved syllabus that closes the gaps. Faculty edit and approve it. |
| **CometPath** | Students | Plans their courses semester by semester toward a career goal; an advisor approves the plan. |
| **CometMatch** | Students and employers | Matches students to jobs based on **faculty-verified skills**, not self-claimed ones. Students get badges they can add to LinkedIn. |

> "For the dean there is a **program scorecard**, a **curriculum map**, and an **AACSB accreditation report** that is assembled automatically."

## 4. How it works, simply (1 minute)

> "Step by step:
> 1. CometIQ collects job postings, for example from Handshake, and finds the skills in them, such as SQL, Python or Tableau.
> 2. It reads a syllabus and finds the same skills in it.
> 3. It gives a **coverage score**. If the course comes from Canvas, a skill only counts as taught if it is actually **graded**, meaning at least 5% of the grade.
> 4. **Faculty stay in control.** The score is a starting point; faculty confirm or correct each finding and write down what they will do.
> 5. Every report is **versioned**, so we can compare this semester with last semester and explain why the score changed."

> "AI (Claude) helps write summaries and syllabus drafts, but the core analysis works without AI, so it is transparent and repeatable."

## 5. How it is built (1 minute)

> "It is a normal modern web app in two halves."

| Part | What it is | Where it runs |
|---|---|---|
| **Frontend** (what you see) | **React** with **TypeScript**, built with **Vite** and styled with **Tailwind CSS** | **Vercel** |
| **Backend** (the logic) | **Python** with **FastAPI**; **SQLAlchemy** for the database; a background job queue for slow work | **Railway** |
| **Database** | **PostgreSQL** | **Railway** |
| **AI** | **Claude** (Anthropic), and **LangGraph** for the "Ask CometIQ" assistant | Called from the backend |

> "The browser only talks to the Vercel address. Vercel forwards data requests to the Railway backend, and the backend talks to the database."

**University connections, built and ready to switch on:**
- UTD **NetID** sign-in;
- **Canvas** import, plus a CometIQ page inside every Canvas course;
- **Handshake** job postings;
- **Open Badges** and **LinkedIn**.

**Quality:**
- 139 automated tests;
- accessibility checks (WCAG 2.1 AA);
- privacy controls: consent, data export, account deletion;
- load-tested at about 100 requests per second.

## 6. What we are doing now (30 seconds)

> "It is deployed as a **pilot for faculty and students**: no demo data, and advisors and employers come later. Next steps:
> 1. Faculty and students create accounts with a join code; faculty try it on real syllabi.
> 2. UTD IT connects NetID sign-in and a Canvas test course; we have prepared the exact requests.
> 3. We run one real course end to end and fix what we learn.
> 4. Then we open it to students and employers."

## 7. Live demo (2 minutes)

1. Open **https://cometiq.vercel.app** and sign in as the administrator.
2. **Organization:** show the join code faculty use to register.
3. As faculty, go to **CometGap → Analyze a syllabus**, paste a short syllabus, and show the report:
   - covered, partial and missing skills;
   - the evidence quote for each skill;
   - the faculty review panel.
4. **Curriculum:** show the program scorecard and the **AACSB report** tab.

> Tip: practise once tonight, so you know which syllabus text to paste.

## 8. Likely questions and short answers

| Question | Answer |
|---|---|
| Where do the job postings come from? | Handshake exports, public job feeds (Adzuna, USAJobs) and curated lists. Each report records exactly which postings it used. |
| Is the score reliable? | It is a starting point. Faculty confirm or correct every skill, and their decisions are saved with their name and reason. The method is versioned, so old reports can be reproduced exactly. |
| Does it need AI? | No. AI only helps with writing. The analysis is rule-based and transparent. |
| What about student privacy? | Students give consent, can download or delete their data, and employers only see students who opt in. Employers can't join the pilot yet. |
| How does it help accreditation? | It builds the AACSB assurance-of-learning report from the curriculum map, graded work, assessment results and faculty actions. It exports to Word or PDF. |
| What does it cost to run? | About $5 a month on Railway during the pilot. Vercel has a free tier, though a university deployment may need a paid plan. |
| What is next? | NetID and Canvas through UTD IT, one real course end to end, then advisors and employers. |
