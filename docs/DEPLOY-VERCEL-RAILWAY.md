# Deploy: frontend on Vercel, backend and database on Railway (about 20 minutes)

```
Browser ──> Vercel  (React frontend; forwards /api/* to Railway)
               └──> Railway  (FastAPI backend) ──> Railway PostgreSQL
```

The browser only ever talks to the Vercel address, so sign-in, NetID, Canvas and LTI all work unchanged. Everything you need is in the repository: `frontend/vercel.json`, `railway.json` and `Dockerfile.api`.

**Before you start:**
- The code is in **[212Program/comet_IQ](https://github.com/212Program/comet_IQ)**; both services deploy from its `main` branch.
- Connect your GitHub account in Railway and in Vercel.

## 1. Railway: database and backend (10 minutes)

1. **Create the project.** Railway → **New Project** → **Deploy from GitHub repo** → **212Program/comet_IQ**. Railway finds `railway.json` and builds `Dockerfile.api`.
2. **Add the database.** In the project, **+ New → Database → PostgreSQL**.
3. **Set the variables.** Open the backend service → **Variables** → **Raw Editor**, and paste:

   ```
   DATABASE_URL=${{Postgres.DATABASE_URL}}
   ENV=production
   SEED_DEMO=false
   PILOT_ROLES=admin,faculty,student,employer
   ORG_NAME=The University of Texas at Dallas
   JWT_SECRET=${{secret(48)}}
   SECRETS_KEY=${{secret(48)}}
   BOOTSTRAP_ADMIN_EMAIL=<your UTD email>
   BOOTSTRAP_ADMIN_PASSWORD=<12+ characters; change it after first sign-in>
   APP_URL=https://cometiq.vercel.app
   JOB_SYNC_ENABLED=false
   EMAIL_PROVIDER=log
   LOG_FORMAT=json
   RAILWAY_DOCKERFILE_PATH=Dockerfile.api
   ```

   - `${{secret(48)}}` makes Railway generate the secret. If your editor doesn't accept it, paste 48+ random characters from a password generator.
   - **Never change `SECRETS_KEY` afterwards:** it encrypts stored tokens and the badge-signing key.
   - `APP_URL` is the Vercel address from step 2. Fix it there if Vercel gives you a different one.
4. **Give it a public address.** Open the backend service → **Settings → Networking → Generate Domain**. Railway names it after the service, for example `https://cometiq-api-production.up.railway.app`.

   If that name is taken, use another name, then change the one `destination` line in `frontend/vercel.json` on GitHub to match.
5. **Deploy, then check.** `https://cometiq-api.up.railway.app/api/health` should show `{"status":"ok"}`. The first deploy creates the database tables and the admin account.

## 2. Vercel: frontend (5 minutes)

1. **Import the repository.** Vercel → **Add New → Project** → import **212Program/comet_IQ**.
2. **Set Root Directory to `frontend`.** Vercel reads `frontend/vercel.json`: the Vite build, the `/api` forwarding to Railway, and the security headers.
3. **Name the project `cometiq`** so the address is `https://cometiq.vercel.app`, then **Deploy**.
4. **Sign in** at `https://cometiq.vercel.app/login` with the admin email and password from step 1.
5. **Invite faculty.** Go to **Organization** and copy the join code; faculty use it to register.

If the Vercel address differs, update `APP_URL` in Railway and redeploy the backend.

**Railway settings after 1 December 2026.** Railway stops reading `railway.json` then. The build keeps working, because the variable `RAILWAY_DOCKERFILE_PATH=Dockerfile.api` is set on the service. Set the health check once in the dashboard: backend service → **Settings → Deploy → Healthcheck Path** = `/api/health`.

## 3. Checks and drills (5 minutes)

Run these inside the backend with the Railway CLI. Install it with `npm i -g @railway/cli`, then run `railway login` and `railway link`:

```bash
railway ssh -- python -m app.manage pilot-check      # should end with: READY for faculty
railway ssh -- python -m app.manage deletion-drill   # creates and deletes a throwaway account; proves nothing is left
```

**Restore drill:**
1. Run `railway ssh -- python -m app.manage restore-check --json` and save the output.
2. Restore the latest backup into a separate database. Use Railway's Postgres **Backups** tab where your plan includes backups, or `pg_dump` / `pg_restore` from your computer with the database's `DATABASE_PUBLIC_URL`.
3. Run `restore-check` against the copy with `DATABASE_URL='<copy URL>'` in front of the command. The migration revision and the row counts should match.

## Companies

With `employer` in `PILOT_ROLES`, companies sign up at `/register?as=company` (no join code needed).

1. **Waiting for approval.** A new company waits until an administrator approves it under **Companies**. Until then it sees nothing about students.
2. **Approved.** Once approved, the company:
   - uploads a job description (PDF, Word or text);
   - marks the must-have skills;
   - sees students ranked by verified skills. Only students who chose "Let partner employers find me" are included.
3. **Records.** Every view, shortlist, interview, offer and hire is recorded. Students see which companies looked at them. The **Companies** page shows each job's eligible students, top matches and pipeline, plus the full activity log, with an Excel download.
4. **Suspending.** Suspending a company closes its jobs and removes its access.

Remove `employer` from `PILOT_ROLES` to close company sign-up.

## Notes

- **Costs:**
  - **Railway** bills monthly: Hobby is about $5 plus usage. Database backups depend on the plan.
  - **Vercel's** free Hobby plan is for non-commercial use; a university deployment may need Pro.
- **Uploads:** syllabus files are capped at 10 MB by CometIQ. Vercel forwards them to Railway unchanged.
- **NetID, Canvas and LTI:** in the values in [UTD-IT-REQUEST.md](UTD-IT-REQUEST.md), use the **Vercel** address, for example `https://cometiq.vercel.app/api/auth/sso/callback`. Add the settings under Railway → Variables.
- **Rehearsal:** this setup was rehearsed locally on PostgreSQL in production mode:
  - the backend was started exactly as `Dockerfile.api` starts it;
  - a stand-in applied `vercel.json`'s forwarding and headers;
  - faculty registration, a syllabus upload processed by the background worker, and the report all worked through it, with no errors;
  - in-Canvas pages were frameable by Canvas only, and every other page refused framing.
