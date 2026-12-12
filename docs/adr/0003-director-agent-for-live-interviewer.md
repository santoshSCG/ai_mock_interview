# ADR 0003: A director agent that thinks for the live interviewer

Date: 2026-12-12
Status: Accepted (Santosh chose "Director agent beside the voice")

## Context

The first real voice interviews worked technically but felt robotic. In Santosh's test the interviewer opened every turn with empty praise or a paraphrase, asked one follow-up in seven questions, and moved on from one-line answers; the report then scored depth on claimed work 2/5. Adding rules to the Live prompt (v3, v4) changes the style, not the behaviour: a speech-to-speech model answering in under a second has no time and no memory to judge what it has learned and what is still missing. A human interviewer keeps exactly that: a running picture of the candidate and a reason for each next question.

Options considered:

1. **Director agent beside the voice.** A separate reasoning LLM call keeps an interview notebook (per topic: what was claimed, what is backed by specifics, what is still vague) and decides the next move. The Live model stays the voice and receives the decision as private context.
2. One model with goals and a private notebook tool. Cheapest, but the reasoning happens inside a model tuned for fast speech.
3. The reasoning agent decides every turn before the voice speaks. Most deliberate, but adds about 1.5 to 2 s of silence on every turn.

Santosh chose option 1.

## Decision

1. `services/director.py` runs the director: a structured-output call (`DirectorDecision`, prompt `director_v1.md`, the same Gemini Flash model as the text interviewer, `fast=True`) with the plan, the CV profile, the notebook, the limits left and the transcript, including the answer in progress.
2. It returns an assessment of the latest answer (specific, partial, shallow, off the question, no answer), a note on the candidate (for example nervous), an updated notebook entry for the current topic, and the next move: `probe_deeper`, `clarify`, `move_on` or `wrap_up`, with the angle to pursue and a suggested question.
3. Timing: the director runs while the candidate is still answering (on the input transcript, at most every 2.5 s once enough new words arrive) and once more when the answer ends. Each decision is pushed to the Live session as context that does not trigger a reply (`send_context`, Gemini `send_client_content` with `turn_complete=False`), so the voice can use it the moment the candidate stops. A decision that arrives after the voice has started replying applies to the following question. Stale results (older than the latest run) are dropped.
4. The voice prompt (`live_interviewer_v5.md`) is short: who the interviewer is, how to sound, the hard rules, and "follow your director notes in your own words". The long rule list moves into the director's reasoning.
5. Limits stay in code. The bridge rewrites a `probe_deeper` or `clarify` move to `move_on` when the topic has no follow-ups left, and to `wrap_up` when the question cap or time is reached. `log_question` keeps counting what was actually asked. The protected-characteristics guard is unchanged.
6. The notebook is stored on the session (`director_notes`), so it is deleted with the session and the evaluator can use it later. It is never logged above DEBUG.
7. Opening brief (added 2026-12-12 on Santosh's request): when setup is saved, the background job that writes the plan also asks the director for a brief (`DirectorBrief`, prompt `director_brief_v1.md`): how to open, a neutral rapport hook from the CV, the first question, the plan topics ranked by importance with what must be found out for each, and claims to listen for. It is stored on the session and sent to the voice as context just before the kickoff, so the director controls how the interview begins. Later decisions see the brief too. If the brief is not ready, the call starts without it rather than waiting.
8. `LIVE_DIRECTOR=false` turns the director off (falls back to the v4 behaviour), for cost control or if the Live API rejects mid-session context.

## Consequences

- The interviewer can drill into a shallow answer and choose its next question for a reason, without adding silence.
- Cost: one Flash call every few seconds of candidate speech, about 30 to 50 per interview. Counted in `llm_tokens_estimate` under the existing cost guard.
- On a very short answer the decision can land after the voice has already replied; it then shapes the next question rather than the immediate one.
- Unverified until run on Santosh's Mac: how `gemini-3.8-live` treats mid-session `send_client_content` with `turn_complete=False`. The docs say it is supported for the whole session with explicit roles. The probe checks it.
