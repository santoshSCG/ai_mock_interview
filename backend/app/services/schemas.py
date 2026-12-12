"""Structured outputs the orchestrator asks the LLM for."""

from pydantic import BaseModel, Field


class InterviewerTurn(BaseModel):
    next_utterance: str = Field(description="Exactly what the interviewer says next")
    topic: str = Field(description="Short label for the topic of this question")
    is_followup: bool = Field(description="True if this probes the previous answer further")
    advance_state: bool = Field(
        description="True if the current stage is covered and the interview should move on"
    )
