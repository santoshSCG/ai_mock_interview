# ADR 0002: Spoken interviewer with a simple avatar over streamed REST

Date: 2026-12-12
Status: Accepted (Santosh; transport choice recommended, can be revisited)

## Context

Phase 1 works end to end: push-to-talk answers, text interviewer, report. Santosh now wants the interviewer to speak, the candidate to keep answering by voice, and an on-screen avatar, without lip sync for now. Live tests showed the latency problem: about 13 s to the first question (plan generation plus first turn), about 2 s per reply, about 19 s for the report. Adding speech on top of that makes it worse unless the pipeline changes.

The spec put streaming STT, WebSocket, barge-in and silence detection in Phase 2 and the avatar in Phase 3. Options for the transport and speech:

1. Streamed REST with Gemini TTS. The orchestrator returns the validated turn as today, then a separate endpoint streams the utterance as speech, synthesised sentence by sentence so playback starts after the first sentence.
2. Gemini Live API (native audio, speech to speech, WebSocket). Sub-second replies and built-in voice activity detection and barge-in.
3. Our own WebSocket carrying text and audio events, with the same orchestrator.

## Decision

1. Phase 2 (this phase) is: interviewer speech (TTS), voice answers (push-to-talk, batch STT as in ADR 0001), a simple non-lip-synced avatar with idle, listening, thinking and speaking states, barge-in by pressing the mic, and latency work. Lip sync stays in Phase 3.
2. Transport stays REST. Interviewer audio is streamed from `GET /api/interviews/{id}/turns/{index}/speech` as raw 16-bit PCM, 24 kHz mono (`audio/L16`). The browser plays it with the Web Audio API as chunks arrive.
3. TTS is the Gemini API (`gemini-3.8-flash-tts`, same `GEMINI_API_KEY`) behind `TextToSpeech`. The utterance is split into sentences; the first sentence streams straight away while later ones are synthesised in parallel and sent in order.
4. Latency changes that need no new transport:
   - The interview plan is prepared in the background as soon as setup is saved, so Start only waits for the greeting.
   - The feedback report is generated in the background as soon as the interview completes, while the closing line plays.
   - Voice answers are sent automatically after transcription by default; the candidate can switch to "review before sending" (ADR 0001 behaviour).
   - Each step logs its duration (no content) so we can measure.
5. Gemini Live API is not adopted now. It goes to the backlog as a spike for continuous, hands-free conversation.

## Why not the Live API now

- Audio is spoken as it is generated, so the protected-characteristics guard, the follow-up limit and the question cap can only act after the candidate has heard the question. Our rules require them to act before.
- No structured output; the turn metadata (topic, is_followup, advance_state) would move to function calling, and the state machine would be rebuilt around it.
- The report needs a reliable verbatim transcript; Live API transcripts of both sides are a side channel and harder to validate.
- Session length limits and reconnection handling add work for a 15-minute interview.
- It is a larger rewrite than this phase needs; options 1 and 3 keep the orchestrator as the authority.

A custom WebSocket (option 3) buys little over streamed HTTP while turns are still push-to-talk. It becomes worth it with streaming STT and hands-free turn-taking.

## Consequences

- Expected perceived latency per reply: LLM turn (about 2 s) plus TTS time to first audio for one sentence. Start drops to about the same. The report is usually ready by the time the candidate opens it.
- Interviewer audio is not stored; replaying a question re-synthesises it (small extra cost).
- The browser needs one user gesture before audio can play (the Start button on setup provides it).
- Auto-send means an unreviewed transcript can be sent; the transcript is still shown in the chat, and "review before sending" is one click away.
- A TTS failure does not block the interview: the text is already on screen, and the UI falls back to text.
