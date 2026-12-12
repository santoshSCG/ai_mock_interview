"""Gemini API speech-to-text adapter (batch clip transcription)."""

import logging

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.prompts import load_prompt
from app.providers.errors import ProviderError

logger = logging.getLogger(__name__)


class GeminiSTT:
    def __init__(self, api_key: str, model: str) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._prompt = load_prompt("stt_transcribe", "v1")

    def transcribe(self, audio: bytes, mime_type: str) -> str:
        try:
            response = self._client.models.generate_content(
                model=self._model,
                contents=[types.Part.from_bytes(data=audio, mime_type=mime_type), self._prompt],
                config=types.GenerateContentConfig(temperature=0.0),
            )
        except genai_errors.APIError as exc:
            logger.warning("Gemini transcription failed: code=%s", exc.code)
            raise ProviderError(f"Transcription failed ({exc.code})") from exc
        return (response.text or "").strip()
