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
| LLM | mock responses | Groq (free) or Claude API |
| Live interview | browser speech APIs | LiveKit Cloud + `agent.py` |

The app runs end to end with no keys at all. Each key you add switches one piece to the real service.

## Run it

Backend (Python 3.11):

```bash
cd backend
uv venv --python 3.11 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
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

Check what's switched on: http://localhost:8000/api/health

## Accounts to create

1. **Groq** (LLM, free): console.groq.com > API Keys. Put it in `GROQ_API_KEY`.
   A Claude Pro subscription does not include API access; the Claude API is billed separately at console.anthropic.com. To use it, set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`.
2. **Supabase** (database + object store, free tier): new project, then
   - Connect > Session pooler connection string, put it in `DATABASE_URL` with `postgresql+psycopg://` at the front. Tables are created on first start.
   - Storage > New bucket `resumes` (private). Project Settings > API > `service_role` key into `SUPABASE_SERVICE_KEY`, project URL into `SUPABASE_URL`, and set `STORAGE_BACKEND=supabase`.
3. **LiveKit Cloud** (live interview, free plan): cloud.livekit.io > new project > Settings > API keys. Fill `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`. Speech-to-text and text-to-speech run through LiveKit Inference on the same account, so there are no extra speech keys.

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
