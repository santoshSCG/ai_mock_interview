"""Realtime speech-to-speech interface (Phase 2). Business logic depends only on this.

Audio in is 16-bit little-endian mono PCM at INPUT_SAMPLE_RATE; audio out is the same
format at OUTPUT_SAMPLE_RATE.
"""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from typing import Any, Protocol

INPUT_SAMPLE_RATE = 16_000
OUTPUT_SAMPLE_RATE = 24_000


@dataclass(frozen=True)
class ToolSpec:
    """A function the model may call. Calls never block the model's speech."""

    name: str
    description: str
    parameters: dict[str, Any] = field(default_factory=dict)  # JSON Schema object


@dataclass(frozen=True)
class LiveSetup:
    system_instruction: str
    tools: list[ToolSpec] = field(default_factory=list)


@dataclass(frozen=True)
class AudioOut:
    data: bytes


@dataclass(frozen=True)
class InterviewerText:
    """A piece of the transcript of what the model is saying (append to the current turn)."""

    text: str


@dataclass(frozen=True)
class CandidateText:
    """A piece of the transcript of what the candidate is saying."""

    text: str


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    args: dict[str, Any]


@dataclass(frozen=True)
class Interrupted:
    """The candidate started speaking; the model stopped. Drop queued audio."""


@dataclass(frozen=True)
class TurnComplete:
    """The model finished its turn."""


LiveEvent = AudioOut | InterviewerText | CandidateText | ToolCall | Interrupted | TurnComplete


class LiveSession(Protocol):
    async def send_audio(self, pcm: bytes) -> None:
        """Stream microphone audio (INPUT_SAMPLE_RATE PCM)."""
        ...

    async def send_text(self, text: str) -> None:
        """Send text as user input; the model responds to it."""
        ...

    async def send_context(self, text: str) -> None:
        """Add text to the model's context without asking it to respond."""
        ...

    async def send_tool_result(
        self, call: ToolCall, result: dict[str, Any], *, respond: bool = False
    ) -> None:
        """Answer a tool call. respond=False adds it to context silently; True lets the
        model react when it is next idle."""
        ...

    def events(self) -> AsyncIterator[LiveEvent]:
        """Server events until the session ends. Raises ProviderError on failure.

        Implementations reconnect transparently (session resumption) when they can.
        """
        ...


class LiveVoiceProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    def connect(self, setup: LiveSetup) -> AbstractAsyncContextManager[LiveSession]: ...
