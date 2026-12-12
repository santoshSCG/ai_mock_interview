"""The director agent's notebook and decisions (ADR 0003)."""

from typing import Literal

from pydantic import BaseModel, Field

AnswerQuality = Literal["specific", "partial", "shallow", "off_question", "no_answer"]
NextMove = Literal["probe_deeper", "clarify", "move_on", "wrap_up"]


class TopicNote(BaseModel):
    """What the interviewer has learned about one topic so far."""

    topic: str = Field(description="Short topic label, matching the plan where possible")
    claimed: list[str] = Field(
        default_factory=list, description="What the CV or the candidate claims on this topic"
    )
    evidenced: list[str] = Field(
        default_factory=list,
        description="Concrete specifics the candidate has given: own actions, how, why, numbers",
    )
    missing: list[str] = Field(
        default_factory=list, description="What is still vague or unanswered on this topic"
    )
    depth: int = Field(ge=1, le=5, description="1 = headline only, 5 = specific and convincing")


class DirectorDecision(BaseModel):
    answer_quality: AnswerQuality = Field(description="Quality of the latest candidate answer")
    candidate_state: Literal["neutral", "comfortable", "nervous", "rambling", "confused"] = Field(
        description="How the candidate seems right now"
    )
    note: TopicNote = Field(description="Updated notebook entry for the topic being discussed")
    next_move: NextMove
    focus: str = Field(
        description="One sentence: the gap to dig into, or the next plan topic and why"
    )
    suggested_question: str = Field(
        description="One natural spoken question the interviewer could ask next"
    )


class Priority(BaseModel):
    topic: str = Field(description="Plan topic label")
    why: str = Field(description="Why this matters for the target role")
    find_out: str = Field(description="What the interviewer must learn to call it evidenced")


class DirectorBrief(BaseModel):
    """The director's opening instructions, prepared with the plan before the call."""

    rapport_hook: str = Field(
        description="A neutral, non-protected CV detail for a sentence of small talk, or empty"
    )
    opening: str = Field(description="How to open: tone and framing, one or two sentences")
    first_question: str = Field(description="The first interview question, as spoken")
    priorities: list[Priority] = Field(
        min_length=1, max_length=6, description="Topics in order of importance for this role"
    )
    watch_for: list[str] = Field(
        default_factory=list,
        max_length=5,
        description="CV claims that need evidence, or possible inconsistencies, to listen for",
    )
