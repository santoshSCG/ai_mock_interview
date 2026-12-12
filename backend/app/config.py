"""Application settings loaded from environment variables (and backend/.env)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    gemini_api_key: str | None = None
    llm_provider: Literal["gemini", "fake"] = "gemini"
    stt_provider: Literal["gemini", "fake"] = "gemini"
    gemini_model: str = "gemini-3.8-flash"
    gemini_stt_model: str = "gemini-3.8-flash"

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

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
