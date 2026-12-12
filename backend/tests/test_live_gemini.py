from google.genai import types

from app.providers.live.base import (
    AudioOut,
    CandidateText,
    Interrupted,
    InterviewerText,
    LiveSetup,
    ToolCall,
    TurnComplete,
)
from app.providers.live.gemini import GeminiLive, _to_events
from app.services.live_interview import TOOLS


def test_server_message_maps_to_events() -> None:
    message = types.LiveServerMessage(
        tool_call=types.LiveServerToolCall(
            function_calls=[types.FunctionCall(id="c1", name="log_question", args={"topic": "x"})]
        ),
        server_content=types.LiveServerContent(
            input_transcription=types.Transcription(text="I built"),
            model_turn=types.Content(
                parts=[types.Part(inline_data=types.Blob(data=b"\x00\x01", mime_type="audio/pcm"))]
            ),
            output_transcription=types.Transcription(text="Thanks."),
            interrupted=True,
            turn_complete=True,
        ),
    )
    assert _to_events(message) == [
        ToolCall("c1", "log_question", {"topic": "x"}),
        CandidateText("I built"),
        AudioOut(b"\x00\x01"),
        InterviewerText("Thanks."),
        Interrupted(),
        TurnComplete(),
    ]


def test_config_enables_transcription_resumption_and_non_blocking_tools() -> None:
    live = GeminiLive(api_key="test", model="gemini-3.8-live", voice="Kore", silence_ms=700)
    config = live._config(LiveSetup(system_instruction="x", tools=TOOLS))
    assert config.input_audio_transcription is not None
    assert config.output_audio_transcription is not None
    assert config.session_resumption is not None
    assert config.context_window_compression is not None
    assert config.realtime_input_config is not None
    vad = config.realtime_input_config.automatic_activity_detection
    assert vad is not None and vad.silence_duration_ms == 700
    assert config.tools is not None
    declarations = config.tools[0].function_declarations or []  # type: ignore[union-attr]
    assert {d.name for d in declarations} == {"log_question", "end_interview"}
    assert all(d.behavior == types.Behavior.NON_BLOCKING for d in declarations)
    assert config.input_audio_transcription.language_codes is None


def test_config_sets_the_transcription_language_hint() -> None:
    live = GeminiLive(
        api_key="test", model="gemini-3.8-live", voice="Kore", silence_ms=700, language="en-GB"
    )
    config = live._config(LiveSetup(system_instruction="x", tools=TOOLS))
    assert config.input_audio_transcription is not None
    assert config.input_audio_transcription.language_codes == ["en-GB"]
