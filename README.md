# AIRES

Resume roast, rewrite and spoken mock interviews.

```
frontend/  React + Vite            -> talks to the API, joins LiveKit rooms
backend/   FastAPI (app/)          -> resumes, roasts, rewrites, interviews, history
           agent.py                -> LiveKit interviewer agent (STT -> LLM -> TTS)
```

| Piece | Local default | Production |
| --- | --- | --- |
| Database | SQLite file `backend/aires.db` | Supabase Postgres |
| Object store (original files) | `backend/uploads/` | Supabase Storage bucket |
| LLM | mock responses | Groq  |
| Live interview | browser speech APIs | LiveKit Cloud + `agent.py` |

The app runs end to end with no keys at all. Each key you add switches one piece to the real service.

## Run it

Backend (Python 3.11):

```bash
cd backend
uv venv --python 3.11 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements-dev.txt   # API, interviewer agent and tests
cp .env.example .env
.venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000
```

Frontend (in another terminal):

```bash
cd frontend
node "C:/Program Files/nodejs/node_modules/pnpm/bin/pnpm.cjs" install
node "C:/Program Files/nodejs/node_modules/pnpm/bin/pnpm.cjs" dev
```

`frontend/.env.development` points the app at `http://localhost:8000`. Delete it to go back to front-end-only mock mode.

Interviewer agent (only once LiveKit keys are in `backend/.env`):

```bash
cd backend
.venv/Scripts/python.exe agent.py download-files
.venv/Scripts/python.exe agent.py dev
```



## Downloading the improved resume

Two downloads in the editor (`/improve/edit`):

- **Original layout** (`GET /api/improvements/{id}/original`): the uploaded PDF or DOCX itself with the
  accepted rewrites written in, so the design stays exactly the same. For PDFs (`backend/app/original_edit.py`,
  PyMuPDF) each original line is found on the page, only its text is removed, and the rewrite is drawn in the
  same place, size and colour, using the file's own font when it has every character (and a real space),
  otherwise the closest standard font. A rewrite must fit in the lines the original used (the font may shrink
  slightly); if it doesn't, the original line is kept and listed in `X-Skipped-Lines`. DOCX keeps each
  paragraph's formatting. Legacy `.doc` files and scanned PDFs aren't supported.
- **Simple PDF** (`GET /api/improvements/{id}/pdf`): a clean one-column PDF of the editor page, with every edit.

The editor's sections come from the AI, checked to keep at least 90% of the resume's words; otherwise a
rule-based split (capitalised headings, a trailing date starts an entry, bullet markers, wrapped lines joined).

PyMuPDF is licensed under the AGPL-3.0: fine for this open-source project, but a closed-source product would
need Artifex's commercial licence.

## Authentication

Built from scratch in FastAPI (`backend/app/routers/auth.py`, `security.py`, `auth.py`):

- **Email + password**: Argon2id hashes, constant-time checks against a dummy hash for unknown emails, and
  rate limiting (5 failed logins per email and per IP per 15 minutes).
- **Sessions**: a 15-minute access JWT kept in browser memory, plus a 30-day refresh token in an httpOnly
  cookie scoped to `/api/auth`, stored only as a SHA-256 hash. Refresh tokens rotate on every use; replaying an
  already-rotated token revokes that whole login (theft detection), with a 30-second grace for parallel tabs.
- **Email verification and password reset**: single-use, expiring tokens (24 hours and 1 hour). A reset signs out
  every device. Forgot-password answers the same whether or not the email exists.
- **Google**: server-side authorization code flow with PKCE and a signed state cookie; the ID token is verified
  against Google's keys. A verified Google email links to an existing account with that email.
- **Access rules**: visitors can upload and roast. Improve, PDF export and history need an account; interviews
  also need a verified email. Uploads made before signing in move to the account on first sign-in.

Setup (all in `backend/.env`, see `.env.example`):

1. `JWT_SECRET`: a long random string (required with Postgres).
2. Email: without `SMTP_*` the verification and reset links are printed in the backend console. For Gmail, create
   an app password (Google Account > Security > App passwords) and set `SMTP_HOST=smtp.gmail.com`,
   `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM`.
3. Google: in Google Cloud Console create an OAuth client ID (Web application) with the authorized redirect URI
   `http://localhost:8000/api/auth/google/callback` (plus your production API URL later), then set
   `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. The Google button appears once both are set.

Tests: `cd backend && .venv/Scripts/python -m pytest tests` (18 tests covering sign-up, login, rate limits, token
rotation and reuse, verification, reset and access rules).

## Deploy

| Part | Host | Plan |
|---|---|---|
| Frontend | Vercel | Free |
| API (FastAPI) | Render, Singapore | Free (sleeps after 15 idle minutes) |
| Interviewer agent | LiveKit Cloud | Free (1,000 agent minutes/month) |
| Database + files | Supabase | Free |

The browser only ever talks to the Vercel domain: `frontend/vercel.json` forwards `/api/*` to Render. That keeps the
sign-in cookie first-party (Safari blocks third-party cookies) and means no CORS in production.

**0. Database (recommended).** Create the Supabase project in Singapore (`ap-southeast-1`), next to the API, with a
private `resumes` bucket. Tables are created on first start.

**1. API on Render.** Render > New > Blueprint > pick this repo. It reads `render.yaml` and asks for each secret:
the values from your `backend/.env`. `JWT_SECRET` is generated for you. For `FRONTEND_URL`, `API_URL` and
`CORS_ORIGINS`, enter your Vercel address once you have it (step 3); until then use a placeholder like
`https://example.com`. Check `https://<service>.onrender.com/api/health` shows `"ok": true`.

**2. Point Vercel at Render.** In `frontend/vercel.json`, replace `RENDER-SERVICE-NAME.onrender.com` with your
Render address and push.

**3. Frontend on Vercel.** Vercel > Add New > Project > import this repo, set **Root Directory** to `frontend`,
deploy. `frontend/.env.production` already sets `VITE_API_URL=/`. Then go back to Render and set
`FRONTEND_URL`, `API_URL` and `CORS_ORIGINS` to the Vercel address (e.g. `https://aires.vercel.app`).

**4. Google sign-in.** In the Google OAuth client add the authorized JavaScript origin `https://<vercel-domain>`
and the redirect URI `https://<vercel-domain>/api/auth/google/callback` (Google calls the Vercel domain, which
forwards to Render).

**5. Agent on LiveKit Cloud.**
```powershell
winget install LiveKit.LiveKitCLI
lk cloud auth
cd backend
copy agent.secrets.example agent.secrets   # fill in DATABASE_URL and GROQ_API_KEY
lk agent create --secrets-file agent.secrets
```
`lk agent deploy` ships later changes; `lk agent logs` shows output. Stop any `agent.py dev` running on your own
computer against the same LiveKit project, or interviews may be sent to it instead.

**6. Keep the API awake.** `.github/workflows/keep-awake.yml` calls the health check every 10 minutes, so Render's
free service doesn't sleep (15 idle minutes) and Supabase's free database doesn't pause (7 idle days). In GitHub go
to Settings > Secrets and variables > Actions > Variables and add `HEALTH_URL` =
`https://<vercel-domain>/api/health?deep=true`, then run "Keep API awake" once from the Actions tab. One service
running all month fits in Render's 750 free hours. GitHub can delay scheduled runs by a few minutes at busy times,
and pauses schedules in repos with no commits for 60 days; an outside monitor (cron-job.org, UptimeRobot) on the
same URL is a good backup.

## How the live interview works

1. The browser asks the API to create an interview. The LLM writes questions from the resume, and they're saved to the database.
2. The browser asks for a LiveKit token. The token tells LiveKit to dispatch the `interviewer` agent into that room.
3. `agent.py` loads the interview, then listens (VAD + STT), replies with the LLM and speaks (TTS). It asks the saved questions in order through a `next_question` tool.
4. Each line of the conversation is written to the `interviews.transcript` column and sent to the browser for the transcript panel. Pause, resume and repeat travel as data messages. Typed answers go in as chat.
5. When the interview ends, the browser calls `/score`. The API grades the saved transcript and stores the scorecard.

If LiveKit isn't configured or the room can't be joined, the interview falls back to the browser's built-in speech.

## API

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/api/resume` | multipart `file`; parses text, stores the file |
| GET | `/api/resume/{id}/roast?heat=mild\|spicy\|scorched` | cached per heat, `&fresh=true` to redo |
| GET | `/api/resume/{id}/improve` | returns `improvementId`, rewrites, saved decisions |
| PUT | `/api/improvements/{id}/decisions` | accept/skip choices + edited text |
| POST | `/api/resume/{id}/interview` | `{role, minutes, difficulty}` -> questions |
| POST | `/api/interviews/{id}/token` | LiveKit join token with agent dispatch |
| POST | `/api/interviews/{id}/score` | grades and saves the scorecard |
| GET / DELETE | `/api/history` | everything this browser has run |

Each browser gets an anonymous `X-Client-Id` (in localStorage) so visitors only see their own data. Swap it for real auth when you add accounts.
