"""Phase 2. Interface only; no implementation in Phase 1."""

from collections.abc import Iterator
from typing import Protocol


class TextToSpeech(Protocol):
    def synthesize(self, text: str) -> Iterator[bytes]:
        """Stream audio chunks for `text`."""
        ...
