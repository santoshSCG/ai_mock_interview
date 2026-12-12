"""Phase 3. Interface only; no implementation in Phase 1."""

from collections.abc import Iterator
from typing import Protocol


class AvatarRenderer(Protocol):
    def render(self, audio_chunks: Iterator[bytes]) -> Iterator[bytes]:
        """Turn interviewer audio into lip-synced video or animation frames."""
        ...
