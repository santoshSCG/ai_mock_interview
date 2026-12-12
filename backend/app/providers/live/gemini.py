"""Gemini Live API adapter. The only module that imports the google-genai Live SDK.

Handles session resumption: the server sends resumption handles and a goAway before it
closes a connection (about every 10 minutes). On goAway, or if the connection drops after
a handle was received, a new connection is opened with the latest handle and the events
stream continues. Context window compression lifts the 15-minute audio session limit.
"""

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.providers.errors import ProviderError
from app.providers.live.base import (
    INPUT_SAMPLE_RATE,
    AudioOut,
    CandidateText,
    Interrupted,
    InterviewerText,
    LiveEvent,
    LiveSetup,
    ToolCall,
    TurnComplete,
)

logger = logging.getLogger(__name__)
_AUDIO_MIME = f"audio/pcm;rate={INPUT_SAMPLE_RATE}"
MAX_RECONNECTS = 5


class GeminiLive:
    def __init__(
        self, api_key: str, model: str, voice: str, silence_ms: int, language: str = ""
    ) -> None:
        # Live models are served on v1beta; the SDK default (v1) does not list them.
        self._client = genai.Client(
            api_key=api_key, http_options=types.HttpOptions(api_version="v1beta")
        )
        self._model = model
        self._voice = voice
        self._silence_ms = silence_ms
        self._language = language

    @property
    def model_name(self) -> str:
        return self._model

    def connect(self, setup: LiveSetup) -> AbstractAsyncContextManager["GeminiLiveSession"]:
        @asynccontextmanager
        async def cm() -> AsyncIterator[GeminiLiveSession]:
            session = GeminiLiveSession(self._client, self._model, self._config(setup))
            await session.open()
            try:
                yield session
            finally:
                await session.close()

        return cm()

    def _config(self, setup: LiveSetup) -> types.LiveConnectConfig:
        tools = [
            types.Tool(
                function_declarations=[
                    types.FunctionDeclaration(
                        name=t.name,
                        description=t.description,
                        parameters_json_schema=t.parameters or {"type": "object"},
                        behavior=types.Behavior.NON_BLOCKING,
                    )
                    for t in setup.tools
                ]
            )
        ]
        return types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            system_instruction=setup.system_instruction,
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self._voice)
                )
            ),
            # A language hint stops short English answers being transcribed as another language.
            input_audio_transcription=types.AudioTranscriptionConfig(
                language_codes=[self._language] if self._language else None
            ),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    silence_duration_ms=self._silence_ms
                ),
                activity_handling=types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS,
            ),
            session_resumption=types.SessionResumptionConfig(),
            context_window_compression=types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow()
            ),
            tools=tools if setup.tools else None,
        )


class GeminiLiveSession:
    def __init__(self, client: genai.Client, model: str, config: types.LiveConnectConfig):
        self._client = client
        self._model = model
        self._config = config
        self._cm: AbstractAsyncContextManager[Any] | None = None
        self._session: Any = None
        self._handle: str | None = None
        self._send_lock = asyncio.Lock()
        self._reconnects = 0

    async def open(self) -> None:
        config = self._config
        if self._handle:
            config = config.model_copy(
                update={"session_resumption": types.SessionResumptionConfig(handle=self._handle)}
            )
        try:
            self._cm = self._client.aio.live.connect(model=self._model, config=config)
            self._session = await self._cm.__aenter__()
        except Exception as exc:  # SDK raises APIError or websockets errors
            self._cm = None
            logger.warning("Gemini Live connect failed: %s", type(exc).__name__)
            raise ProviderError("Could not connect to the live voice service") from exc

    async def close(self) -> None:
        cm, self._cm, self._session = self._cm, None, None
        if cm is not None:
            with contextlib.suppress(Exception):
                await cm.__aexit__(None, None, None)

    async def _reconnect(self) -> None:
        if not self._handle or self._reconnects >= MAX_RECONNECTS:
            raise ProviderError("The live voice connection closed")
        self._reconnects += 1
        logger.info("Gemini Live reconnecting with resumption handle (%d)", self._reconnects)
        async with self._send_lock:
            await self.close()
            await self.open()

    async def send_audio(self, pcm: bytes) -> None:
        async with self._send_lock:
            if self._session is not None:
                await self._session.send_realtime_input(
                    audio=types.Blob(data=pcm, mime_type=_AUDIO_MIME)
                )

    async def send_text(self, text: str) -> None:
        async with self._send_lock:
            if self._session is not None:
                await self._session.send_realtime_input(text=text)

    async def send_context(self, text: str) -> None:
        # turn_complete=False: context only; the model replies when the candidate stops.
        async with self._send_lock:
            if self._session is not None:
                await self._session.send_client_content(
                    turns=types.Content(role="user", parts=[types.Part(text=text)]),
                    turn_complete=False,
                )

    async def send_tool_result(
        self, call: ToolCall, result: dict[str, Any], *, respond: bool = False
    ) -> None:
        scheduling = (
            types.FunctionResponseScheduling.WHEN_IDLE
            if respond
            else types.FunctionResponseScheduling.SILENT
        )
        async with self._send_lock:
            if self._session is not None:
                await self._session.send_tool_response(
                    function_responses=[
                        types.FunctionResponse(
                            id=call.call_id,
                            name=call.name,
                            response=result,
                            scheduling=scheduling,
                        )
                    ]
                )

    async def events(self) -> AsyncIterator[LiveEvent]:
        while True:
            session = self._session
            if session is None:
                return
            go_away = False
            stats = _TurnStats()
            try:
                # receive() yields one model turn; the outer loop asks for the next one.
                async for message in session.receive():
                    stats.add(message)
                    if message.session_resumption_update:
                        update = message.session_resumption_update
                        if update.resumable and update.new_handle:
                            self._handle = update.new_handle
                    if message.go_away is not None:
                        # Let the current turn finish, then move to a new connection.
                        logger.info("Gemini Live goAway: time_left=%s", message.go_away.time_left)
                        go_away = True
                    for event in _to_events(message):
                        yield event
                stats.log()
            except genai_errors.APIError as exc:
                if exc.code == 1000 and self._session is None:
                    return  # closed by us
                logger.info("Gemini Live connection ended: code=%s", exc.code)
                await self._reconnect()
                continue
            if go_away:
                await self._reconnect()


class _TurnStats:
    """Per-turn counters for diagnostics. Logs sizes and flags only, never content."""

    def __init__(self) -> None:
        self.start = time.perf_counter()
        self.counts: dict[str, int] = {}

    def add(self, message: types.LiveServerMessage) -> None:
        def bump(key: str, n: int = 1) -> None:
            self.counts[key] = self.counts.get(key, 0) + n

        sc = message.server_content
        if message.tool_call and message.tool_call.function_calls:
            for fc in message.tool_call.function_calls:
                bump(f"tool:{fc.name}")
        if sc is None:
            return
        if sc.model_turn and sc.model_turn.parts:
            bump(
                "audio_bytes",
                sum(len(p.inline_data.data or b"") for p in sc.model_turn.parts if p.inline_data),
            )
        if sc.output_transcription and sc.output_transcription.text:
            bump("out_tx_chars", len(sc.output_transcription.text))
        if sc.input_transcription and sc.input_transcription.text:
            bump("in_tx_chars", len(sc.input_transcription.text))
        if sc.interrupted:
            bump("interrupted")
        if sc.turn_complete:
            bump("turn_complete")

    def log(self) -> None:
        logger.info(
            "live turn: ms=%d %s",
            (time.perf_counter() - self.start) * 1000,
            " ".join(f"{k}={v}" for k, v in sorted(self.counts.items())) or "empty",
        )


def _to_events(message: types.LiveServerMessage) -> list[LiveEvent]:
    events: list[LiveEvent] = []
    if message.tool_call and message.tool_call.function_calls:
        for fc in message.tool_call.function_calls:
            events.append(ToolCall(call_id=fc.id or "", name=fc.name or "", args=fc.args or {}))
    content = message.server_content
    if content is None:
        return events
    if content.input_transcription and content.input_transcription.text:
        events.append(CandidateText(content.input_transcription.text))
    if content.model_turn and content.model_turn.parts:
        for part in content.model_turn.parts:
            if part.inline_data and part.inline_data.data:
                events.append(AudioOut(part.inline_data.data))
    if content.output_transcription and content.output_transcription.text:
        events.append(InterviewerText(content.output_transcription.text))
    if content.interrupted:
        events.append(Interrupted())
    if content.turn_complete:
        events.append(TurnComplete())
    return events
