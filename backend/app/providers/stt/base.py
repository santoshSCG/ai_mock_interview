from typing import Protocol


class SpeechToText(Protocol):
    """Transcribe a finished audio clip. Phase 2 adds a streaming method."""

    def transcribe(self, audio: bytes, mime_type: str) -> str:
        """Return the verbatim transcript. Raises ProviderError on failure."""
        ...
