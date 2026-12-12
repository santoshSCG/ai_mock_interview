from typing import Literal

from pydantic import BaseModel, Field

Outcome = Literal["proceed", "borderline", "not_yet"]


class EvidenceQuote(BaseModel):
    turn_index: int = Field(description="Index of the transcript turn the quote comes from")
    quote: str = Field(description="Verbatim excerpt from that turn")


class QuestionFeedback(BaseModel):
    question: str
    answer_summary: str
    score: int = Field(ge=1, le=5)
    notes: str
    evidence: list[EvidenceQuote]


class DimensionScore(BaseModel):
    score: int = Field(ge=1, le=5)
    rationale: str
    evidence: list[EvidenceQuote]


class DimensionScores(BaseModel):
    communication_clarity: DimensionScore
    cv_consistency: DimensionScore
    depth_on_claimed_work: DimensionScore
    role_fit: DimensionScore
    motivation: DimensionScore

    def as_dict(self) -> dict[str, DimensionScore]:
        return {
            "communication_clarity": self.communication_clarity,
            "cv_consistency": self.cv_consistency,
            "depth_on_claimed_work": self.depth_on_claimed_work,
            "role_fit": self.role_fit,
            "motivation": self.motivation,
        }


class EvaluationDraft(BaseModel):
    """What the evaluator LLM returns. The outcome is derived in code."""

    summary: str
    per_question: list[QuestionFeedback]
    dimensions: DimensionScores
    strengths: list[str]
    gaps_vs_role: list[str]
    cv_suggestions: list[str]


class FeedbackReport(BaseModel):
    outcome: Outcome
    summary: str
    per_question: list[QuestionFeedback]
    dimensions: DimensionScores
    strengths: list[str]
    gaps_vs_role: list[str]
    cv_suggestions: list[str]
    prompt_version: str
    model: str
