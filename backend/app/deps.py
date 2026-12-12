"""Wiring: build providers and services from settings. The only place providers are chosen."""

from datetime import timedelta

from app.config import Settings
from app.providers.llm.base import LLMProvider
from app.providers.stt.base import SpeechToText
from app.services.cv_parser import CvParser
from app.services.evaluator import Evaluator
from app.services.interviews import InterviewService
from app.services.orchestrator import Limits, Orchestrator
from app.storage.base import InterviewRepository
from app.storage.sqlite import SqliteInterviewRepository


def build_llm(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "fake":
        from app.providers.llm.fake import FakeLLM

        return FakeLLM()
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not set (or set LLM_PROVIDER=fake)")
    from app.providers.llm.gemini import GeminiLLM

    return GeminiLLM(api_key=settings.gemini_api_key, model=settings.gemini_model)


def build_stt(settings: Settings) -> SpeechToText:
    if settings.stt_provider == "fake":
        from app.providers.stt.fake import FakeSTT

        return FakeSTT()
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not set (or set STT_PROVIDER=fake)")
    from app.providers.stt.gemini import GeminiSTT

    return GeminiSTT(api_key=settings.gemini_api_key, model=settings.gemini_stt_model)


def build_service(
    settings: Settings,
    *,
    llm: LLMProvider | None = None,
    stt: SpeechToText | None = None,
    repo: InterviewRepository | None = None,
) -> InterviewService:
    llm = llm or build_llm(settings)
    limits = Limits(
        max_main_questions=settings.max_main_questions,
        min_main_questions=settings.min_main_questions,
        max_followups_per_topic=settings.max_followups_per_topic,
        time_limit=timedelta(minutes=settings.time_limit_minutes),
        max_total_turns=settings.max_total_turns,
        max_llm_tokens=settings.max_llm_tokens_per_interview,
    )
    return InterviewService(
        repo=repo or SqliteInterviewRepository(settings.data_dir / "interviews.sqlite3"),
        parser=CvParser(
            llm, max_bytes=settings.max_cv_bytes, min_text_chars=settings.min_cv_text_chars
        ),
        orchestrator=Orchestrator(llm, limits),
        evaluator=Evaluator(llm),
        stt=stt or build_stt(settings),
        max_audio_bytes=settings.max_audio_bytes,
    )
