# ADR 0002: Spoken interviewer with a simple avatar on the Gemini Live API

Date: 2026-12-12
Status: Accepted (Santosh chose the Live API over streamed REST + TTS)

## Context

Phase 1 works end to end: push-to-talk answers, text interviewer, report. Santosh wants the next phase: the interviewer speaks, the candidate answers by voice, and an on-screen avatar shows who is talking. No lip sync yet. Live tests showed the latency problem: about 13 s to the first question (plan plus first turn), about 2 s per reply, about 19 s for the report. Speech on top of a request/response loop makes that worse.

Options considered:

1. Streamed REST: the orchestrator returns the validated turn, then Gemini TTS speaks it sentence by sentence. Keeps every rule enforced before speech, about 2 to 3 s per reply, push-to-talk.
2. **Gemini Live API (native audio, speech to speech, WebSocket).** Sub-second replies, built-in voice activity detection (VAD), barge-in and transcription of both sides.
3. Our own WebSocket with the REST orchestrator behind it. Little gain over option 1 while turns are push-to-talk.

Santosh chose option 2.

## Decision

1. Phase 2 is a live voice interview: the browser streams microphone audio to our backend over a WebSocket, the backend bridges it to a Gemini Live session (`gemini-3.8-live`, same `GEMINI_API_KEY`), and streams the interviewer's audio and both transcripts back. The API key never reaches the browser.
2. Topology: `browser <-WS-> FastAPI /api/interviews/{id}/live <-WS-> Gemini Live`. The backend owns the transcript, the limits and the session state. Audio is 16 kHz 16-bit mono PCM up, 24 kHz down.
3. The Live provider sits behind a vendor-neutral `LiveVoiceProvider` interface in `backend/app/providers/live/`. A fake provider drives unit tests and the Playwright happy path.
4. Turn-taking is hands-free with Live VAD. The candidate can interrupt (barge-in: the server signals `interrupted`, the browser drops queued audio). Mic mute and a typed fallback are always available. Headphones are recommended to avoid echo.
5. The avatar is browser-only: an abstract SVG face (not a real person) with idle, listening, thinking and speaking states, its mouth driven by output volume. Lip sync stays in Phase 3.
6. The Phase 1 text interview (REST, push-to-talk) stays as a fallback mode chosen on the setup page.
7. The plan is prepared in the background when setup is saved and is put in the Live system instruction; the report is generated in the background when the interview ends (REST, structured output, unchanged rubric).

## How the interview rules survive (CLAUDE.md "Rules for the interviewer agent")

Live audio is spoken as it is generated, so code cannot approve an utterance before the candidate hears it. Enforcement moves to these mechanisms:

- **Turn metadata via a tool.** The model calls `log_question(stage, topic, is_followup)` whenever it asks a question. Probing `gemini-3.8-live` (2026-12-12) showed it calls the tool in a turn of its own and waits for the result before speaking, In other turns (real app run, 18:44) it speaks the question and calls the tool in the same turn; a WHEN_IDLE result then makes it add a filler line after the question, heard as a pause. So the backend holds the result until the turn shows which case it is: SILENT if the model spoke in that turn, WHEN_IDLE if the turn was only the tool call. The backend counts main questions and follow-ups, keeps stage order, and replies with what is left ("follow-ups left: 0, move to a new topic"; "this is the last question, close after the answer").
- **Hard limits in code.** Question cap, turn cap and time cap are counted by the backend. At the limit it instructs the model to close; if the model does not call `end_interview` after its closing turn, the backend ends the session anyway. A hard stop shortly after the time cap closes the connection.
- **Protected-characteristics guard, after the fact.** Each finished interviewer turn is checked with the existing guard. On a hit, the backend tells the model to say the candidate need not answer and to move on, and counts the intervention on the session. This is weaker than Phase 1, where a bad question was regenerated before it was shown. Accepted for the MVP; mitigated by the system prompt and logged for review.
- **Transcript as evidence.** Both sides are transcribed by the Live API; the backend stores the transcribed turns and the evaluator quotes them as today. Typed fallback answers are stored verbatim.
- **Control messages** are sent to the model as text prefixed with `[control]`; candidate-typed text is prefixed with `[candidate typed]`, and the prompt tells the model to obey only `[control]`.

## Session length

Live connections last about 10 minutes and audio sessions 15 minutes without compression. The adapter enables context window compression (sliding window) and session resumption, and on `goAway` or a dropped connection reconnects transparently with the latest resumption handle. If resumption fails, the browser reconnects and the backend starts a fresh Live session seeded with the transcript so far.

## Consequences

- Expected reply latency is under a second after the candidate stops speaking (VAD silence window, default 700 ms, plus model time). Not yet measured: the sandbox used to build this cannot open WebSockets to Google, so the first real run is on Santosh's Mac (`RUN_LIVE=1 uv run pytest -m live -k live_api -s`).
- The guard acts after speech (see above).
- Live API pricing is per audio token and differs from text turns; the cost guard is the time and turn cap, not the token estimate.
- Raw audio is not stored, in either direction.
- The Gemini API (AI Studio) data terms apply to audio as well; review before real users in UK/EU (same note as ADR 0001).
