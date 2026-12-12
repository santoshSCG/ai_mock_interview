# CLAUDE.md: mock_interview

## What this project is

A web app where a candidate uploads their CV and takes a mock interview with an AI interviewer. The long-term goal is a realistic, human-like avatar on screen that speaks with lip sync and runs role-specific interviews (first target: ML Engineer).

**Current scope (MVP): CV upload + first-level screening interview.** Do not build role-specific technical rounds, coding exercises or system design rounds yet. Keep the architecture ready for them.

## MVP user journey

1. User lands on the app and starts a session (no auth in MVP; anonymous session ID).
2. User uploads a CV (PDF or DOCX, max 5 MB).
3. Backend parses the CV into a structured profile (see `CandidateProfile` below).
4. User picks the target role (free text plus a dropdown with "ML Engineer" as default) and optionally pastes a job description.
5. User starts the **screening interview**: 6 to 10 questions, about 15 minutes, conducted by the AI interviewer.
6. After the interview, the user gets a feedback report: per-question notes, strengths, gaps against the role, CV observations, and an overall screening outcome (Proceed / Borderline / Not yet).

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

## Architecture

Build in layers so the avatar can be added without rewriting the interview logic.

```
[Browser UI]
   |  REST (upload, session, report)  +  WebSocket (interview turns)
[API backend]
   |-- CV parsing service        -> CandidateProfile (JSON)
   |-- Interview orchestrator    -> state machine + LLM interviewer agent
   |-- Evaluation service        -> FeedbackReport (JSON)
   |-- Speech adapters (phase 2) -> STT / TTS
   |-- Avatar adapter (phase 3)  -> lip-synced video stream
[Storage]  session store, uploaded CVs, transcripts, reports
```

### Phases (build in this order, each one working end to end)

- **Phase 1: text-only interview.** CV upload, parsing, chat-style screening interview, feedback report. This is the MVP and the current focus.
- **Phase 2: voice.** Add STT for candidate answers and TTS for interviewer questions. Turn-taking, barge-in (candidate interrupts) and silence detection.
- **Phase 3: avatar.** Add a lip-synced talking avatar driven by the interviewer's TTS audio.
- **Phase 4: role-specific rounds.** ML Engineer technical screen, ML system design, and so on, as pluggable interview "templates".

### Key design rule: provider adapters

The LLM, STT, TTS and avatar are all behind interfaces. Business logic never imports a vendor SDK directly.

```python
class LLMProvider(Protocol): ...        # chat completion + structured output
class SpeechToText(Protocol): ...       # streaming transcription
class TextToSpeech(Protocol): ...       # streaming audio (+ visemes if available)
class AvatarRenderer(Protocol): ...     # audio in -> lip-synced video/animation out
```

Avatar options to evaluate in Phase 3 (do not pick now; spike two of them):
- **Managed real-time avatar APIs** (photorealistic, WebRTC/LiveKit streamed): Google Gemini Live Avatar, HeyGen LiveAvatar, Synthesia Interactive Avatar API, Tavus, Anam, D-ID Agents. Prefer ones that let us bring our own LLM and TTS.
- **In-browser 3D avatar** (cheap, no per-minute cost, less realistic): e.g. TalkingHead (three.js) or an MIT-licensed browser lip-sync SDK with a GLB model, driven by TTS audio or visemes.
- **Self-hosted** (LiveTalking / wav2lip-style): GPU cost and ops burden, last resort.

Evaluation criteria: end-to-end latency (target under 1.5 s from candidate finishing to avatar speaking), lip-sync quality, cost per interview minute, BYO LLM/TTS support, UK/EU data residency.

## Tech stack (defaults, change only with a reason)

- **Frontend:** Next.js (App Router) + TypeScript + Tailwind. WebSocket client for interview turns.
- **Backend:** Python 3.12 + FastAPI + Pydantic v2. `uv` for dependencies.
- **LLM:** Gemini on Vertex AI as the default provider (structured output for parsing and scoring). Keep an Anthropic/OpenAI adapter possible.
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
    per_question: list[QuestionFeedback]   # question, answer_summary, score 1-5, notes
    strengths: list[str]
    gaps_vs_role: list[str]
    cv_suggestions: list[str]
```

## Interview orchestrator

- Before the first question, generate an **interview plan** (ordered topics with the CV evidence for each) from the profile, role and JD. Store it on the session.
- Run the interview as an explicit state machine: `intro -> cv_walkthrough -> probe_claims -> motivation_fit -> logistics -> candidate_questions -> close`.
- Each turn: the LLM gets the plan, the current state, the transcript so far, and returns structured output: `{next_utterance, topic, is_followup, advance_state}`.
- Prompts live in `backend/app/prompts/` as versioned files, not inline strings.
- Evaluation runs after the interview on the full transcript, as a separate LLM call with its own rubric prompt.

## Suggested repo layout

```
mock_interview/
  CLAUDE.md
  frontend/            # Next.js app
  backend/
    app/
      api/             # FastAPI routers
      services/        # cv_parser, orchestrator, evaluator
      providers/       # llm/, stt/, tts/, avatar/ adapters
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

- Work phase by phase. Do not start Phase 2 code until Phase 1 runs end to end with tests.
- Before a significant design choice (new provider, storage change, avatar vendor), write a short ADR in `docs/adr/`.
- Keep vendor SDK calls inside `providers/`. If you find one elsewhere, move it.
- Every service gets unit tests with the LLM mocked; add one integration test per flow that hits the real LLM, marked `@pytest.mark.live` and skipped by default.
- Secrets come from environment variables (`.env` locally, never committed). Provide `.env.example`.
- Commands:
  - Backend: `cd backend && uv run fastapi dev app/main.py`, tests `uv run pytest`
  - Frontend: `cd frontend && npm run dev`, tests `npm test`

## Out of scope for now

Auth and accounts, payments, multi-language interviews, recruiter-side dashboards, coding or whiteboard rounds, mobile apps.
