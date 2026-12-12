from datetime import datetime
from typing import Protocol

from app.models.interview import InterviewSession


class InterviewRepository(Protocol):
    """Every data store must support deletion by session ID (project rule)."""

    def add(self, session: InterviewSession) -> None: ...

    def get(self, session_id: str) -> InterviewSession | None: ...

    def save(self, session: InterviewSession) -> None: ...

    def delete(self, session_id: str) -> bool: ...

    def delete_older_than(self, cutoff: datetime) -> int: ...
