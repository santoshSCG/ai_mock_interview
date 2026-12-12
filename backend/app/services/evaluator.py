"""Completed transcript -> FeedbackReport. The outcome is derived from scores in code."""

import json
import re
from statistics import mean

from app.models.interview import InterviewSession
from app.models.report import (
    EvaluationDraft,
    EvidenceQuote,
    FeedbackReport,
    Outcome,
)
from app.prompts import load_prompt
from app.providers.llm.base import LLMProvider
from app.services.errors import ConflictError
from app.services.structured import generate_validated

PROMPT_NAME, PROMPT_VERSION = "evaluator", "v1"

PROCEED_MEAN = 3.5
BORDERLINE_MEAN = 2.5
PROCEED_MIN_DIMENSION = 3
MIN_ANSWERS_FOR_PROCEED = 4


def derive_outcome(scores: list[int], answered: int) -> Outcome:
    """Rule from CLAUDE.md: the outcome comes from scores, not from the LLM."""
    if not scores:
        return "not_yet"
    avg = mean(scores)
    if avg >= PROCEED_MEAN and min(scores) >= PROCEED_MIN_DIMENSION:
        return "proceed" if answered >= MIN_ANSWERS_FOR_PROCEED else "borderline"
    if avg >= BORDERLINE_MEAN:
        return "borderline"
    return "not_yet"


class Evaluator:
    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    def evaluate(self, session: InterviewSession) -> FeedbackReport:
        if session.state != "completed":
            raise ConflictError("The interview has not finished yet.")
        candidate_turns = {
            i: t.text for i, t in enumerate(session.turns) if t.speaker == "candidate"
        }
        if not candidate_turns:
            raise ConflictError("There are no answers to evaluate.")

        def validate(draft: EvaluationDraft) -> list[str]:
            return _check_evidence(draft, candidate_turns)

        draft = generate_validated(
            self._llm,
            system=load_prompt(PROMPT_NAME, PROMPT_VERSION),
            user=self._context(session),
            schema=EvaluationDraft,
            validate=validate,
            purpose="Evaluation",
        )
        scores = [d.score for d in draft.dimensions.as_dict().values()]
        return FeedbackReport(
            outcome=derive_outcome(scores, answered=len(candidate_turns)),
            summary=draft.summary,
            per_question=draft.per_question,
            dimensions=draft.dimensions,
            strengths=draft.strengths,
            gaps_vs_role=draft.gaps_vs_role,
            cv_suggestions=draft.cv_suggestions,
            prompt_version=f"{PROMPT_NAME}_{PROMPT_VERSION}",
            model=self._llm.model_name,
        )

    def _context(self, session: InterviewSession) -> str:
        transcript = [
            {"index": i, "speaker": t.speaker, "stage": t.stage.value, "text": t.text}
            for i, t in enumerate(session.turns)
        ]
        parts = [
            f"Target role: {session.target_role}",
            f"Ended early by candidate: {session.ended_early}",
            f"<cv_profile>\n{session.profile.model_dump_json(exclude={'name'})}\n</cv_profile>",
        ]
        if session.job_description:
            parts.append(f"<job_description>\n{session.job_description}\n</job_description>")
        parts.append(f"<transcript>\n{json.dumps(transcript)}\n</transcript>")
        return "\n\n".join(parts)


_WS = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _WS.sub(" ", text).strip().lower().strip(" .,!?;:\"'")


def _quote_ok(quote: EvidenceQuote, candidate_turns: dict[int, str]) -> bool:
    source = candidate_turns.get(quote.turn_index)
    return bool(source) and bool(_norm(quote.quote)) and _norm(quote.quote) in _norm(source or "")


def _check_evidence(draft: EvaluationDraft, candidate_turns: dict[int, str]) -> list[str]:
    problems: list[str] = []
    if not draft.per_question:
        problems.append("per_question is empty.")
    for i, item in enumerate(draft.per_question):
        if not item.evidence:
            problems.append(f"per_question[{i}] has no evidence quote.")
        for q in item.evidence:
            if not _quote_ok(q, candidate_turns):
                problems.append(
                    f"per_question[{i}] quote at turn {q.turn_index} is not a verbatim excerpt "
                    "of a candidate turn."
                )
    for name, dim in draft.dimensions.as_dict().items():
        if not dim.evidence:
            problems.append(f"dimension {name} has no evidence quote.")
        for q in dim.evidence:
            if not _quote_ok(q, candidate_turns):
                problems.append(
                    f"dimension {name} quote at turn {q.turn_index} is not a verbatim excerpt "
                    "of a candidate turn."
                )
    return problems
