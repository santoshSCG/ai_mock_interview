"""Application service: ties storage, parser, orchestrator, evaluator, STT and TTS together.

The raw CV file is not stored; only the parsed profile is kept (store the minimum).
Raw audio (candidate or interviewer) is never stored.

Latency (ADR 0002): the interview plan is prepared in the background when setup is saved,
and the report as soon as the interview completes. Background jobs run outside the
session lock and write their result back under it only if the session still wants it.
"""

import logging
import secrets
import threading
import weakref
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import contextmanager
from datetime import datetime

from app.models.interview import InterviewSession, InterviewType, Stage, Turn, utcnow
from app.models.profile import CandidateProfile
from app.models.report import FeedbackReport
from app.providers.errors import ProviderError
from app.providers.stt.base import SpeechToText
from app.services.cv_parser import PROMPT_NAME as CV_PROMPT_NAME
from app.services.cv_parser import PROMPT_VERSION as CV_PROMPT_VERSION
from app.services.cv_parser import CvParser
from app.services.director import BRIEF_PROMPT, Director
from app.services.errors import ConflictError, InvalidInputError, NotFoundError, UpstreamError
from app.services.evaluator import Evaluator
from app.services.orchestrator import PLAN_PROMPT, Orchestrator
from app.services.timing import timed
from app.storage.base import InterviewRepository

ALLOWED_AUDIO_TYPES = {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav"}
# How long a request waits for a background job before doing the work itself.
BACKGROUND_WAIT_SECONDS = 60.0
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
        background: ThreadPoolExecutor | None = None,
        director: Director | None = None,
    ) -> None:
        self._director = director
        self._repo = repo
        self._parser = parser
        self._orchestrator = orchestrator
        self._evaluator = evaluator
        self._stt = stt
        self._max_audio_bytes = max_audio_bytes
        self._background = background or ThreadPoolExecutor(
            max_workers=4, thread_name_prefix="background"
        )
        self._jobs: dict[tuple[str, str], Future[None]] = {}
        self._jobs_guard = threading.Lock()
        self._live_active: set[str] = set()
        # Weak values: a lock lives only while some request holds it.
        self._locks: weakref.WeakValueDictionary[str, _Lock] = weakref.WeakValueDictionary()
        self._locks_guard = threading.Lock()

    @property
    def orchestrator(self) -> Orchestrator:
        return self._orchestrator

    def shutdown(self) -> None:
        self._background.shutdown(wait=False, cancel_futures=True)

    # background jobs

    def _submit(self, kind: str, session_id: str, job: Callable[[], None]) -> None:
        def run() -> None:
            try:
                job()
            except NotFoundError:
                pass  # Deleted meanwhile.
            except Exception:
                # The foreground request will redo the work and surface any error.
                logger.warning("Background %s failed: id=%s", kind, session_id, exc_info=True)

        with self._jobs_guard:
            self._jobs[(kind, session_id)] = self._background.submit(run)

    def _wait(self, kind: str, session_id: str) -> None:
        with self._jobs_guard:
            future = self._jobs.get((kind, session_id))
        if future is None:
            return
        try:
            future.result(timeout=BACKGROUND_WAIT_SECONDS)
        except FutureTimeout:
            logger.warning("Background %s still running: id=%s", kind, session_id)
        finally:
            with self._jobs_guard:
                if self._jobs.get((kind, session_id)) is future and future.done():
                    del self._jobs[(kind, session_id)]

    def _prepare_plan(self, session_id: str) -> None:
        snapshot = self.get(session_id)
        if snapshot.state != "created" or snapshot.plan:
            return
        with timed("background:plan"):
            topics, tokens = self._orchestrator.make_plan(snapshot)
        with self._locked(session_id) as session:
            same_setup = (
                session.target_role == snapshot.target_role
                and session.interview_type == snapshot.interview_type
                and session.job_description == snapshot.job_description
            )
            if session.state == "created" and not session.plan and same_setup:
                session.plan = topics
                session.llm_tokens_estimate += tokens
            planned = session.model_copy(deep=True) if session.plan is topics else None
        if self._director is not None and planned is not None:
            self._prepare_brief(session_id, planned)

    def _prepare_brief(self, session_id: str, planned: InterviewSession) -> None:
        """The director reads the CV and plan and writes the opening brief (ADR 0003)."""
        director = self._director
        assert director is not None
        with timed("background:brief"):
            brief, tokens = director.brief(planned)
        with self._locked(session_id) as session:
            if session.state in ("created", "in_progress") and session.plan == planned.plan:
                session.director_brief = brief
                session.llm_tokens_estimate += tokens

    def _prepare_report(self, session_id: str) -> None:
        snapshot = self.get(session_id)
        if snapshot.state != "completed" or snapshot.report is not None:
            return
        with timed("background:report"):
            report = self._evaluator.evaluate(snapshot)
        with self._locked(session_id) as session:
            if session.report is None and len(session.turns) == len(snapshot.turns):
                session.report = report

    def _after_turn(self, session: InterviewSession) -> None:
        if session.state == "completed" and session.report is None:
            self._submit("report", session.id, lambda: self._prepare_report(session.id))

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
            session.plan = []  # Any earlier plan was for a different setup.
            session.director_brief = None
        self._submit("plan", session_id, lambda: self._prepare_plan(session_id))
        return session

    def start(self, session_id: str) -> tuple[InterviewSession, Turn]:
        self._wait("plan", session_id)
        with timed("start"), self._locked(session_id) as session:
            if session.mode == "live":
                raise ConflictError("This interview runs in voice mode.")
            turn = self._orchestrator.start(session)
            session.mode = "text"
        return session, turn

    def answer(self, session_id: str, text: str, source: str) -> tuple[InterviewSession, Turn]:
        with timed("answer"), self._locked(session_id) as session:
            if session.mode == "live":
                raise ConflictError("This interview runs in voice mode.")
            turn = self._orchestrator.answer(session, text, source)
        self._after_turn(session)
        return session, turn

    # live (voice) mode, driven by LiveInterviewRunner

    def begin_live(
        self, session_id: str, *, model: str, prompt_versions: dict[str, str]
    ) -> tuple[InterviewSession, bool]:
        """Claim the session for one live connection. Returns (session, resumed)."""
        self._wait("plan", session_id)
        with self._jobs_guard:
            if session_id in self._live_active:
                raise ConflictError("This interview is already open in another window.")
            self._live_active.add(session_id)
        try:
            with timed("live:begin"), self._locked(session_id) as session:
                if session.state == "in_progress" and session.mode == "live":
                    return session, True
                if session.state != "created":
                    raise ConflictError("This interview has already started or finished.")
                if not session.target_role or not session.interview_type:
                    raise ConflictError("Choose a target role and interview type first.")
                if not session.plan:
                    topics, tokens = self._orchestrator.make_plan(session)
                    session.plan = topics
                    session.llm_tokens_estimate += tokens
                session.mode = "live"
                session.state = "in_progress"
                session.started_at = utcnow()
                session.stage = Stage.INTRO
                session.model = model
                session.prompt_versions.update({PLAN_PROMPT[0]: PLAN_PROMPT[1], **prompt_versions})
                if session.director_brief is not None:
                    session.prompt_versions[BRIEF_PROMPT[0]] = BRIEF_PROMPT[1]
            return session, False
        except BaseException:
            self.release_live(session_id)
            raise

    def release_live(self, session_id: str) -> None:
        with self._jobs_guard:
            self._live_active.discard(session_id)

    def update_live[T](self, session_id: str, change: Callable[[InterviewSession], T]) -> T:
        """Apply `change` to a live session under its lock and save it."""
        with self._locked(session_id) as session:
            if session.mode != "live" or session.state != "in_progress":
                raise ConflictError("This interview is not in progress.")
            return change(session)

    def finish_live(self, session_id: str, *, early: bool) -> InterviewSession:
        with self._locked(session_id) as session:
            if session.state == "in_progress":
                session.state = "completed"
                session.ended_at = utcnow()
                session.ended_early = early
        self._after_turn(session)
        return session

    def end(self, session_id: str) -> InterviewSession:
        with self._locked(session_id) as session:
            self._orchestrator.end_early(session)
        self._after_turn(session)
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
            with timed("stt"):
                return self._stt.transcribe(audio, base_type)
        except ProviderError as exc:
            raise UpstreamError(f"Transcription: {exc}") from exc

    def report(self, session_id: str) -> FeedbackReport:
        self._wait("report", session_id)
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
