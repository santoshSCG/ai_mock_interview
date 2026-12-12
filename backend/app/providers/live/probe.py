"""Diagnostic probe for the Gemini Live API. Prints every server message, per variant.

Run: uv run python -m app.providers.live.probe
Needs GEMINI_API_KEY (backend/.env). Prints no key and no CV data.
"""

import asyncio
import sys
import time
import traceback
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types
from google.genai import version as genai_version

from app.config import Settings
from app.providers.live.base import LiveSetup
from app.providers.live.gemini import GeminiLive
from app.services.live_interview import TOOLS

ANSWER = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "audio" / "answer_16k.pcm"
PROMPT = "Say hello in one short sentence and ask me my name."
WAIT_SECONDS = 25


def describe(message: types.LiveServerMessage) -> str:
    parts: list[str] = []
    if message.setup_complete is not None:
        parts.append("setup_complete")
    sc = message.server_content
    if sc is not None:
        if sc.model_turn and sc.model_turn.parts:
            audio = sum(
                len(p.inline_data.data or b"") for p in sc.model_turn.parts if p.inline_data
            )
            texts = [p.text for p in sc.model_turn.parts if p.text]
            if audio:
                parts.append(f"audio={audio}B")
            if texts:
                parts.append(f"text={''.join(texts)[:80]!r}")
        if sc.output_transcription and sc.output_transcription.text:
            parts.append(f"out_tx={sc.output_transcription.text!r}")
        if sc.input_transcription and sc.input_transcription.text:
            parts.append(f"in_tx={sc.input_transcription.text!r}")
        for flag in ("turn_complete", "generation_complete", "interrupted", "waiting_for_input"):
            if getattr(sc, flag, None):
                parts.append(flag)
        if sc.interaction_status is not None:
            parts.append(f"status={sc.interaction_status}")
        if sc.turn_complete_reason is not None:
            parts.append(f"reason={sc.turn_complete_reason}")
    if message.tool_call and message.tool_call.function_calls:
        parts.append(
            "tool_call=" + ",".join(f"{c.name}{c.args}" for c in message.tool_call.function_calls)
        )
    if message.tool_call_cancellation is not None:
        parts.append("tool_call_cancellation")
    if message.go_away is not None:
        parts.append(f"go_away={message.go_away.time_left}")
    if message.session_resumption_update is not None:
        u = message.session_resumption_update
        parts.append(
            f"resumption(resumable={u.resumable}, handle={'yes' if u.new_handle else 'no'})"
        )
    if message.usage_metadata is not None:
        parts.append("usage")
    if message.voice_activity is not None or message.voice_activity_detection_signal is not None:
        parts.append("vad_signal")
    return " ".join(parts) or f"other: {message.model_dump(exclude_none=True)!s:.200}"


async def run_variant(
    client: genai.Client,
    model: str,
    name: str,
    config: types.LiveConnectConfig,
    kickoff: Callable[[Any], Awaitable[None]],
    then_speak: bool = False,
    scheduling: types.FunctionResponseScheduling = types.FunctionResponseScheduling.WHEN_IDLE,
    stream_end: bool = False,
    manual_activity: bool = False,
    turns_needed: int = 1,
) -> None:
    print(f"\n=== {name} ===", flush=True)
    start = time.perf_counter()

    def ms() -> str:
        return f"{(time.perf_counter() - start) * 1000:7.0f} ms"

    try:
        async with client.aio.live.connect(model=model, config=config) as session:
            print(f"{ms()}  connected", flush=True)
            await kickoff(session)
            print(f"{ms()}  kickoff sent", flush=True)
            turns = 0

            async def listen() -> None:
                nonlocal turns
                while True:
                    async for message in session.receive():
                        print(f"{ms()}  {describe(message)}", flush=True)
                        if message.tool_call and message.tool_call.function_calls:
                            await session.send_tool_response(
                                function_responses=[
                                    types.FunctionResponse(
                                        id=c.id,
                                        name=c.name,
                                        response={"ok": True},
                                        scheduling=scheduling,
                                    )
                                    for c in message.tool_call.function_calls
                                ]
                            )
                    turns += 1
                    print(f"{ms()}  -- receive() returned (turn {turns})", flush=True)
                    if turns >= turns_needed:
                        return

            async def speak() -> None:
                if not then_speak:
                    return
                await asyncio.sleep(6)
                pcm = ANSWER.read_bytes()
                if manual_activity:
                    await session.send_realtime_input(activity_start=types.ActivityStart())
                print(
                    f"{ms()}  sending {len(pcm) / 32000:.1f}s of answer audio + 2s silence",
                    flush=True,
                )
                for i in range(0, len(pcm), 3200):
                    await session.send_realtime_input(
                        audio=types.Blob(data=pcm[i : i + 3200], mime_type="audio/pcm;rate=16000")
                    )
                    await asyncio.sleep(0.1)
                if manual_activity:
                    await session.send_realtime_input(activity_end=types.ActivityEnd())
                elif stream_end:
                    await session.send_realtime_input(audio_stream_end=True)
                else:
                    for _ in range(20):
                        await session.send_realtime_input(
                            audio=types.Blob(data=b"\x00" * 3200, mime_type="audio/pcm;rate=16000")
                        )
                        await asyncio.sleep(0.1)
                print(f"{ms()}  audio sent", flush=True)

            await asyncio.wait_for(
                asyncio.gather(listen(), speak()), timeout=WAIT_SECONDS + (15 if then_speak else 0)
            )
            print(f"{ms()}  OK", flush=True)
    except TimeoutError:
        print(f"{ms()}  TIMEOUT: no turn completed", flush=True)
    except Exception as exc:  # report everything; this is a diagnostic tool
        print(f"{ms()}  ERROR {type(exc).__name__}: {str(exc)[:400]}", flush=True)
        traceback.print_exc(limit=3)


def client_content(text: str) -> Callable[[Any], Awaitable[None]]:
    async def send(session: Any) -> None:
        await session.send_client_content(
            turns=types.Content(role="user", parts=[types.Part(text=text)]), turn_complete=True
        )

    return send


def realtime_text(text: str) -> Callable[[Any], Awaitable[None]]:
    async def send(session: Any) -> None:
        await session.send_realtime_input(text=text)

    return send


async def main() -> None:
    settings = Settings()
    if not settings.gemini_api_key:
        sys.exit("GEMINI_API_KEY is not set")
    model = sys.argv[1] if len(sys.argv) > 1 else settings.gemini_live_model
    print(
        f"google-genai {genai_version.__version__}, model {model}, python {sys.version.split()[0]}"
    )
    client = genai.Client(
        api_key=settings.gemini_api_key, http_options=types.HttpOptions(api_version="v1beta")
    )
    minimal = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )
    app_config = GeminiLive(
        api_key=settings.gemini_api_key,
        model=model,
        voice=settings.live_voice,
        silence_ms=settings.live_silence_ms,
    )._config(
        LiveSetup(system_instruction="You are a friendly screening interviewer.", tools=TOOLS)
    )
    when_idle = types.FunctionResponseScheduling.WHEN_IDLE
    interrupt = types.FunctionResponseScheduling.INTERRUPT

    manual = minimal.model_copy(
        update={
            "realtime_input_config": types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(disabled=True)
            )
        }
    )
    sensitive = minimal.model_copy(
        update={
            "realtime_input_config": types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
                )
            )
        }
    )
    await run_variant(
        client,
        model,
        "F VAD off, manual activity start/end around the answer",
        manual,
        client_content(PROMPT),
        then_speak=True,
        manual_activity=True,
        turns_needed=2,
    )
    await run_variant(
        client,
        model,
        "G VAD high sensitivity, answer + silence",
        sensitive,
        realtime_text(PROMPT),
        then_speak=True,
        turns_needed=2,
    )
    await run_variant(
        client,
        model,
        "H no tools, client_content kickoff, then answer + silence",
        minimal,
        client_content(PROMPT),
        then_speak=True,
        turns_needed=2,
    )


if __name__ == "__main__":
    asyncio.run(main())
