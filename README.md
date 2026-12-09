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
