# Frontend

React + Vite + framer-motion. Runs entirely on mock data until a backend is set.

```bash
pnpm install
pnpm dev        # http://localhost:5173
```

## Screens

| Route | Screen |
| --- | --- |
| `/` | Upload resume, pick Roast / Improve / Interview |
| `/roast` | Roast with Mild / Spicy / Scorched heat |
| `/improve` | Accept or skip rewrites, click a rewrite to edit, download result |
| `/interview` | Mic / sound / camera checks, role, length, difficulty |
| `/interview/live` | Spoken questions (speech synthesis), spoken or typed answers (speech recognition), transcript |
| `/interview/scorecard` | Score after the interview |
| `/history` | Past runs, stored in localStorage |

## Backend

`.env.development` sets `VITE_API_URL=http://localhost:8000`, so `pnpm dev` talks to the FastAPI backend in `../backend`. Remove it to run on the mock data in `src/data/mock.js`. All requests live in `src/api/index.js`; the live interview's LiveKit connection is in `src/hooks/useLiveKitInterview.js`. Setup steps are in the root `README.md`.
