from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from app.models.director import DirectorBrief, TopicNote
from app.models.profile import CandidateProfile
from app.models.report import FeedbackReport


def utcnow() -> datetime:
    return datetime.now(UTC)


class Stage(StrEnum):
    """Interview state machine stages, in order."""

    INTRO = "intro"
    CV_WALKTHROUGH = "cv_walkthrough"
    PROBE_CLAIMS = "probe_claims"
    MOTIVATION_FIT = "motivation_fit"
    LOGISTICS = "logistics"
    CANDIDATE_QUESTIONS = "candidate_questions"
    CLOSE = "close"


STAGE_ORDER: list[Stage] = list(Stage)


class InterviewType(StrEnum):
    CV_SCREENING = "cv_screening"


class Turn(BaseModel):
    speaker: Literal["interviewer", "candidate"]
    text: str
    timestamp: datetime = Field(default_factory=utcnow)
    stage: Stage
    topic: str | None = None
    is_followup: bool = False
    source: Literal["typed", "voice", "generated"] = "generated"


class PlannedTopic(BaseModel):
    stage: Stage
    topic: str
    cv_evidence: str = Field(description="What on the CV motivates this topic")
    goal: str = Field(description="What the interviewer wants to learn")


class InterviewPlan(BaseModel):
    topics: list[PlannedTopic]


SessionState = Literal["created", "in_progress", "completed", "abandoned"]
InterviewMode = Literal["text", "live"]


class InterviewSession(BaseModel):
    id: str
    created_at: datetime = Field(default_factory=utcnow)
    started_at: datetime | None = None
    ended_at: datetime | None = None
    state: SessionState = "created"
    ended_early: bool = False

    target_role: str | None = None
    interview_type: InterviewType | None = None
    job_description: str | None = None
    profile: CandidateProfile

    stage: Stage = Stage.INTRO
    plan: list[PlannedTopic] = Field(default_factory=list)
    turns: list[Turn] = Field(default_factory=list)
    main_question_count: int = 0
    current_topic_followups: int = 0
    llm_tokens_estimate: int = 0
    # "text": REST orchestrator (Phase 1). "live": Gemini Live voice conversation (ADR 0002).
    mode: InterviewMode | None = None
    # Live mode only: times the guard flagged a spoken question and made the model retract it.
    guard_interventions: int = 0
    # Director agent notebook, keyed by topic (ADR 0003). Deleted with the session.
    director_notes: dict[str, TopicNote] = Field(default_factory=dict)
    director_brief: DirectorBrief | None = None

    model: str | None = None
    prompt_versions: dict[str, str] = Field(default_factory=dict)
    report: FeedbackReport | None = None
