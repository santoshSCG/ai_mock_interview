# AI mock interview

Upload a CV, pick ML Engineer and "CV screening first round", and talk to an AI interviewer: a live voice conversation on the Gemini Live API with a simple avatar (Phase 2), or a text chat with push-to-talk answers (Phase 1 fallback). You get a feedback report with evidence from your answers. See `CLAUDE.md` for the spec and `docs/adr/` for decisions.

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
uv run fastapi dev app/main.py --reload-dir app

# Frontend (http://localhost:3000), in a second terminal
cd frontend
npm install
npm run dev
```

The frontend proxies `/api/*` to the backend (`BACKEND_URL`, default `http://127.0.0.1:8000`). Voice mode opens a WebSocket straight to the backend at `ws://<page host>:8000` (override with `NEXT_PUBLIC_BACKEND_WS_URL`); the backend only accepts it from `ALLOWED_ORIGINS` (default `http://localhost:3000` and `http://127.0.0.1:3000`).

Voice mode: use Chrome, allow the microphone, and wear headphones so the interviewer does not hear itself.

Keep `--reload-dir app`. Without it the dev server also watches `.venv`, and in a synced folder (iCloud Drive, Dropbox) the sync client touches those files constantly, so the server restarts and every voice call drops. If a call does drop, the page reconnects by itself (up to five tries) and the interviewer carries on from the stored transcript. For a demo, `uv run fastapi run app/main.py --host 127.0.0.1` runs without reload at all.

Voice mode has a director agent (ADR 0003): a background Flash call that judges each answer while you speak and tells the voice whether to dig deeper or move on. The server logs one `director:` line per decision (move and answer quality, no content). `LIVE_DIRECTOR=false` turns it off.

The interviewer voice is `LIVE_VOICE` (default `Kore`, fairly firm). For a warmer sound try `Sulafat`, `Achird` or `Aoede`.

The candidate's speech is transcribed with an English hint (`LIVE_LANGUAGE=en-GB`). Set it to empty to auto-detect.

Demo mode without any API calls: set `LLM_PROVIDER=fake`, `STT_PROVIDER=fake` and `LIVE_PROVIDER=fake` in `backend/.env`.

Check the real Gemini Live connection and its latency (prints timings):

```bash
cd backend && RUN_LIVE=1 uv run pytest -m live -k live_api -s
```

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

Synthetic CVs only in fixtures. The raw CV file and audio (yours and the interviewer's) are never stored; only the parsed profile, transcript and report, which are deleted after `RETENTION_DAYS` (default 30) or on "Delete my data".
