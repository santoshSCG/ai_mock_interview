# CLAUDE.md: mock_interview

## What this project is

A web app where a candidate uploads their CV and takes a mock interview with an AI interviewer. The long-term goal is a realistic, human-like avatar on screen that speaks with lip sync and runs role-specific interviews (first target: ML Engineer).

**Current scope (Phase 2): the Phase 1 screening interview as a live voice conversation on the Gemini Live API, with a simple avatar (no lip sync) and low latency.** The Phase 1 text interview stays as a fallback mode. Do not build lip sync, role-specific technical rounds, coding exercises or system design rounds yet. Keep the architecture ready for them. See `docs/adr/0001-mvp-voice-input-rest-gemini.md`, `docs/adr/0002-live-voice-interviewer-gemini-live.md` and `docs/adr/0003-director-agent-for-live-interviewer.md`.

## MVP user journey

1. User lands on the app. The page states the interviewer is an AI. No login or auth. The backend issues an opaque interview ID on CV upload; it only links the CV, transcript and report and supports deletion. It is not an auth mechanism.
2. User uploads a CV (PDF or DOCX, max 5 MB) and sees a short summary of the parsed profile.
3. Backend parses the CV into a structured profile (see `CandidateProfile` below).
4. User picks the target role (MVP: "ML Engineer" only; more roles later) and optionally pastes a job description.
5. User picks the interview type. MVP: only "CV screening first round" is enabled; future types show as "coming soon".
6. User picks the mode (default "Voice conversation"; fallback "Text chat") and presses **Start**. The **screening interview** runs: 6 to 10 main questions, about 15 minutes.
   - Voice conversation: the user presses **Join** (mic consent, headphones recommended). An avatar shows the interviewer's state (idle, listening, thinking, speaking). The interviewer speaks; the candidate answers hands-free and can interrupt (barge-in). Both sides appear as a live transcript. Mic mute and a typed fallback are always available.
   - Text chat (Phase 1 behaviour): the interviewer asks in text; the candidate answers by push-to-talk voice (transcribed, editable) or typing.
7. After the interview, the user gets a feedback report: per-question notes with transcript evidence, strengths, gaps against the role, CV observations, and an overall screening outcome (Proceed / Borderline / Not yet). The report page offers "Delete my data".

## What a "first-level screening" means here

It is a recruiter or hiring-manager phone screen, not a technical deep dive. The interviewer should cover:

- Introduction and "walk me through your CV"
- Motivation for the role and for leaving or joining
- Probing 2 or 3 specific CV claims (projects, impact numbers, tech named on the CV)
- Gaps, short tenures or career changes visible on the CV, asked neutrally
- Role fit: experience level, the core skills for the role, ways of working
- Logistics: notice period, location or remote preference, salary expectation (optional, user can skip)
- Candidate questions at the end

Rules for the interviewer agent:
- One question at a time. Follow-ups are allowed (max 2 per topic) when the answer is vague or contradicts the CV.
- Questions must be grounded in the parsed CV and target role. No generic question bank dumps.
- Stay in role as a professional interviewer. Do not coach during the interview; coaching goes in the feedback report.
- Never ask about protected characteristics (age, marital status, health, religion, nationality and so on), even if the CV shows them.
- Hard stop at the question or time limit, then close politely.
- No right-to-work or visa questions (they edge into nationality).
- Limits (follow-ups per topic, question cap, time cap) are enforced by the orchestrator in code. The LLM's `advance_state` is a suggestion, not the authority.

## Architecture

Build in layers so the avatar can be added without rewriting the interview logic.

```
[Browser UI]
   |  REST (upload, setup, text-mode turns, report, delete)
   |  WebSocket /api/interviews/{id}/live: mic PCM up, interviewer PCM + transcripts down (ADR 0002)
[API backend]
   |-- CV parsing service        -> CandidateProfile (JSON)
   |-- Interview orchestrator    -> state machine + LLM interviewer agent (text mode)
   |-- Live interview bridge     -> browser WS <-> Live provider; limits, guard, transcript
   |-- Director agent            -> thinks for the live voice: notebook + next move (ADR 0003)
   |-- Evaluation service        -> FeedbackReport (JSON)
   |-- Live voice adapter        -> Gemini Live (speech to speech, VAD, transcription)
   |-- STT adapter               -> clip transcription (text mode)
   |-- TTS adapter               -> interface only (Live API speaks in Phase 2)
   |-- Avatar adapter (phase 3)  -> lip-synced video stream (Phase 2 avatar is browser-only)
[Storage]  session store, uploaded CVs, transcripts, reports
```

### Phases (build in this order, each one working end to end)

- **Phase 1 (done): screening interview, text out, voice in.** CV upload, parsing, chat-style screening interview, push-to-talk voice answers (batch STT per clip, editable transcript, typed fallback), feedback report.
- **Phase 2 (current): live voice interview with a simple avatar.** Gemini Live API over a backend WebSocket bridge: hands-free turn-taking with VAD, barge-in, transcripts of both sides, browser avatar with idle/listening/thinking/speaking states (no lip sync), limits enforced via a `log_question` tool, plan and report prepared in the background.
- **Phase 3: lip-synced avatar.** Replace the simple avatar with a lip-synced talking avatar driven by the interviewer's TTS audio.
- **Phase 4: role-specific rounds.** ML Engineer technical screen, ML system design, and so on, as pluggable interview "templates".

### Key design rule: provider adapters

The LLM, STT, TTS and avatar are all behind interfaces. Business logic never imports a vendor SDK directly.

```python
class LLMProvider(Protocol): ...        # chat completion + structured output
class SpeechToText(Protocol): ...       # clip transcription (text mode)
class TextToSpeech(Protocol): ...       # streaming audio (+ visemes if available); unused in Phase 2
class LiveVoiceProvider(Protocol): ...  # realtime speech-to-speech session (audio, transcripts, tools)
class AvatarRenderer(Protocol): ...     # audio in -> lip-synced video/animation out
```

Avatar vendor options and evaluation criteria for Phase 3 are in `docs/phase3-avatar.md`. Do not pick one now.

## Tech stack (defaults, change only with a reason)

- **Frontend:** Next.js (App Router) + TypeScript + Tailwind. REST client; browser `MediaRecorder` for push-to-talk audio (text mode); Web Audio API (AudioWorklet capture at 16 kHz, PCM playback at 24 kHz) and a WebSocket straight to the backend for voice mode.
- **Backend:** Python 3.12 + FastAPI (`fastapi[standard]`) + Pydantic v2. `uv` for dependencies.
- **LLM:** Gemini via the Gemini API with an API key (`GEMINI_API_KEY`) as the default provider (structured output for parsing and scoring). Vertex AI and Anthropic/OpenAI adapters stay possible behind `LLMProvider`.
- **STT:** Gemini API audio transcription behind `SpeechToText`. Raw audio is not stored.
- **Live voice:** Gemini Live API (`gemini-3.8-live`) behind `LiveVoiceProvider`, with session resumption and context window compression for 15-minute interviews. Neither side's audio is stored.
- **Latency budget:** voice mode, under 1.5 s from the candidate finishing to the interviewer's first audio; Start under 3 s. Log each step's duration (no content) at INFO.
- All LLM outputs that drive logic use structured output validated against Pydantic models: one retry on validation failure, then a clear error.
- Record prompt version and model name on every session and report.
- Cost guard: a configurable max number of turns and LLM tokens per interview.
- **CV parsing:** `pypdf` / `python-docx` for text extraction, then LLM structured extraction into `CandidateProfile`. Fall back to OCR only if text extraction returns near-empty.
- **Storage (MVP):** SQLite + local file storage behind a repository interface. Target later: Cloud SQL (Postgres) + GCS.
- **Deploy target (later):** Cloud Run, europe-west2.
- **Testing:** pytest (backend), Vitest + Playwright (frontend).

## Core data models

```python
class CandidateProfile(BaseModel):
    name: str | None
    headline: str | None
    total_years_experience: float | None
    roles: list[Role]            # title, company, start, end, highlights[]
    skills: list[str]
    education: list[Education]
    certifications: list[str]
    projects: list[Project]
    notable_claims: list[str]    # quantified claims worth probing
    gaps_or_flags: list[str]     # career gaps, short tenures, inconsistencies

class InterviewSession(BaseModel):
    id: str
    target_role: str
    job_description: str | None
    profile: CandidateProfile
    state: Literal["created", "in_progress", "completed", "abandoned"]
    turns: list[Turn]            # speaker, text, timestamp, topic, is_followup
    plan: list[PlannedTopic]     # generated before the interview starts

class FeedbackReport(BaseModel):
    outcome: Literal["proceed", "borderline", "not_yet"]
    summary: str
    per_question: list[QuestionFeedback]   # question, answer_summary, score 1-5, notes, evidence[]
    strengths: list[str]
    gaps_vs_role: list[str]
    cv_suggestions: list[str]
    prompt_version: str
    model: str

class EvidenceQuote(BaseModel):
    turn_index: int
    quote: str                   # verbatim from the transcript
```

Every score in `QuestionFeedback` must have at least one `EvidenceQuote`; the evaluator rejects a report without it. Sub-models (`Role`, `Education`, `Project`, `Turn`, `PlannedTopic`, `QuestionFeedback`) are defined in `backend/app/models/`, which is the source of truth for fields.

## Evaluation rubric (screening)

Dimensions, each scored 1 to 5 with anchors defined in `backend/app/prompts/evaluator_v1.md`: communication clarity, consistency with the CV, depth on claimed work, role fit, motivation. The outcome (Proceed / Borderline / Not yet) is derived from the scores by a rule in code, not chosen freely by the LLM.

## Interview orchestrator

- Before the first question, generate an **interview plan** (ordered topics with the CV evidence for each) from the profile, role and JD. Store it on the session. It is prepared in the background when setup is saved; Start reuses it, or generates it if it is not ready.
- Run the interview as an explicit state machine: `intro -> cv_walkthrough -> probe_claims -> motivation_fit -> logistics -> candidate_questions -> close`.
- Text mode, each turn: the LLM gets the plan, the current state, the transcript so far, and returns structured output: `{next_utterance, topic, is_followup, advance_state}`.
- Voice mode: the Live model gets the plan and rules in its system instruction and calls `log_question(stage, topic, is_followup)` for each question. The bridge enforces the same limits in code, tells the model to close at the limit, ends the session if it does not, and runs the protected-characteristics guard on each finished interviewer turn (after speech; see ADR 0002).
- Voice mode thinking (ADR 0003): a director agent (structured Flash call) keeps a notebook per topic (claimed, evidenced, missing, depth) and decides the next move (`probe_deeper`, `clarify`, `move_on`, `wrap_up`) while the candidate is still answering. When setup is saved it also writes an opening brief with the plan (how to open, first question, ranked priorities), sent to the voice before the kickoff. The bridge passes it to the Live voice as private context and rewrites moves the limits do not allow. The voice prompt sets persona and hard rules; the director does the judging. `LIVE_DIRECTOR=false` turns it off.
- Prompts live in `backend/app/prompts/` as versioned files, not inline strings.
- Evaluation runs after the interview on the full transcript, as a separate LLM call with its own rubric prompt. It starts in the background as soon as the interview completes.

## Suggested repo layout

```
mock_interview/
  CLAUDE.md
  frontend/            # Next.js app
  backend/
    app/
      api/             # FastAPI routers
      services/        # cv_parser, orchestrator, evaluator
      providers/       # llm/, stt/, tts/, live/, avatar/ adapters
      prompts/         # versioned prompt files
      models/          # Pydantic models
      storage/         # repository interfaces + sqlite impl
    tests/
      fixtures/cvs/    # synthetic sample CVs only
  docs/
    adr/               # architecture decision records
```

## Privacy and compliance (non-negotiable)

- CVs are personal data under UK GDPR. Store the minimum, encrypt at rest when we move to cloud, and support delete-my-data for a session.
- Default retention: delete uploaded CV files and transcripts after 30 days (configurable).
- Never log raw CV text or full transcripts at INFO level.
- Test fixtures must be synthetic CVs, never real people's CVs.
- The UI must clearly state the interviewer is an AI (required by EU AI Act Article 50 transparency rules if we serve EU users; good practice regardless). Avatar must not imitate a real person.
- Record audio or video only with explicit consent, and default to not storing raw audio.

## Working conventions for Claude Code

- Work phase by phase. Do not start Phase 3 code until Phase 2 runs end to end with tests.
- Phase 1 is done when: a candidate can upload a synthetic CV, pick ML Engineer and CV screening, answer by voice and by typing, finish, get a report with evidence, and delete their data; unit tests, lint, mypy and one Playwright happy path pass.
- Phase 2 is done when, in addition: a voice-mode interview runs hands-free with the avatar showing its state, the candidate can interrupt, typed fallback and mic mute work, limits close the interview, the transcript is stored and evaluated, the Live connection survives a reconnect, and the Playwright happy path covers voice mode with the fake Live provider.
- Later-phase ideas go in `docs/backlog.md`, not in code.
- Before a significant design choice (new provider, storage change, avatar vendor), write a short ADR in `docs/adr/`.
- Keep vendor SDK calls inside `providers/`. If you find one elsewhere, move it.
- Every service gets unit tests with the LLM mocked; add one integration test per flow that hits the real LLM, marked `@pytest.mark.live` and skipped by default.
- Secrets come from environment variables (`.env` locally, never committed). Provide `.env.example`.
- Commands:
  - Backend: `cd backend && uv run fastapi dev app/main.py --reload-dir app` (watch only app/; a reload drops live voice calls), tests `uv run pytest`
  - Frontend: `cd frontend && npm run dev`, tests `npm test`

## Out of scope for now

Auth and accounts, payments, multi-language interviews, recruiter-side dashboards, coding or whiteboard rounds, mobile apps.
