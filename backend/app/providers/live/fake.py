"""Scripted Live provider for tests and LIVE_PROVIDER=fake (demo, Playwright).

It answers text input, and treats every `audio_seconds_per_answer` of microphone audio as
one spoken answer with a fixed transcript. Like the real model (probe, 2026-12-12), it first
calls `log_question` in a turn of its own and only speaks the question once the tool result
arrives with respond=True; with a silent result it stays quiet.

With `speak_with_tool=True` it behaves like the real model in the 2026-12-12 18:44 run:
it speaks the question and calls `log_question` in the same turn, and a result with
respond=True makes it add a filler line after the question.
"""

import asyncio
import math
import struct
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

from app.models.interview import STAGE_ORDER, Stage
from app.providers.live.base import (
    INPUT_SAMPLE_RATE,
    OUTPUT_SAMPLE_RATE,
    AudioOut,
    CandidateText,
    InterviewerText,
    LiveEvent,
    LiveSetup,
    ToolCall,
    TurnComplete,
)

SPOKEN_ANSWER = "I have five years of experience building ML systems."
FILLER = "Take your time."
_ASKING_STAGES = [s for s in STAGE_ORDER if s is not Stage.CLOSE]


def _tone(seconds: float) -> bytes:
    n = int(seconds * OUTPUT_SAMPLE_RATE)
    return struct.pack(
        f"<{n}h",
        *(int(2000 * math.sin(2 * math.pi * 220 * i / OUTPUT_SAMPLE_RATE)) for i in range(n)),
    )


class FakeLiveSession:
    def __init__(
        self,
        audio_seconds_per_answer: float,
        speech_seconds: float,
        question_texts: list[str] | None = None,
        *,
        speak_with_tool: bool = False,
    ) -> None:
        self._speak_with_tool = speak_with_tool
        self._queue: asyncio.Queue[LiveEvent | None] = asyncio.Queue()
        self._audio_bytes_per_answer = int(audio_seconds_per_answer * INPUT_SAMPLE_RATE * 2)
        self._audio_bytes = 0
        self._speech = _tone(speech_seconds)
        self._questions = 0
        self._closing = False
        self._closing_after_answer = False
        self._pending_question: str | None = None
        self._question_texts = list(question_texts or [])
        self.received_text: list[str] = []
        self.context: list[str] = []
        self.tool_results: list[tuple[str, dict[str, Any], bool]] = []

    async def send_audio(self, pcm: bytes) -> None:
        if self._closing:
            return
        self._audio_bytes += len(pcm)
        if self._audio_bytes >= self._audio_bytes_per_answer:
            self._audio_bytes = 0
            await self._queue.put(CandidateText(SPOKEN_ANSWER))
            self._next_question()

    async def send_text(self, text: str) -> None:
        self.received_text.append(text)
        if text.startswith("[control]") and "close" in text.lower():
            self._close()
        elif not self._closing:
            self._next_question()

    async def send_context(self, text: str) -> None:
        self.context.append(text)

    async def send_tool_result(
        self, call: ToolCall, result: dict[str, Any], *, respond: bool = False
    ) -> None:
        self.tool_results.append((call.name, result, respond))
        if result.get("close_after_answer"):
            self._closing_after_answer = True
        if call.name == "log_question" and respond and self._speak_with_tool:
            self._say(FILLER)
        elif call.name == "log_question" and respond and self._pending_question:
            text, self._pending_question = self._pending_question, None
            self._say(text)

    def _say(self, text: str) -> None:
        half = len(text) // 2
        self._queue.put_nowait(InterviewerText(text[:half]))
        self._queue.put_nowait(AudioOut(self._speech))
        self._queue.put_nowait(InterviewerText(text[half:]))
        self._queue.put_nowait(TurnComplete())

    def _next_question(self) -> None:
        if self._closing_after_answer:
            self._close()
            return
        self._questions += 1
        stage = _ASKING_STAGES[min(self._questions // 2, len(_ASKING_STAGES) - 1)]
        self._queue.put_nowait(
            ToolCall(
                call_id=f"q{self._questions}",
                name="log_question",
                args={
                    "stage": stage.value,
                    "topic": f"topic {self._questions}",
                    "is_followup": False,
                },
            )
        )
        default = f"Question {self._questions}: tell me about {stage.value.replace('_', ' ')}."
        self._pending_question = self._question_texts.pop(0) if self._question_texts else default
        if self._speak_with_tool:
            text, self._pending_question = self._pending_question, None
            self._say(text)
        else:
            self._queue.put_nowait(TurnComplete())

    def _close(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._say("Thank you for your time today. That is the end of the interview.")
        self._queue.put_nowait(ToolCall(call_id="end", name="end_interview", args={}))
        self._queue.put_nowait(TurnComplete())

    async def events(self) -> AsyncIterator[LiveEvent]:
        while True:
            event = await self._queue.get()
            if event is None:
                return
            yield event

    def stop(self) -> None:
        self._queue.put_nowait(None)


class FakeLive:
    def __init__(
        self,
        audio_seconds_per_answer: float = 2.0,
        speech_seconds: float = 0.4,
        question_texts: list[str] | None = None,
        speak_with_tool: bool = False,
    ) -> None:
        self.speak_with_tool = speak_with_tool
        self.audio_seconds_per_answer = audio_seconds_per_answer
        self.speech_seconds = speech_seconds
        self.question_texts = question_texts
        self.setups: list[LiveSetup] = []
        self.sessions: list[FakeLiveSession] = []

    @property
    def model_name(self) -> str:
        return "fake-live"

    def connect(self, setup: LiveSetup) -> AbstractAsyncContextManager[FakeLiveSession]:
        @asynccontextmanager
        async def cm() -> AsyncIterator[FakeLiveSession]:
            self.setups.append(setup)
            session = FakeLiveSession(
                self.audio_seconds_per_answer,
                self.speech_seconds,
                self.question_texts,
                speak_with_tool=self.speak_with_tool,
            )
            self.sessions.append(session)
            try:
                yield session
            finally:
                session.stop()

        return cm()
