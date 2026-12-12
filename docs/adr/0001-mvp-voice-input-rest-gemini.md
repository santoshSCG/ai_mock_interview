# ADR 0001: MVP voice input via push-to-talk over REST, Gemini API key

Date: 2026-12-12
Status: Accepted (Santosh)

## Context

The original spec put all voice work in Phase 2 and used WebSocket for interview turns, with Gemini on Vertex AI as the LLM. For the MVP the product owner wants candidates to answer by voice, while the interviewer still replies in text. The owner will provide a Gemini API key.

## Decision

1. Phase 1 includes candidate voice input as push-to-talk: the browser records a clip with `MediaRecorder`, uploads it to `POST /api/interviews/{id}/turns`, the backend transcribes it with the `SpeechToText` adapter, and the transcript is shown for editing before it is sent to the orchestrator. Typed answers remain a fallback.
2. Phase 1 uses REST only. WebSocket is deferred to Phase 2, when streaming STT, TTS, barge-in or silence detection need it.
3. The default LLM and STT provider is the Gemini API with an API key (`GEMINI_API_KEY`), not Vertex AI. Vertex stays possible behind the same adapters.
4. Interviewer TTS is not in Phase 1.

## Alternatives considered

- Live streaming transcription over WebSocket: more natural, but pulls most of Phase 2 forward.
- Typed answers only: matches the old spec, but not the product owner's MVP goal.
- Browser Web Speech API: free, but browser-dependent and bypasses our adapter and privacy controls.

## Consequences

- Each turn adds one STT call of latency (a few seconds per answer). Acceptable for a screening round.
- Raw audio is not stored; only the confirmed transcript is kept. A mic consent prompt is shown before the first recording.
- Gemini API (AI Studio) data handling differs from Vertex AI; review before serving real users in UK/EU.
- The `SpeechToText` interface must support batch clips now and streaming later.
