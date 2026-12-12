"""Gemini API adapter. The only module that imports the google-genai SDK for text."""

import logging
from typing import TypeVar

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from app.providers.errors import ProviderError, StructuredOutputError

T = TypeVar("T", bound=BaseModel)
logger = logging.getLogger(__name__)


class GeminiLLM:
    def __init__(self, api_key: str, model: str) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model = model

    @property
    def model_name(self) -> str:
        return self._model

    def generate_structured(
        self, *, system: str, user: str, schema: type[T], fast: bool = False
    ) -> T:
        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=schema.model_json_schema(),
            temperature=0.4,
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)
            if fast
            else None,
        )
        try:
            response = self._client.models.generate_content(
                model=self._model, contents=user, config=config
            )
        except genai_errors.APIError as exc:
            logger.warning("Gemini call failed: code=%s", exc.code)
            raise ProviderError(f"LLM request failed ({exc.code})") from exc
        text = response.text
        if not text:
            raise StructuredOutputError("LLM returned an empty response")
        try:
            return schema.model_validate_json(text)
        except ValidationError as exc:
            raise StructuredOutputError(str(exc)) from exc
