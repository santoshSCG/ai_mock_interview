# AI mock interview

Phase 1 MVP: upload a CV, pick ML Engineer and "CV screening first round", answer an AI interviewer by voice (push-to-talk) or typing, and get a feedback report with evidence from your answers. See `CLAUDE.md` for the spec and `docs/adr/` for decisions.

## Prerequisites

- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- Node.js 22+
- A Gemini API key with billing enabled (only for real interviews; tests and demo mode need none)

## Run locally

```bash
# Backend (http://127.0.0.1:8000)
cd backend
cp .env.example .env        # put GEMINI_API_KEY here (a repo-root .env also works)
uv sync
uv run fastapi dev app/main.py

# Frontend (http://localhost:3000), in a second terminal
cd frontend
npm install
npm run dev
```

The frontend proxies `/api/*` to the backend (`BACKEND_URL`, default `http://127.0.0.1:8000`).

Demo mode without any API calls: set `LLM_PROVIDER=fake` and `STT_PROVIDER=fake` in `backend/.env`.

## Test and lint

```bash
cd backend
uv run pytest                    # unit + API tests, LLM mocked
uv run ruff check . && uv run ruff format --check . && uv run mypy
RUN_LIVE=1 uv run pytest -m live # hits the real Gemini API

cd frontend
npm test                         # Vitest
npm run lint && npm run typecheck && npm run format:check
npm run test:e2e                 # Playwright: starts backend (fake LLM) and frontend
```

## Privacy

Synthetic CVs only in fixtures. The raw CV file and audio are never stored; only the parsed profile, transcript and report, which are deleted after `RETENTION_DAYS` (default 30) or on "Delete my data".
