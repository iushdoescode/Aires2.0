<div align="center">

# AIRES

**An AI resume coach that roasts your resume, rewrites it line by line, runs a spoken mock interview, and builds an interview-prep plan from real job posts with RAG.**

[**Live demo →**](https://aires2-0.vercel.app)

![React](https://img.shields.io/badge/React_18-20232A?logo=react&logoColor=61DAFB)
![Vite](https://img.shields.io/badge/Vite-646CFF?logo=vite&logoColor=white)
![Framer Motion](https://img.shields.io/badge/Framer_Motion-0055FF?logo=framer&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Python](https://img.shields.io/badge/Python_3.11-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/Postgres-4169E1?logo=postgresql&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-3FCF8E?logo=supabase&logoColor=white)
![LiveKit](https://img.shields.io/badge/LiveKit_Agents-FF6352?logo=webrtc&logoColor=white)
![Groq](https://img.shields.io/badge/Groq_LLM-F55036)
![Voyage AI](https://img.shields.io/badge/Voyage_AI_embeddings-012A4A)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?logo=langchain&logoColor=white)
![Chroma](https://img.shields.io/badge/Chroma_vector_DB-FF6446)
![Vercel](https://img.shields.io/badge/Vercel-000000?logo=vercel&logoColor=white)
![Render](https://img.shields.io/badge/Render-46E3B7?logo=render&logoColor=black)

</div>

---

## Contents

- [What it does](#what-it-does)
- [Tech stack](#tech-stack)
- [Architecture](#architecture)
- [How the main features work](#how-the-main-features-work)
- [Project structure](#project-structure)
- [Run it locally](#run-it-locally)
- [Configuration](#configuration)
- [Tests](#tests)
- [Deploy](#deploy)
- [API reference](#api-reference)
- [License notes](#license-notes)

## What it does

Upload a PDF or Word resume, then pick one of four tools:

| | Feature | What you get |
|---|---|---|
| 🔥 | **Roast** | Blunt, funny feedback at three heat levels (Mild, Spicy, Scorched). Every burn comes with a concrete fix. No account needed. |
| ✍️ | **Improve** | Line-by-line rewrites with stronger verbs and measurable impact. Accept, skip or edit each one, polish the result in a page editor, then download it, **with your original PDF/DOCX design kept intact**. |
| 🎙️ | **Interview** | A real-time voice interview with an AI interviewer. It asks questions built from your resume, follows up on your answers, and gives you a scorecard at the end. |
| 📚 | **Prep for a job** | Paste job descriptions or links for the role you want. A RAG pipeline builds a **skill map** (what employers ask for vs. what your resume shows), a **day-by-day study plan** for your timeframe, and a **question bank** that cites the job-post and resume lines behind each question. Both download as PDFs. |

Plus: email/password and Google sign-in, per-account history, and a playful animated UI with pixel-art mascots.

## Tech stack

| Layer | Technology | Why |
|---|---|---|
| **Frontend** | React 18, Vite, React Router 6 | Fast dev loop, simple client-side routing |
| | Framer Motion | Page and card animations, animated scores, roaming mascots |
| | livekit-client | Joins the WebRTC room for the voice interview |
| **Backend** | FastAPI, Uvicorn, Pydantic Settings | Typed, async-friendly Python API |
| | SQLAlchemy 2 + psycopg 3 | ORM over Postgres (SQLite locally) |
| | pypdf, python-docx | Extract text from uploaded resumes |
| | PyMuPDF | Write accepted rewrites into the original PDF in place |
| | ReportLab | Generate the clean "simple PDF" export |
| **AI** | Groq (`openai/gpt-oss-120b`), JSON mode | Roasts, rewrites, interview questions, scoring, resume structuring |
| | Anthropic Claude (optional provider) | Drop-in alternative LLM |
| **RAG** | Voyage AI embeddings (`voyage-4-lite`, 512-d) | Semantic retrieval over job posts and the resume for interview prep |
| | Chroma (in-memory collection per run) | Vector search with metadata filters; Postgres keeps the vectors as the source of truth |
| **Agent orchestration** | LangGraph, with a Postgres checkpointer | Runs the prep pipeline as a graph: saved state after every step, resume after failures, and a human-review pause |
| **Voice** | LiveKit Agents 1.9 + LiveKit Cloud | Hosts the interviewer agent and the real-time audio room |
| | Deepgram Nova-3 (STT), Cartesia Sonic-3 (TTS), Silero (VAD) | Speech in, speech out, turn detection |
| **Auth** | Argon2id, PyJWT, Google OAuth 2.0 (PKCE) | Built from scratch, no auth vendor |
| **Data** | Supabase Postgres + Supabase Storage | Database and original resume files |
| **Hosting** | Vercel (frontend), Render (API), LiveKit Cloud (agent) | All on free plans |
| **CI / ops** | GitHub Actions, pytest | Keep-awake health ping, backend test suite |

## Architecture

```mermaid
flowchart LR
    U([Browser<br/>React + Vite]) -->|"/api/* (same origin)"| V[Vercel<br/>static site + rewrites]
    V -->|proxy| A[FastAPI on Render]
    A --> DB[(Supabase<br/>Postgres)]
    A --> S[(Supabase<br/>Storage)]
    A --> G[Groq LLM]
    A -->|embeddings| VO[Voyage AI]
    A -.->|fetch job post| JP[Job post URLs]
    A -->|join token + agent dispatch| LK[LiveKit Cloud]
    U <-->|WebRTC audio| LK
    LK <--> AG[Interviewer agent<br/>agent.py]
    AG --> G
    AG --> DB
    GH[GitHub Actions<br/>every 10 min] -.->|/api/health?deep=true| V
```

- The browser only ever talks to the Vercel domain. `frontend/vercel.json` forwards `/api/*` to Render, which keeps the sign-in cookie first-party (Safari blocks third-party cookies) and removes the need for CORS in production.
- The app also runs **with no keys at all**: SQLite instead of Postgres, a local folder instead of Storage, mock LLM replies, and the browser's own speech APIs instead of LiveKit. Each key you add switches one piece to the real service.

| Piece | Local default | Production |
| --- | --- | --- |
| Database | SQLite file `backend/aires.db` | Supabase Postgres |
| Original files | `backend/uploads/` | Supabase Storage bucket |
| LLM | mock responses | Groq |
| Embeddings | local hashed word vectors | Voyage AI |
| Live interview | browser speech APIs | LiveKit Cloud + `agent.py` |

## How the main features work

### 🔥 Roast

The resume's extracted text goes to the LLM with a heat-specific prompt and comes back as structured JSON (an overall score plus a burn and a fix per section). Results are cached per resume and heat level; `?fresh=true` makes a new one.

### ✍️ Improve and download

1. **Rewrites.** The LLM picks the weakest lines and proposes rewrites of about the same length. Your accept/skip/edit choices are saved as you go.
2. **Editor** (`/improve/edit`). The resume is split into sections and entries so you can polish it on a page. The AI does the split, but its answer is only used if it keeps at least 90% of your words; otherwise a rule-based parser takes over (capitalised headings, date ranges start entries, bullet markers, wrapped lines joined).
3. **Two downloads:**
   - **Original layout** keeps your design. For PDFs (`backend/app/original_edit.py`), each original line is located on the page, only its text is removed, and the rewrite is drawn in the same spot, size and colour. It uses the file's own embedded font when that font has every needed character, otherwise the closest standard font. A rewrite has to fit in the lines the original used (the font may shrink slightly); if it can't, the original line is kept and the app tells you which ones. DOCX files keep each paragraph's formatting.
   - **Simple PDF** is a clean one-column PDF of the editor page, including every manual edit.

### 🎙️ Live interview

1. The API asks the LLM for questions tailored to the resume, role, length and difficulty, and saves them.
2. The browser requests a LiveKit token. The token tells LiveKit to dispatch the `interviewer` agent into that room.
3. `agent.py` loads the interview, listens (Silero VAD + Deepgram STT), thinks (Groq) and speaks (Cartesia TTS). It walks through the saved questions with a `next_question` tool and asks follow-ups in between.
4. Every line is saved to the database and streamed to the browser's transcript panel. Pause, resume and repeat travel as data messages; typed answers go in as chat.
5. When it ends, `/score` grades the transcript and stores a scorecard.

If LiveKit isn't configured or the room can't be joined, the interview falls back to the browser's built-in speech synthesis and recognition.

### 📚 Interview prep (RAG)

You give a target role, job descriptions (pasted text, or links that the API reads once), a timeframe and hours per day. Building the prep takes a few dozen LLM calls, so it runs as a background job and the page polls for progress.

The pipeline is a **LangGraph** graph (`backend/app/prep_graph.py`):

```mermaid
flowchart LR
    S([START]) --> RP[read_posts] --> EX[extract] --> IXN[index] --> SK[skill_map] --> CV[coverage]
    CV -->|review on| RV["review<br/>interrupt()"]
    CV -->|review off| SP[study_plan]
    RV -->|user submits edits| SP
    SP --> QB2[question_bank] --> FN[finish] --> E([END])
```

- **Checkpointer.** The graph's state is saved after every node (Postgres in production, SQLite locally). "Try again" after a failure resumes at the node that failed instead of starting over, and a prep survives a server restart.
- **Human in the loop.** With "Let me check the skill map" on, the `review` node calls `interrupt()`. The graph stops, the page shows the skill map, and you can untick skills or correct your level. Submitting resumes the graph with `Command(resume=edits)`.
- **Context, not state.** The database session and the Chroma index are passed to nodes as run context, so the saved state stays small: ids, the skill list, the plan and the questions.

```mermaid
flowchart LR
    JD[Job posts<br/>text or URL] --> C[Chunk + embed<br/>Voyage AI]
    R[Your resume] --> C
    C --> IX[(Passages + vectors)]
    JD --> X[Extract requirements<br/>Groq, per post]
    X --> SM[Skill map<br/>synonyms merged, demand counted]
    SM -->|retrieve resume passages per skill| COV[Coverage rating<br/>0-3 per skill]
    IX --> COV
    COV --> P[Priority = demand x gap]
    P --> PLAN[Study plan<br/>hours split by priority]
    IX -->|job-post passages per topic| PLAN
    IX -->|job-post + resume passages per topic| QB[Question bank<br/>with citations]
    PLAN --> PDF1[Study plan PDF]
    QB --> PDF2[Question bank PDF]
```

1. **Read.** Each link is fetched once (public http(s) addresses only, re-checked on every redirect, size-capped). schema.org `JobPosting` data is used when the page has it, which also covers pages that render with JavaScript. LinkedIn and Indeed block automated reading, so their text is pasted instead.
2. **Index.** Posts and resume are split into ~700-character passages on line boundaries and embedded with Voyage (`input_type: document`; queries use `query`). The vectors are stored in Postgres and loaded into a **Chroma** collection for each run, which searches with a filter for job-post or resume passages.
3. **Skill map.** Groq extracts each post's skills (required vs. nice-to-have, with a quote), merges synonyms across posts (k8s = Kubernetes), and counts how many posts ask for each.
4. **Coverage.** For every skill, the closest resume passages are retrieved and Groq rates the evidence from 0 (none) to 3 (strong, with results). Priority = demand x gap, so in-demand skills the resume barely shows get the most hours.
5. **Study plan.** Hours are split by priority (strong skills still get revision time) and laid out day by day, with a review day at the end. A few days at a time, Groq writes goals, tasks with minutes, named resources and a checkpoint, grounded in the job-post passages retrieved for those topics.
6. **Question bank.** For each in-demand technology, job-post and resume passages are retrieved and Groq writes concept, practical, scenario and resume questions, each with "why they ask", what a strong answer covers, and the passages it cites. A final section covers resume deep-dives, behavioural and system design.

Without a Voyage key, a local hashed word vector stands in (keyword matching only), so the feature still runs in development and tests.

### 🔐 Authentication (built from scratch)

- **Email + password:** Argon2id hashes, constant-time checks (unknown emails are checked against a dummy hash), and rate limiting of 5 failed logins per email and per IP per 15 minutes.
- **Sessions:** a 15-minute access JWT kept in memory, plus a 30-day refresh token in an httpOnly cookie scoped to `/api/auth`, stored only as a SHA-256 hash. Refresh tokens rotate on every use; replaying an old one revokes the whole login (theft detection), with a 30-second grace for parallel tabs.
- **Email verification and password reset:** single-use, expiring tokens (24 h and 1 h). A reset signs out every device, and forgot-password answers the same whether or not the email exists.
- **Google:** server-side authorization code flow with PKCE and a signed state cookie; the ID token is verified against Google's keys.
- **Access rules:** visitors can upload and roast. Improve, downloads and history need an account; interviews also need a verified email. Uploads made before signing in move to the account on first sign-in.

## Project structure

```
AIRES2.0/
├── frontend/                   React + Vite app (deployed to Vercel)
│   ├── src/
│   │   ├── pages/              Home, Roast, Improve, ResumeEditor, InterviewSetup,
│   │   │                       InterviewLive, Scorecard, Prep, PrepView, History, Auth
│   │   ├── components/         Layout, ErrorBoundary, PixelMascot, Roamer, AnimatedNumber
│   │   ├── context/            AppContext (resume state), AuthContext (session)
│   │   ├── hooks/              useLiveKitInterview
│   │   └── api/                API client (falls back to mock data with no backend)
│   └── vercel.json             /api rewrites, SPA fallback, security headers
├── backend/
│   ├── app/                    FastAPI API (deployed to Render)
│   │   ├── main.py             App setup, CORS, health check
│   │   ├── routers/            auth, resume, interview, prep, history
│   │   ├── llm.py, prompts.py  LLM client and all prompts
│   │   ├── original_edit.py    In-place PDF/DOCX editing
│   │   ├── prep.py             Interview-prep RAG steps
│   │   ├── prep_graph.py       The LangGraph graph that runs them (checkpoints, review interrupt)
│   │   ├── vector_store.py     Chroma vector search
│   │   ├── checkpoints.py      LangGraph checkpointer (Postgres or SQLite)
│   │   ├── embeddings.py       Voyage client (+ local stand-in)
│   │   ├── jd_fetch.py         Safe job-post fetching
│   │   ├── prep_pdf.py         Study plan and question bank PDFs
│   │   ├── documents.py        Editor document model and simple-PDF export
│   │   ├── parsing.py          Resume text extraction
│   │   ├── security.py, auth.py  Passwords, JWTs, tokens, access rules
│   │   └── models.py, db.py, storage.py
│   ├── agent.py                LiveKit interviewer agent (deployed to LiveKit Cloud)
│   ├── tests/                  pytest suite
│   └── Dockerfile              Agent image
├── render.yaml                 Render blueprint for the API
└── .github/workflows/          Keep-awake health ping
```

## Run it locally

**Prerequisites:** Python 3.11, Node 18+, and [uv](https://docs.astral.sh/uv/) (or plain pip).

**1. Backend**

```bash
cd backend
uv venv --python 3.11 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements-dev.txt
cp .env.example .env            # works as-is with no keys
.venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000
```

(On macOS/Linux use `.venv/bin/python` instead of `.venv/Scripts/python.exe`.)

**2. Frontend** (in another terminal)

```bash
cd frontend
pnpm install
pnpm dev                        # http://localhost:5173
```

`frontend/.env.development` points the app at `http://localhost:8000`. Delete it to run the frontend alone on mock data.

**3. Interviewer agent** (optional, needs LiveKit keys in `backend/.env`)

```bash
cd backend
.venv/Scripts/python.exe agent.py download-files
.venv/Scripts/python.exe agent.py dev
```

## Configuration

Everything lives in `backend/.env`; see `backend/.env.example` for the full list.

| Variable | Needed for |
|---|---|
| `DATABASE_URL` | Postgres (leave empty for SQLite) |
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `SUPABASE_BUCKET` | Storing original files in Supabase Storage |
| `GROQ_API_KEY` | Real AI output (otherwise mock replies) |
| `VOYAGE_API_KEY`, `VOYAGE_MODEL` | Embeddings for interview-prep retrieval (otherwise local stand-in) |
| `LLM_PROVIDER`, `ANTHROPIC_API_KEY` | Switching the LLM to Claude (`LLM_PROVIDER=anthropic`) |
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | Voice interviews |
| `AGENT_STT`, `AGENT_TTS` | Interviewer speech models (default `deepgram/nova-3`, `cartesia/sonic-3`) |
| `JWT_SECRET` | Signing sessions (required with Postgres) |
| `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | Sending verification/reset emails (otherwise links print to the console) |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google sign-in (the button appears once both are set) |
| `FRONTEND_URL`, `API_URL`, `CORS_ORIGINS` | Production URLs |

<details>
<summary><b>Setting up Gmail and Google sign-in</b></summary>

- **Gmail SMTP:** create an app password (Google Account > Security > App passwords), then set `SMTP_HOST=smtp.gmail.com`, `SMTP_USER`, `SMTP_PASSWORD` and `MAIL_FROM`.
- **Google sign-in:** in Google Cloud Console create an OAuth client ID (Web application) with the redirect URI `http://localhost:8000/api/auth/google/callback` (add your production URL later), then set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.

</details>

## Tests

```bash
cd backend
.venv/Scripts/python.exe -m pytest tests
```

61 tests cover sign-up, login, rate limits, refresh-token rotation and reuse detection, email verification, password reset, access rules, the health check, config handling, damaged uploads, the rule-based resume parser, in-place PDF/DOCX editing, and the interview-prep pipeline (chunking, scheduling, the URL guard, Voyage batching and retries, Chroma search, citations, the LangGraph review pause and resume-after-failure, and the endpoints and PDFs end to end).

## Deploy

Everything runs on free plans:

| Part | Host | Notes |
|---|---|---|
| Frontend | Vercel | Root directory `frontend` |
| API | Render (Singapore) | Sleeps after 15 idle minutes, kept awake by a ping |
| Interviewer agent | LiveKit Cloud | 1,000 free agent minutes/month |
| Database + files | Supabase | Pauses after 7 idle days, also kept awake by the ping |

<details>
<summary><b>Step-by-step deploy guide</b></summary>

**0. Database.** Create a Supabase project (ideally in the same region as the API) with a private `resumes` bucket. Tables are created on first start.

**1. API on Render.** Render > New > Blueprint > pick this repo. It reads `render.yaml` and asks for each secret (the values from your `backend/.env`); `JWT_SECRET` is generated for you. For `FRONTEND_URL`, `API_URL` and `CORS_ORIGINS`, use a placeholder like `https://example.com` until step 3. Check that `https://<service>.onrender.com/api/health` shows `"ok": true`.

**2. Point Vercel at Render.** In `frontend/vercel.json`, set the `/api` rewrite destination to your Render address and push.

**3. Frontend on Vercel.** Vercel > Add New > Project > import this repo, set **Root Directory** to `frontend`, deploy. `frontend/.env.production` already sets `VITE_API_URL=/`. Then set `FRONTEND_URL`, `API_URL` and `CORS_ORIGINS` on Render to the Vercel address (no trailing slash).

**4. Google sign-in.** In the Google OAuth client add the JavaScript origin `https://<vercel-domain>` and the redirect URI `https://<vercel-domain>/api/auth/google/callback`.

**5. Agent on LiveKit Cloud.**

```powershell
winget install LiveKit.LiveKitCLI
lk cloud auth
cd backend
copy agent.secrets.example agent.secrets   # fill in DATABASE_URL and GROQ_API_KEY
lk agent create --secrets-file agent.secrets
```

`lk agent deploy` ships later changes and `lk agent logs` shows output. Stop any local `agent.py dev` running against the same LiveKit project, or interviews may be routed to it.

**6. Keep the API awake.** `.github/workflows/keep-awake.yml` calls the deep health check every 10 minutes. In GitHub go to Settings > Secrets and variables > Actions > Variables, add `HEALTH_URL` = `https://<vercel-domain>/api/health?deep=true`, then run "Keep API awake" once from the Actions tab. An outside monitor (cron-job.org, UptimeRobot) on the same URL is a good backup, since GitHub can delay scheduled runs.

</details>

## API reference

<details>
<summary><b>All endpoints</b> (everything is under <code>/api</code>)</summary>

| Method | Path | Notes |
| --- | --- | --- |
| GET, HEAD | `/health?deep=true` | Liveness; `deep` also checks the database |
| POST | `/auth/signup`, `/auth/login`, `/auth/logout` | Email/password sessions |
| POST | `/auth/refresh` | Rotates the refresh cookie, returns a new access token |
| GET | `/auth/me`, `/auth/config` | Current user; which sign-in methods are enabled |
| POST | `/auth/verify-email`, `/auth/resend-verification` | Email verification |
| POST | `/auth/forgot-password`, `/auth/reset-password` | Password reset |
| GET | `/auth/google/start`, `/auth/google/callback` | Google OAuth |
| POST | `/resume` | Multipart `file`; extracts text and stores the original |
| GET | `/resumes` | Your uploaded resumes |
| GET | `/resume/{id}/roast?heat=mild\|spicy\|scorched` | Cached per heat; `&fresh=true` to redo |
| GET | `/resume/{id}/improve` | Rewrites plus saved decisions |
| PUT | `/improvements/{id}/decisions` | Accept/skip choices and edited text |
| GET, PUT | `/improvements/{id}/document` | Editor document |
| POST | `/improvements/{id}/document/reset` | Undo manual edits |
| GET | `/improvements/{id}/pdf` | Simple PDF |
| GET | `/improvements/{id}/original` | Original PDF/DOCX with rewrites applied in place |
| POST | `/resume/{id}/interview` | `{role, minutes, difficulty}` → questions |
| POST | `/interviews/{id}/token` | LiveKit join token with agent dispatch |
| POST | `/interviews/{id}/score` | Grades the transcript and saves the scorecard |
| POST | `/prep` | `{resumeId, role, jobTexts, jobUrls, days, hoursPerDay, reviewSkills}`; starts building in the background |
| GET | `/prep`, `/prep/{id}` | Your preps; one prep with progress, the draft skill map while waiting for review, and the result once done |
| POST | `/prep/{id}/review` | `{remove, levels}`; resumes a prep paused for review |
| POST | `/prep/{id}/retry` | Resume a failed prep from the step that failed |
| DELETE | `/prep/{id}` | Delete a prep |
| GET | `/prep/{id}/study-plan.pdf`, `/prep/{id}/questions.pdf` | The two PDFs |
| GET, DELETE | `/history` | Your past runs |

</details>

## License notes

PyMuPDF, used for in-place PDF editing, is licensed under the AGPL-3.0. That's fine for this open-source project, but a closed-source product would need Artifex's commercial license.
