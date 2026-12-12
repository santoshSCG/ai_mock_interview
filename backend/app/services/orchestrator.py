"""Screening interview orchestrator: plan, state machine, interviewer turns.

Limits (follow-ups, question cap, time cap, turn cap) are enforced here in code.
The LLM's advance_state is a suggestion.
"""

import json
import logging
from dataclasses import dataclass
from datetime import timedelta

from app.models.interview import (
    STAGE_ORDER,
    InterviewPlan,
    InterviewSession,
    PlannedTopic,
    Stage,
    Turn,
    utcnow,
)
from app.prompts import load_prompt
from app.providers.llm.base import LLMProvider
from app.services.errors import ConflictError
from app.services.guard import protected_terms_in
from app.services.schemas import InterviewerTurn
from app.services.structured import generate_validated

PLAN_PROMPT = ("interview_plan", "v1")
INTERVIEWER_PROMPT = ("interviewer", "v2")
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Limits:
    max_main_questions: int
    min_main_questions: int
    max_followups_per_topic: int
    time_limit: timedelta
    max_total_turns: int
    max_llm_tokens: int = 400_000


class Orchestrator:
    def __init__(self, llm: LLMProvider, limits: Limits) -> None:
        self._llm = llm
        self._limits = limits

    @property
    def limits(self) -> Limits:
        return self._limits

    def make_plan(self, session: InterviewSession) -> tuple[list[PlannedTopic], int]:
        """Generate the interview plan without changing the session.

        Returns the topics and the estimated prompt tokens spent. Safe to call in the
        background before the interview starts.
        """
        if not session.target_role or not session.interview_type:
            raise ConflictError("Choose a target role and interview type first.")
        plan_system, plan_user = load_prompt(*PLAN_PROMPT), self._plan_context(session)
        plan = generate_validated(
            self._llm,
            system=plan_system,
            user=plan_user,
            schema=InterviewPlan,
            validate=_validate_plan,
            purpose="Interview planning",
        )
        return plan.topics, _estimate_tokens(plan_system, plan_user)

    def start(self, session: InterviewSession) -> Turn:
        """Begin the interview. Reuses a plan prepared in the background if present."""
        if session.state != "created":
            raise ConflictError("This interview has already started.")
        if not session.target_role or not session.interview_type:
            raise ConflictError("Choose a target role and interview type first.")
        if not session.plan:
            topics, tokens = self.make_plan(session)
            session.plan = topics
            session.llm_tokens_estimate += tokens
        session.state = "in_progress"
        session.started_at = utcnow()
        session.stage = Stage.INTRO
        session.model = self._llm.model_name
        session.prompt_versions.update(
            {PLAN_PROMPT[0]: PLAN_PROMPT[1], INTERVIEWER_PROMPT[0]: INTERVIEWER_PROMPT[1]}
        )
        return self._interviewer_turn(session)

    def answer(self, session: InterviewSession, text: str, source: str) -> Turn:
        if session.state != "in_progress":
            raise ConflictError("This interview is not in progress.")
        if session.turns and session.turns[-1].speaker == "candidate":
            raise ConflictError("Wait for the interviewer's next question.")
        last = session.turns[-1] if session.turns else None
        session.turns.append(
            Turn(
                speaker="candidate",
                text=text.strip(),
                stage=session.stage,
                topic=last.topic if last else None,
                source="voice" if source == "voice" else "typed",
            )
        )
        if self._must_close(session):
            session.stage = Stage.CLOSE
        return self._interviewer_turn(session)

    def end_early(self, session: InterviewSession) -> None:
        if session.state == "completed":
            return
        if session.state != "in_progress":
            raise ConflictError("This interview has not started.")
        session.state = "completed"
        session.ended_early = True
        session.ended_at = utcnow()

    def is_final(self, session: InterviewSession) -> bool:
        return session.state == "completed"

    # internals

    def _must_close(self, session: InterviewSession) -> bool:
        assert session.started_at is not None
        limits = self._limits
        if session.stage is Stage.CLOSE:
            return True
        if session.main_question_count >= limits.max_main_questions:
            return True
        if utcnow() - session.started_at >= limits.time_limit:
            return True
        if session.llm_tokens_estimate >= limits.max_llm_tokens:
            return True
        return len(session.turns) >= limits.max_total_turns - 1

    def _interviewer_turn(self, session: InterviewSession, *, hold_stage: bool = False) -> Turn:
        followups_left = self._limits.max_followups_per_topic - session.current_topic_followups
        system = load_prompt(*INTERVIEWER_PROMPT)
        user = self._turn_context(session, followups_left, hold_stage=hold_stage)
        session.llm_tokens_estimate += _estimate_tokens(system, user)
        result = generate_validated(
            self._llm,
            system=system,
            user=user,
            schema=InterviewerTurn,
            validate=_validate_utterance,
            purpose="Interviewer turn",
            fast=True,
        )
        closing = session.stage is Stage.CLOSE
        is_followup = result.is_followup and not closing and bool(session.turns)
        if is_followup and followups_left <= 0:
            # Over the limit: count it as a new main question instead.
            logger.info("Follow-up limit reached; treating turn as a new topic")
            is_followup = False

        if not closing and result.advance_state and not hold_stage:
            target = _next_stage(session.stage)
            if target is Stage.CLOSE:
                # The utterance was not written as a closing. Regenerate it as one.
                session.stage = Stage.CLOSE
                return self._interviewer_turn(session)
            if (
                target is Stage.CANDIDATE_QUESTIONS
                and session.main_question_count + 1 < self._limits.min_main_questions
            ):
                # Too few questions so far: stay in the current stage and ask another.
                logger.info("Below minimum questions; holding stage %s", session.stage.value)
                return self._interviewer_turn(session, hold_stage=True)
            session.stage = target

        if is_followup:
            session.current_topic_followups += 1
        elif not closing:
            session.current_topic_followups = 0
            session.main_question_count += 1

        turn = Turn(
            speaker="interviewer",
            text=result.next_utterance.strip(),
            stage=session.stage,
            topic=result.topic,
            is_followup=is_followup,
        )
        session.turns.append(turn)
        if closing:
            session.state = "completed"
            session.ended_at = utcnow()
        return turn

    def _plan_context(self, session: InterviewSession) -> str:
        parts = [
            f"Target role: {session.target_role}",
            f"<cv_profile>\n{session.profile.model_dump_json(exclude={'name'})}\n</cv_profile>",
        ]
        if session.job_description:
            parts.append(f"<job_description>\n{session.job_description}\n</job_description>")
        return "\n\n".join(parts)

    def _turn_context(
        self, session: InterviewSession, followups_left: int, *, hold_stage: bool = False
    ) -> str:
        limits = self._limits
        elapsed = (utcnow() - session.started_at) if session.started_at else timedelta(0)
        plan = [t.model_dump(mode="json") for t in session.plan]
        transcript = [
            {"speaker": t.speaker, "stage": t.stage.value, "text": t.text} for t in session.turns
        ]
        if session.stage is Stage.CLOSE:
            stage_note = (
                "The interview must now close. Thank the candidate and end. Ask no question."
            )
        elif hold_stage:
            stage_note = (
                "Stay in the current stage: ask another main question from the plan or CV. "
                "Set advance_state to false."
            )
        else:
            stage_note = f"Stages in order: {', '.join(s.value for s in STAGE_ORDER)}."
        return "\n".join(
            [
                f"Target role: {session.target_role}",
                f"Candidate first name: {_first_name(session.profile.name)}",
                f"Current stage: {session.stage.value}",
                stage_note,
                f"Main questions asked so far: {session.main_question_count}",
                f"Main question budget: {limits.min_main_questions} to {limits.max_main_questions}",
                f"Follow-ups left on the current topic: {max(followups_left, 0)}",
                f"Minutes elapsed: {int(elapsed.total_seconds() // 60)} of "
                f"{int(limits.time_limit.total_seconds() // 60)}",
                f"<plan>\n{json.dumps(plan)}\n</plan>",
                f"<transcript>\n{json.dumps(transcript)}\n</transcript>",
            ]
        )


def _next_stage(stage: Stage) -> Stage:
    index = STAGE_ORDER.index(stage)
    return STAGE_ORDER[min(index + 1, len(STAGE_ORDER) - 1)]


def _estimate_tokens(*texts: str) -> int:
    """Rough token estimate (about 4 characters per token) for the cost guard."""
    return sum(len(t) for t in texts) // 4


def _first_name(name: str | None) -> str:
    return name.split()[0] if name and name.split() else "unknown"


def _validate_plan(plan: InterviewPlan) -> list[str]:
    problems: list[str] = []
    if not plan.topics:
        problems.append("The plan has no topics.")
    if any(t.stage is Stage.CLOSE for t in plan.topics):
        problems.append("Do not plan topics for the close stage.")
    for topic in plan.topics:
        terms = protected_terms_in(f"{topic.topic} {topic.goal}")
        if terms:
            problems.append(f"Topic '{topic.topic}' touches protected characteristics: {terms}")
    return problems


def _validate_utterance(turn: InterviewerTurn) -> list[str]:
    problems: list[str] = []
    if not turn.next_utterance.strip():
        problems.append("next_utterance is empty.")
    terms = protected_terms_in(turn.next_utterance)
    if terms:
        problems.append(
            f"The question mentions protected characteristics ({', '.join(terms)}). "
            "Ask a different, CV-grounded question."
        )
    return problems
