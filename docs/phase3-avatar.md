# Phase 3: avatar options (not decided)

Do not pick now; spike two of them when Phase 3 starts.

- **Managed real-time avatar APIs** (photorealistic, WebRTC/LiveKit streamed): Google Gemini Live Avatar, HeyGen LiveAvatar, Synthesia Interactive Avatar API, Tavus, Anam, D-ID Agents. Prefer ones that let us bring our own LLM and TTS.
- **In-browser 3D avatar** (cheap, no per-minute cost, less realistic): e.g. TalkingHead (three.js) or an MIT-licensed browser lip-sync SDK with a GLB model, driven by TTS audio or visemes.
- **Self-hosted** (LiveTalking / wav2lip-style): GPU cost and ops burden, last resort.

Evaluation criteria: end-to-end latency (target under 1.5 s from candidate finishing to avatar speaking), lip-sync quality, cost per interview minute, BYO LLM/TTS support, UK/EU data residency.

The avatar must not imitate a real person.
