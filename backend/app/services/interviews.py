"""Application service: ties storage, parser, orchestrator, evaluator and STT together.

The raw CV file is not stored; only the parsed profile is kept (store the minimum).
Raw audio is never stored.
"""

import logging
import secrets
import threading
import weakref
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

from app.models.interview import InterviewSession, InterviewType, Turn
from app.models.profile import CandidateProfile
from app.models.report import FeedbackReport
from app.providers.errors import ProviderError
from app.providers.stt.base import SpeechToText
from app.services.cv_parser import PROMPT_NAME as CV_PROMPT_NAME
from app.services.cv_parser import PROMPT_VERSION as CV_PROMPT_VERSION
from app.services.cv_parser import CvParser
from app.services.errors import ConflictError, InvalidInputError, NotFoundError, UpstreamError
from app.services.evaluator import Evaluator
from app.services.orchestrator import Orchestrator
from app.storage.base import InterviewRepository

ALLOWED_AUDIO_TYPES = {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav"}
logger = logging.getLogger(__name__)


class _Lock:
    """threading.Lock cannot be weak-referenced, so wrap it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()

    def __enter__(self) -> None:
        self._lock.acquire()

    def __exit__(self, *_exc: object) -> None:
        self._lock.release()


class InterviewService:
    def __init__(
        self,
        repo: InterviewRepository,
        parser: CvParser,
        orchestrator: Orchestrator,
        evaluator: Evaluator,
        stt: SpeechToText,
        *,
        max_audio_bytes: int,
    ) -> None:
        self._repo = repo
        self._parser = parser
        self._orchestrator = orchestrator
        self._evaluator = evaluator
        self._stt = stt
        self._max_audio_bytes = max_audio_bytes
        # Weak values: a lock lives only while some request holds it.
        self._locks: weakref.WeakValueDictionary[str, _Lock] = weakref.WeakValueDictionary()
        self._locks_guard = threading.Lock()

    @property
    def orchestrator(self) -> Orchestrator:
        return self._orchestrator

    @contextmanager
    def _locked(self, session_id: str) -> Iterator[InterviewSession]:
        """Serialise read-modify-write on one session (double clicks, retries)."""
        with self._locks_guard:
            lock = self._locks.get(session_id)
            if lock is None:
                lock = _Lock()
                self._locks[session_id] = lock
        with lock:
            session = self._repo.get(session_id)
            if session is None:
                raise NotFoundError("Interview not found.")
            yield session
            self._repo.save(session)

    def create_from_cv(self, filename: str, data: bytes) -> InterviewSession:
        profile: CandidateProfile = self._parser.parse(filename, data)
        session = InterviewSession(
            id=secrets.token_urlsafe(16),
            profile=profile,
            model=self._parser.model_name,
            prompt_versions={CV_PROMPT_NAME: CV_PROMPT_VERSION},
        )
        self._repo.add(session)
        logger.info("Interview created: id=%s", session.id)
        return session

    def get(self, session_id: str) -> InterviewSession:
        session = self._repo.get(session_id)
        if session is None:
            raise NotFoundError("Interview not found.")
        return session

    def configure(
        self,
        session_id: str,
        *,
        target_role: str,
        interview_type: InterviewType,
        job_description: str | None,
    ) -> InterviewSession:
        with self._locked(session_id) as session:
            if session.state != "created":
                raise ConflictError("The interview has already started.")
            session.target_role = target_role.strip()
            session.interview_type = interview_type
            session.job_description = (job_description or "").strip() or None
        return session

    def start(self, session_id: str) -> tuple[InterviewSession, Turn]:
        with self._locked(session_id) as session:
            turn = self._orchestrator.start(session)
        return session, turn

    def answer(self, session_id: str, text: str, source: str) -> tuple[InterviewSession, Turn]:
        with self._locked(session_id) as session:
            turn = self._orchestrator.answer(session, text, source)
        return session, turn

    def end(self, session_id: str) -> InterviewSession:
        with self._locked(session_id) as session:
            self._orchestrator.end_early(session)
        return session

    def transcribe(self, session_id: str, audio: bytes, mime_type: str) -> str:
        session = self.get(session_id)
        if session.state != "in_progress":
            raise ConflictError("This interview is not in progress.")
        base_type = mime_type.split(";")[0].strip().lower()
        if base_type not in ALLOWED_AUDIO_TYPES:
            raise InvalidInputError("Unsupported audio format.")
        if not audio:
            raise InvalidInputError("The recording is empty.")
        if len(audio) > self._max_audio_bytes:
            raise InvalidInputError("The recording is too long.")
        try:
            return self._stt.transcribe(audio, base_type)
        except ProviderError as exc:
            raise UpstreamError(f"Transcription: {exc}") from exc

    def report(self, session_id: str) -> FeedbackReport:
        with self._locked(session_id) as session:
            if session.report is None:
                session.report = self._evaluator.evaluate(session)
            report = session.report
        return report

    def delete(self, session_id: str) -> None:
        if not self._repo.delete(session_id):
            raise NotFoundError("Interview not found.")
        logger.info("Interview deleted: id=%s", session_id)

    def purge_older_than(self, cutoff: datetime) -> int:
        return self._repo.delete_older_than(cutoff)
