# Backlog (not in current phase)

- More target roles beyond ML Engineer (Data Scientist, Data Engineer, Software Engineer).
- More interview types (ML technical screen, ML system design) as pluggable templates (Phase 4).
- Hands-free conversation: streaming STT, silence detection and voice-activity turn-taking. Spike the Gemini Live API (native audio over WebSocket) vs. our own WebSocket; Live API must keep code-enforced limits and the guard (see ADR 0002).
- Stream the interviewer turn itself (partial JSON, next_utterance first) so TTS can start before the LLM finishes.
- Cache interviewer audio per turn for replay (not stored today).
- Pick a voice per interview and a style prompt; let the candidate choose speaking rate.
- Lip-synced avatar (Phase 3, see `phase3-avatar.md`).
- OCR fallback for image-only CVs.
- Vertex AI provider (UK/EU data residency) behind the same adapters.
- Cloud deploy (Cloud Run, europe-west2), Cloud SQL + GCS, encryption at rest.
