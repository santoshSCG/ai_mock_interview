"""Interview limits for live (voice) mode, enforced in code (CLAUDE.md, ADR 0002).

The Live model reports each question through the log_question tool; this policy updates the
session counters, keeps stages in order, and tells the model what is left. Pure and sync.
"""

from dataclasses import dataclass
from typing import Any

from app.models.interview import STAGE_ORDER, InterviewSession, Stage, utcnow
from app.services.orchestrator import Limits


@dataclass(frozen=True)
class QuestionDecision:
    result: dict[str, Any]  # returned to the model as the tool result
    topic: str
    is_followup: bool
    last_question: bool  # close after the candidate answers this one


class LivePolicy:
    def __init__(self, limits: Limits) -> None:
        self._limits = limits

    @property
    def limits(self) -> Limits:
        return self._limits

    def on_question(self, session: InterviewSession, args: dict[str, Any]) -> QuestionDecision:
        limits = self._limits
        notes: list[str] = []
        topic = str(args.get("topic") or "unspecified")[:120]
        is_followup = bool(args.get("is_followup")) and bool(session.turns)

        if is_followup and session.current_topic_followups >= limits.max_followups_per_topic:
            is_followup = False
            notes.append("Follow-up limit reached for that topic. Move to a new topic next.")

        requested = _parse_stage(args.get("stage"))
        if requested is not None and requested is not Stage.CLOSE:
            current = STAGE_ORDER.index(session.stage)
            target = STAGE_ORDER.index(requested)
            too_early = (
                requested is Stage.CANDIDATE_QUESTIONS
                and session.main_question_count + 1 < limits.min_main_questions
            )
            if too_early:
                notes.append(
                    f"Too early for candidate questions: ask at least "
                    f"{limits.min_main_questions} main questions first."
                )
            elif target > current:
                session.stage = requested

        if not is_followup and _moved_on_from_brief_answer(session):
            notes.append(
                "The candidate's last answer was brief and had no follow-up. When an answer "
                "is short or vague, drill into it before changing topic: ask what they "
                "personally did, a concrete decision and why, or a number or result."
            )

        if is_followup:
            session.current_topic_followups += 1
        else:
            session.current_topic_followups = 0
            session.main_question_count += 1

        left = limits.max_main_questions - session.main_question_count
        last = left <= 0
        if last:
            notes.append(
                "This is the last question. After the candidate answers, close the interview: "
                "thank them, say written feedback is being prepared, then call end_interview."
            )
        result: dict[str, Any] = {
            "ok": True,
            "stage": session.stage.value,
            "main_questions_asked": session.main_question_count,
            "main_questions_left": max(left, 0),
            "followups_left_on_topic": max(
                limits.max_followups_per_topic - session.current_topic_followups, 0
            ),
            "close_after_answer": last,
        }
        if notes:
            result["note"] = " ".join(notes)
        return QuestionDecision(
            result=result, topic=topic, is_followup=is_followup, last_question=last
        )

    def close_reason(self, session: InterviewSession) -> str | None:
        """Why the interview must close now, or None. Time and turn caps."""
        if session.started_at and utcnow() - session.started_at >= self._limits.time_limit:
            return "time"
        if len(session.turns) >= self._limits.max_total_turns - 1:
            return "turns"
        return None


def _parse_stage(value: object) -> Stage | None:
    try:
        return Stage(str(value))
    except ValueError:
        return None


# Answers shorter than this (in words) count as brief when deciding whether to drill.
BRIEF_ANSWER_WORDS = 45
_DEPTH_STAGES = {Stage.CV_WALKTHROUGH, Stage.PROBE_CLAIMS, Stage.MOTIVATION_FIT}


def _moved_on_from_brief_answer(session: InterviewSession) -> bool:
    """The model is changing topic right after a brief answer on a topic it never probed."""
    if session.current_topic_followups or not session.turns:
        return False
    answer = session.turns[-1]
    return (
        answer.speaker == "candidate"
        and answer.stage in _DEPTH_STAGES
        and len(answer.text.split()) < BRIEF_ANSWER_WORDS
    )
