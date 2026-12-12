"""Application settings loaded from environment variables (and backend/.env)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # backend/.env wins over a repo-root .env when both exist.
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    gemini_api_key: str | None = None
    llm_provider: Literal["gemini", "fake"] = "gemini"
    stt_provider: Literal["gemini", "fake"] = "gemini"
    gemini_model: str = "gemini-3.8-flash"
    gemini_stt_model: str = "gemini-3.8-flash"
    # Voice mode (ADR 0002). "none" hides voice mode; the text interview still works.
    live_provider: Literal["gemini", "fake", "none"] = "gemini"
    gemini_live_model: str = "gemini-3.8-live"
    live_voice: str = "Kore"
    # Silence that ends a candidate turn. Longer = fewer cut-offs, slower replies.
    # BCP-47 hint for transcribing the candidate; empty means auto-detect.
    live_language: str = "en-GB"
    # Director agent beside the live voice (ADR 0003).
    live_director: bool = True
    live_silence_ms: int = Field(default=700, ge=200, le=3000)
    # Browser origins allowed to open the voice WebSocket (the frontend's URL).
    allowed_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    data_dir: Path = Path("./data")
    retention_days: int = Field(default=30, ge=1)

    max_cv_bytes: int = 5 * 1024 * 1024
    max_audio_bytes: int = 10 * 1024 * 1024
    min_cv_text_chars: int = 200

    max_main_questions: int = Field(default=10, ge=1)
    min_main_questions: int = Field(default=6, ge=1)
    max_followups_per_topic: int = Field(default=2, ge=0)
    time_limit_minutes: int = Field(default=15, ge=1)
    max_total_turns: int = Field(default=40, ge=4)
    # Estimated (chars / 4) prompt tokens across all LLM calls for one interview.
    max_llm_tokens_per_interview: int = Field(default=400_000, ge=10_000)
    purge_interval_minutes: int = Field(default=60, ge=1)

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
