"""Wiring: build providers and services from settings. The only place providers are chosen."""

from datetime import timedelta

from app.config import Settings
from app.providers.live.base import LiveVoiceProvider
from app.providers.llm.base import LLMProvider
from app.providers.stt.base import SpeechToText
from app.services.cv_parser import CvParser
from app.services.director import Director
from app.services.evaluator import Evaluator
from app.services.interviews import InterviewService
from app.services.live_interview import LiveInterviewRunner
from app.services.live_policy import LivePolicy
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


def build_live(settings: Settings) -> LiveVoiceProvider | None:
    if settings.live_provider == "none":
        return None
    if settings.live_provider == "fake":
        from app.providers.live.fake import FakeLive

        return FakeLive()
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not set (or set LIVE_PROVIDER=fake or none)")
    from app.providers.live.gemini import GeminiLive

    return GeminiLive(
        api_key=settings.gemini_api_key,
        model=settings.gemini_live_model,
        voice=settings.live_voice,
        silence_ms=settings.live_silence_ms,
        language=settings.live_language,
    )


def build_limits(settings: Settings) -> Limits:
    return Limits(
        max_main_questions=settings.max_main_questions,
        min_main_questions=settings.min_main_questions,
        max_followups_per_topic=settings.max_followups_per_topic,
        time_limit=timedelta(minutes=settings.time_limit_minutes),
        max_total_turns=settings.max_total_turns,
        max_llm_tokens=settings.max_llm_tokens_per_interview,
    )


def build_live_runner(
    settings: Settings,
    service: InterviewService,
    provider: LiveVoiceProvider | None = None,
    llm: LLMProvider | None = None,
) -> LiveInterviewRunner | None:
    provider = provider or build_live(settings)
    if provider is None:
        return None
    limits = build_limits(settings)
    director = Director(llm or build_llm(settings), limits) if settings.live_director else None
    return LiveInterviewRunner(service, provider, LivePolicy(limits), director)


def build_service(
    settings: Settings,
    *,
    llm: LLMProvider | None = None,
    stt: SpeechToText | None = None,
    repo: InterviewRepository | None = None,
) -> InterviewService:
    llm = llm or build_llm(settings)
    limits = build_limits(settings)
    return InterviewService(
        repo=repo or SqliteInterviewRepository(settings.data_dir / "interviews.sqlite3"),
        parser=CvParser(
            llm, max_bytes=settings.max_cv_bytes, min_text_chars=settings.min_cv_text_chars
        ),
        orchestrator=Orchestrator(llm, limits),
        evaluator=Evaluator(llm),
        stt=stt or build_stt(settings),
        max_audio_bytes=settings.max_audio_bytes,
        director=Director(llm, limits) if settings.live_director else None,
    )
