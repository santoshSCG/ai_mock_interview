"""Request and response bodies for the HTTP API."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.interview import InterviewMode, InterviewType, SessionState, Stage, Turn
from app.models.profile import ProfileSummary


class InterviewCreated(BaseModel):
    id: str
    profile_summary: ProfileSummary


class InterviewSetup(BaseModel):
    target_role: str = Field(min_length=2, max_length=100)
    interview_type: InterviewType
    job_description: str | None = Field(default=None, max_length=10_000)


class CandidateAnswer(BaseModel):
    text: str = Field(min_length=1, max_length=5_000)
    source: Literal["typed", "voice"] = "typed"


class InterviewerMessage(BaseModel):
    text: str
    stage: Stage
    is_final: bool
    main_question_count: int
    max_main_questions: int


class Transcription(BaseModel):
    text: str


class InterviewView(BaseModel):
    id: str
    state: SessionState
    stage: Stage
    target_role: str | None
    interview_type: InterviewType | None
    profile_summary: ProfileSummary
    turns: list[Turn]
    main_question_count: int
    max_main_questions: int
    started_at: datetime | None
    has_report: bool
    mode: InterviewMode | None


class Option(BaseModel):
    id: str
    label: str
    enabled: bool


class Meta(BaseModel):
    roles: list[Option]
    interview_types: list[Option]
    voice_mode_enabled: bool
