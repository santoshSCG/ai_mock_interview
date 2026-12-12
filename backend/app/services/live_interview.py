"""Live (voice) interview: bridges a browser connection and a LiveVoiceProvider session.

The bridge owns the transcript and the limits (ADR 0002):
- turns are stored as they finish (candidate and interviewer transcripts from the provider,
  typed answers verbatim);
- log_question tool calls go through LivePolicy, which counts questions and follow-ups;
- at a limit the model is told to close; after its closing turn the interview ends even if
  it never calls end_interview; a hard stop follows the time cap;
- each finished interviewer turn is checked by the protected-characteristics guard.

Raw audio is relayed, never stored.
"""

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Literal, Protocol

from app.models.interview import InterviewSession, Stage, Turn, utcnow
from app.prompts import load_prompt
from app.providers.errors import ProviderError
from app.providers.live.base import (
    AudioOut,
    CandidateText,
    Interrupted,
    InterviewerText,
    LiveSession,
    LiveSetup,
    LiveVoiceProvider,
    ToolCall,
    ToolSpec,
    TurnComplete,
)
from app.services.director import PROMPT as DIRECTOR_PROMPT
from app.services.director import Director, brief_message, director_message
from app.services.errors import ServiceError
from app.services.guard import protected_terms_in
from app.services.interviews import InterviewService
from app.services.live_policy import LivePolicy

PROMPT = ("live_interviewer", "v4")  # voice alone
DIRECTED_PROMPT = ("live_interviewer", "v5")  # voice with the director agent (ADR 0003)
HARD_STOP_AFTER_LIMIT = timedelta(minutes=2)
TIMER_INTERVAL_SECONDS = 2.0
logger = logging.getLogger(__name__)

TOOLS = [
    ToolSpec(
        name="log_question",
        description=(
            "Call this every time you ask the candidate a question, at the same moment you "
            "start asking it. Returns how many questions and follow-ups remain."
        ),
        parameters={
            "type": "object",
            "properties": {
                "stage": {
                    "type": "string",
                    "enum": [s.value for s in Stage if s is not Stage.CLOSE],
                },
                "topic": {"type": "string", "description": "Short label for the question topic"},
                "is_followup": {
                    "type": "boolean",
                    "description": "True if this probes the previous answer further",
                },
            },
            "required": ["stage", "topic", "is_followup"],
        },
    ),
    ToolSpec(
        name="end_interview",
        description="Call this after you have said your closing words. Ends the interview.",
        parameters={"type": "object", "properties": {}},
    ),
]

# Director throttle while the candidate is still speaking.
DIRECTOR_MIN_NEW_WORDS = 12
DIRECTOR_MIN_INTERVAL_SECONDS = 2.5
MAX_DIRECTOR_TOPICS = 20

KICKOFF = (
    "[control] Start the interview now: greet the candidate briefly and naturally, then ask "
    "the first question."
)
RESUME_ANSWERED = (
    "[control] The connection dropped and is now restored. Do not greet the candidate or "
    'introduce yourself again. Say one short sentence such as "Sorry, we got cut off there." '
    "and continue with your next question."
)
RESUME_UNANSWERED = (
    "[control] The connection dropped and is now restored. Do not greet the candidate or "
    'introduce yourself again. Say one short sentence such as "Sorry, we got cut off there." '
    "and repeat your last question in a few words. Do not call log_question for the repeat. "
    "Your last question was: "
)
_RESUME_QUOTE_CHARS = 400


def resume_message(session: InterviewSession) -> str:
    """The control message for a rejoin: continue, never restart the intro."""
    if not session.turns:
        return KICKOFF
    if session.turns[-1].speaker == "candidate":
        return RESUME_ANSWERED
    question = next(
        (t.text for t in reversed(session.turns) if t.speaker == "interviewer" and t.topic),
        session.turns[-1].text,
    )
    return RESUME_UNANSWERED + question[-_RESUME_QUOTE_CHARS:]


CLOSE = (
    "[control] The interview must close now. If the candidate is still speaking, let them "
    "finish. Then thank them, say written feedback is being prepared, ask no further "
    "questions, and call end_interview."
)
GUARD = (
    "[control] Your last question touched on a protected characteristic. Tell the candidate "
    "they do not need to answer it, apologise briefly, and move on to a different, "
    "CV-grounded question."
)


# Messages from the browser.
@dataclass(frozen=True)
class ClientAudio:
    data: bytes


@dataclass(frozen=True)
class ClientText:
    text: str


@dataclass(frozen=True)
class ClientEnd:
    pass


ClientMessage = ClientAudio | ClientText | ClientEnd


class ClientChannel(Protocol):
    def incoming(self) -> AsyncIterator[ClientMessage]:
        """Messages until the browser disconnects."""
        ...

    async def send_audio(self, data: bytes) -> None: ...

    async def send_event(self, event: dict[str, Any]) -> None: ...


def live_context(session: InterviewSession, policy: LivePolicy) -> str:
    limits = policy.limits
    first = (session.profile.name or "").split()
    transcript = [{"speaker": t.speaker, "text": t.text} for t in session.turns]
    parts = [
        f"Target role: {session.target_role}",
        f"Candidate first name: {first[0] if first else 'unknown'}",
        f"Main question budget: {limits.min_main_questions} to {limits.max_main_questions}",
        f"Follow-ups per topic: at most {limits.max_followups_per_topic}",
        f"Time limit: {int(limits.time_limit.total_seconds() // 60)} minutes",
        f"<cv_profile>\n{session.profile.model_dump_json(exclude={'name'})}\n</cv_profile>",
        f"<plan>\n{json.dumps([t.model_dump(mode='json') for t in session.plan])}\n</plan>",
    ]
    if session.job_description:
        parts.append(f"<job_description>\n{session.job_description}\n</job_description>")
    if transcript:
        parts.append(f"<transcript_so_far>\n{json.dumps(transcript)}\n</transcript_so_far>")
    return "\n\n".join(parts)


def sanitize_typed(text: str) -> str:
    """Typed answers must not pass as control messages."""
    return text.strip().replace("[control]", "(control)").replace("[candidate typed]", "")


@dataclass
class _TurnState:
    interviewer: str = ""
    candidate: str = ""
    topic: str | None = None
    is_followup: bool = False
    interviewer_turns: int = 0
    close_sent_at: int | None = None  # interviewer_turns when the close instruction went out
    close_after_answer: bool = False
    end_requested: bool = False
    spoke: bool = False  # the model produced speech in the current turn
    spoke_since_candidate: bool = False  # the model has spoken since the candidate's last turn
    guard_pending: bool = False
    # A log_question result held until we know whether the model speaks in this turn.
    pending_tool: tuple[ToolCall, dict[str, Any]] | None = None
    ended: bool = False
    ended_early: bool = False
    first_audio_pending_since: float | None = None
    # Director agent (ADR 0003).
    director_seq: int = 0
    director_busy: bool = False
    director_last_run: float = 0.0
    director_words: int = 0  # candidate words in the answer when the director last ran
    director_tasks: set[asyncio.Task[None]] = field(default_factory=set)


class LiveInterviewRunner:
    def __init__(
        self,
        service: InterviewService,
        provider: LiveVoiceProvider,
        policy: LivePolicy,
        director: Director | None = None,
    ) -> None:
        self._director = director
        self._prompt = DIRECTED_PROMPT if director else PROMPT
        self._service = service
        self._provider = provider
        self._policy = policy

    @property
    def model_name(self) -> str:
        return self._provider.model_name

    def _prompt_versions(self) -> dict[str, str]:
        versions = {self._prompt[0]: self._prompt[1]}
        if self._director is not None:
            versions[DIRECTOR_PROMPT[0]] = DIRECTOR_PROMPT[1]
        return versions

    async def run(self, session_id: str, client: ClientChannel) -> None:
        """Run one browser connection. Returns when the interview ends or the browser leaves."""
        session, resumed = await asyncio.to_thread(
            self._service.begin_live,
            session_id,
            model=self._provider.model_name,
            prompt_versions=self._prompt_versions(),
        )
        try:
            await self._run(session, resumed, client)
        finally:
            self._service.release_live(session_id)

    async def _run(self, session: InterviewSession, resumed: bool, client: ClientChannel) -> None:
        setup = LiveSetup(
            system_instruction=f"{load_prompt(*self._prompt)}\n\n"
            f"{live_context(session, self._policy)}",
            tools=TOOLS,
        )
        await client.send_event(
            {
                "type": "ready",
                "resumed": resumed,
                "turns": [t.model_dump(mode="json") for t in session.turns],
                "main_question_count": session.main_question_count,
                "max_main_questions": self._policy.limits.max_main_questions,
            }
        )
        state = _TurnState()
        started = time.perf_counter()
        try:
            async with self._provider.connect(setup) as live:
                logger.info(
                    "timing step=live:connect ms=%d", (time.perf_counter() - started) * 1000
                )
                state.first_audio_pending_since = time.perf_counter()
                if not resumed and self._director is not None and session.director_brief:
                    await live.send_context(brief_message(session.director_brief))
                await live.send_text(resume_message(session) if resumed else KICKOFF)
                await self._pump(session.id, live, client, state)
        except ProviderError as exc:
            logger.warning("Live session failed: id=%s %s", session.id, exc)
            await _safe_send(
                client,
                {
                    "type": "error",
                    "message": "The voice service is unavailable. Try again or use text mode.",
                },
            )
            return
        finally:
            await self._flush(session.id, client, state)
        if state.ended:
            await asyncio.to_thread(self._service.finish_live, session.id, early=state.ended_early)
            await _safe_send(client, {"type": "ended"})
            logger.info("Live interview ended: id=%s early=%s", session.id, state.ended_early)

    async def _pump(
        self, session_id: str, live: LiveSession, client: ClientChannel, state: _TurnState
    ) -> None:
        mic = _MicStats(session_id)

        async def from_client() -> None:
            async for message in client.incoming():
                if isinstance(message, ClientAudio):
                    mic.add(message.data)
                    await live.send_audio(message.data)
                elif isinstance(message, ClientText):
                    text = sanitize_typed(message.text)
                    if not text:
                        continue
                    await self._finish_interviewer(session_id, client, state, interrupted=True)
                    await self._store(session_id, client, "candidate", text, state, source="typed")
                    state.spoke_since_candidate = False
                    self._maybe_direct(session_id, live, state, final=True)
                    state.first_audio_pending_since = time.perf_counter()
                    await live.send_text(f"[candidate typed] {text}")
                    await self._after_candidate(live, state)
                else:
                    state.ended = state.ended_early = True
                    return

        async def from_live() -> None:
            async for event in live.events():
                if isinstance(event, AudioOut):
                    await self._finish_candidate(session_id, client, live, state)
                    state.spoke = state.spoke_since_candidate = True
                    await self._release_tool_result(live, state)
                    if state.first_audio_pending_since is not None:
                        logger.info(
                            "timing step=live:first_audio ms=%d",
                            (time.perf_counter() - state.first_audio_pending_since) * 1000,
                        )
                        state.first_audio_pending_since = None
                    await client.send_audio(event.data)
                elif isinstance(event, InterviewerText):
                    await self._finish_candidate(session_id, client, live, state)
                    state.spoke = state.spoke_since_candidate = True
                    state.interviewer += event.text
                    await client.send_event(
                        {
                            "type": "transcript",
                            "speaker": "interviewer",
                            "text": state.interviewer.strip(),
                            "final": False,
                        }
                    )
                elif isinstance(event, CandidateText):
                    # Reply latency is measured from the last piece of the candidate's speech.
                    state.first_audio_pending_since = time.perf_counter()
                    state.candidate += event.text
                    self._maybe_direct(session_id, live, state, final=False)
                    await client.send_event(
                        {
                            "type": "transcript",
                            "speaker": "candidate",
                            "text": state.candidate.strip(),
                            "final": False,
                        }
                    )
                elif isinstance(event, ToolCall):
                    # The candidate's answer ends before the model's next question starts.
                    await self._finish_candidate(session_id, client, live, state)
                    await self._on_tool(session_id, live, client, state, event)
                elif isinstance(event, Interrupted):
                    await client.send_event({"type": "interrupted"})
                    await self._finish_interviewer(session_id, client, state, interrupted=True)
                    await self._send_guard_if_needed(live, state)
                elif isinstance(event, TurnComplete):
                    await self._release_tool_result(live, state)
                    await self._finish_candidate(session_id, client, live, state)
                    await self._finish_interviewer(session_id, client, state)
                    await client.send_event({"type": "turn_complete"})
                    await self._send_guard_if_needed(live, state)
                    spoke, state.spoke = state.spoke, False
                    # A turn can be only a tool call (no speech); never end on one of those
                    # unless the closing words were already spoken.
                    closed_by_limit = (
                        spoke
                        and state.close_sent_at is not None
                        and state.interviewer_turns > state.close_sent_at
                    )
                    if state.end_requested or closed_by_limit:
                        state.ended = True
                        return
                if state.ended:
                    return

        async def timer() -> None:
            hard_stop = self._policy.limits.time_limit + HARD_STOP_AFTER_LIMIT
            while True:
                await asyncio.sleep(TIMER_INTERVAL_SECONDS)
                session = await asyncio.to_thread(self._service.get, session_id)
                if state.close_sent_at is None and self._policy.close_reason(session):
                    logger.info(
                        "Live limit reached: id=%s reason=%s",
                        session_id,
                        self._policy.close_reason(session),
                    )
                    await self._send_close(session_id, live, state)
                if session.started_at and utcnow() - session.started_at >= hard_stop:
                    logger.info("Live hard stop: id=%s", session_id)
                    state.ended = True
                    return

        tasks = [
            asyncio.create_task(from_client(), name="live:client"),
            asyncio.create_task(from_live(), name="live:provider"),
            asyncio.create_task(timer(), name="live:timer"),
        ]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                exc = task.exception()
                if exc is not None:
                    raise exc
        finally:
            tasks += state.director_tasks
            for task in tasks:
                task.cancel()
            for task in tasks:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task

    # turn bookkeeping

    async def _store(
        self,
        session_id: str,
        client: ClientChannel,
        speaker: Literal["interviewer", "candidate"],
        text: str,
        state: _TurnState,
        *,
        source: Literal["typed", "voice", "generated"],
    ) -> None:
        interviewer = speaker == "interviewer"

        def append(session: InterviewSession) -> None:
            last_topic = next(
                (t.topic for t in reversed(session.turns) if t.speaker == "interviewer"), None
            )
            session.turns.append(
                Turn(
                    speaker=speaker,
                    text=text,
                    stage=session.stage,
                    topic=state.topic if interviewer else last_topic,
                    is_followup=state.is_followup if interviewer else False,
                    source=source,
                )
            )

        await asyncio.to_thread(self._service.update_live, session_id, append)
        await client.send_event(
            {"type": "transcript", "speaker": speaker, "text": text, "final": True}
        )

    async def _finish_candidate(
        self, session_id: str, client: ClientChannel, live: LiveSession, state: _TurnState
    ) -> None:
        text = state.candidate.strip()
        state.candidate = ""
        if not text:
            return
        await self._store(session_id, client, "candidate", text, state, source="voice")
        state.spoke_since_candidate = False
        self._maybe_direct(session_id, live, state, final=True)
        await self._after_candidate(live, state)

    # director agent (ADR 0003)

    def _maybe_direct(
        self, session_id: str, live: LiveSession, state: _TurnState, *, final: bool
    ) -> None:
        """Run the director on the answer so far (throttled) or on the finished answer."""
        if self._director is None or state.ended:
            return
        now = time.perf_counter()
        answer: str | None = None
        if final:
            state.director_words = 0
        else:
            words = len(state.candidate.split())
            if (
                state.director_busy
                or words - state.director_words < DIRECTOR_MIN_NEW_WORDS
                or now - state.director_last_run < DIRECTOR_MIN_INTERVAL_SECONDS
            ):
                return
            state.director_words = words
            answer = state.candidate.strip()
        state.director_last_run = now
        state.director_seq += 1
        task = asyncio.create_task(
            self._direct(session_id, live, state, state.director_seq, answer),
            name="live:director",
        )
        state.director_tasks.add(task)
        task.add_done_callback(state.director_tasks.discard)

    async def _direct(
        self,
        session_id: str,
        live: LiveSession,
        state: _TurnState,
        seq: int,
        answer_in_progress: str | None,
    ) -> None:
        director = self._director
        assert director is not None
        started = time.perf_counter()
        state.director_busy = True
        try:
            session = await asyncio.to_thread(self._service.get, session_id)
            decision, tokens = await asyncio.to_thread(director.decide, session, answer_in_progress)
        except Exception as exc:  # the director must never break the call
            logger.warning("Director failed: id=%s %s", session_id, type(exc).__name__)
            return
        finally:
            state.director_busy = False
        stale = seq != state.director_seq
        logger.info(
            "director: id=%s ms=%d partial=%s move=%s quality=%s stale=%s",
            session_id,
            (time.perf_counter() - started) * 1000,
            answer_in_progress is not None,
            decision.next_move,
            decision.answer_quality,
            stale,
        )
        if stale or state.ended:
            return
        await live.send_context(director_message(decision))

        def save(s: InterviewSession) -> None:
            s.llm_tokens_estimate += tokens
            key = decision.note.topic.strip()[:120] or "general"
            if key in s.director_notes or len(s.director_notes) < MAX_DIRECTOR_TOPICS:
                s.director_notes[key] = decision.note

        with contextlib.suppress(ServiceError):
            await asyncio.to_thread(self._service.update_live, session_id, save)

    async def _after_candidate(self, live: LiveSession, state: _TurnState) -> None:
        if state.close_after_answer and state.close_sent_at is None:
            state.close_sent_at = state.interviewer_turns
            await live.send_text(CLOSE)

    async def _finish_interviewer(
        self,
        session_id: str,
        client: ClientChannel,
        state: _TurnState,
        *,
        interrupted: bool = False,
    ) -> None:
        text = state.interviewer.strip()
        state.interviewer = ""
        if not text:
            return
        await self._store(session_id, client, "interviewer", text, state, source="generated")
        state.topic, state.is_followup = None, False
        state.interviewer_turns += 1
        terms = protected_terms_in(text)
        if terms:
            logger.warning(
                "Live guard flagged an interviewer turn: id=%s terms=%s", session_id, terms
            )
            await asyncio.to_thread(self._service.update_live, session_id, _count_intervention)
            state.guard_pending = True
        if interrupted:
            logger.info("Interviewer turn interrupted: id=%s", session_id)

    async def _on_tool(
        self,
        session_id: str,
        live: LiveSession,
        client: ClientChannel,
        state: _TurnState,
        call: ToolCall,
    ) -> None:
        if call.name == "log_question":
            decision = await asyncio.to_thread(
                self._service.update_live,
                session_id,
                lambda s: self._policy.on_question(s, call.args),
            )
            state.topic, state.is_followup = decision.topic, decision.is_followup
            if decision.last_question:
                state.close_after_answer = True
            state.pending_tool = (call, decision.result)
            if state.spoke:
                await self._release_tool_result(live, state)
            await client.send_event(
                {
                    "type": "progress",
                    "main_question_count": decision.result["main_questions_asked"],
                    "max_main_questions": self._policy.limits.max_main_questions,
                }
            )
        elif call.name == "end_interview":
            if state.spoke or state.spoke_since_candidate:
                state.end_requested = True
                await live.send_tool_result(call, {"ok": True})
            else:
                # Called before saying goodbye: let it speak, end after that turn.
                state.close_sent_at = state.interviewer_turns
                await live.send_tool_result(
                    call,
                    {"ok": True, "note": "Say your closing words now. Ask no question."},
                    respond=True,
                )
        else:
            await live.send_tool_result(call, {"ok": False, "error": "unknown tool"})

    async def _release_tool_result(self, live: LiveSession, state: _TurnState) -> None:
        """Send a held log_question result.

        If the model is speaking the question in this turn, the result goes silently: a
        result that asks for a response makes it add a second line ("take your time") after
        the question, which the candidate hears as a pause before they can answer. If the
        turn was only the tool call, the model is waiting, so the result asks it to speak.
        """
        if state.pending_tool is None:
            return
        call, result = state.pending_tool
        state.pending_tool = None
        await live.send_tool_result(call, result, respond=not state.spoke)

    async def _send_guard_if_needed(self, live: LiveSession, state: _TurnState) -> None:
        if state.guard_pending:
            state.guard_pending = False
            await live.send_text(GUARD)

    async def _send_close(self, session_id: str, live: LiveSession, state: _TurnState) -> None:
        state.close_sent_at = state.interviewer_turns

        def to_close(session: InterviewSession) -> None:
            session.stage = Stage.CLOSE

        await asyncio.to_thread(self._service.update_live, session_id, to_close)
        await live.send_text(CLOSE)

    async def _flush(self, session_id: str, client: ClientChannel, state: _TurnState) -> None:
        """Store any half-finished turns when the connection ends."""
        with contextlib.suppress(ServiceError):
            text = state.candidate.strip()
            state.candidate = ""
            if text:
                await self._store(session_id, client, "candidate", text, state, source="voice")
            await self._finish_interviewer(session_id, client, state, interrupted=True)


class _MicStats:
    """Logs how much microphone audio arrives and how loud it is, every few seconds."""

    INTERVAL = 5.0

    def __init__(self, session_id: str) -> None:
        self._id = session_id
        self._since = time.perf_counter()
        self._bytes = 0
        self._peak = 0

    def add(self, pcm: bytes) -> None:
        self._bytes += len(pcm)
        samples = memoryview(pcm).cast("h")
        self._peak = max(self._peak, max((abs(x) for x in samples[::8]), default=0))
        now = time.perf_counter()
        if now - self._since >= self.INTERVAL:
            seconds = self._bytes / 2 / 16_000
            logger.info(
                "live mic: id=%s audio_s=%.1f in %.1f s, peak=%d (of 32767)",
                self._id,
                seconds,
                now - self._since,
                self._peak,
            )
            self._since, self._bytes, self._peak = now, 0, 0


def _count_intervention(session: InterviewSession) -> None:
    session.guard_interventions += 1


async def _safe_send(client: ClientChannel, event: dict[str, Any]) -> None:
    with contextlib.suppress(Exception):
        await client.send_event(event)
