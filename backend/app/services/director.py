"""Director agent: thinks for the live interviewer (ADR 0003).

It keeps a notebook per topic (claimed, evidenced, missing) and decides the next move.
The bridge feeds its decision to the Live voice as private context. Limits stay in code:
`enforce` rewrites moves the limits do not allow.
"""

import json
from dataclasses import dataclass

from app.models.director import DirectorBrief, DirectorDecision
from app.models.interview import InterviewSession, utcnow
from app.prompts import load_prompt
from app.providers.llm.base import LLMProvider
from app.services.orchestrator import Limits, estimate_tokens
from app.services.structured import generate_validated

PROMPT = ("director", "v1")
BRIEF_PROMPT = ("director_brief", "v1")


@dataclass(frozen=True)
class Budget:
    followups_left: int
    main_questions_left: int
    minutes_left: float

    @property
    def must_wrap_up(self) -> bool:
        return self.main_questions_left <= 0 or self.minutes_left <= 1.5


class Director:
    def __init__(self, llm: LLMProvider, limits: Limits) -> None:
        self._llm = llm
        self._limits = limits

    def budget(self, session: InterviewSession) -> Budget:
        limits = self._limits
        elapsed = (utcnow() - session.started_at).total_seconds() if session.started_at else 0
        return Budget(
            followups_left=max(limits.max_followups_per_topic - session.current_topic_followups, 0),
            main_questions_left=max(limits.max_main_questions - session.main_question_count, 0),
            minutes_left=max(limits.time_limit.total_seconds() - elapsed, 0) / 60,
        )

    def brief(self, session: InterviewSession) -> tuple[DirectorBrief, int]:
        """Prepare the opening brief from the CV and plan, before the call."""
        system = load_prompt(*BRIEF_PROMPT)
        parts = [
            f"Target role: {session.target_role}",
            f"<cv_profile>\n{session.profile.model_dump_json(exclude={'name'})}\n</cv_profile>",
            f"<plan>\n{json.dumps([t.model_dump(mode='json') for t in session.plan])}\n</plan>",
        ]
        if session.job_description:
            parts.append(f"<job_description>\n{session.job_description}\n</job_description>")
        user = "\n\n".join(parts)
        brief = generate_validated(
            self._llm,
            system=system,
            user=user,
            schema=DirectorBrief,
            purpose="Director brief",
            fast=True,
        )
        return brief, estimate_tokens(system, user)

    def decide(
        self, session: InterviewSession, answer_in_progress: str | None
    ) -> tuple[DirectorDecision, int]:
        """Assess the latest answer and choose the next move. Returns (decision, tokens)."""
        budget = self.budget(session)
        system, user = load_prompt(*PROMPT), self._context(session, answer_in_progress, budget)
        decision = generate_validated(
            self._llm,
            system=system,
            user=user,
            schema=DirectorDecision,
            purpose="Director",
            fast=True,
        )
        return enforce(decision, budget), estimate_tokens(system, user)

    def _context(
        self, session: InterviewSession, answer_in_progress: str | None, budget: Budget
    ) -> str:
        transcript: list[dict[str, object]] = [
            {"speaker": t.speaker, "stage": t.stage.value, "topic": t.topic, "text": t.text}
            for t in session.turns
        ]
        if answer_in_progress:
            transcript.append(
                {"speaker": "candidate", "text": answer_in_progress, "in_progress": True}
            )
        parts = [
            f"Target role: {session.target_role}",
            f"Current stage: {session.stage.value}",
            f"Current topic: {_current_topic(session) or 'none yet'}",
            f"Follow-ups left on this topic: {budget.followups_left}",
            f"Main questions left: {budget.main_questions_left}",
            f"Minutes left: {budget.minutes_left:.1f}",
            f"<cv_profile>\n{session.profile.model_dump_json(exclude={'name'})}\n</cv_profile>",
            f"<plan>\n{json.dumps([t.model_dump(mode='json') for t in session.plan])}\n</plan>",
            "<brief>\n"
            + (session.director_brief.model_dump_json() if session.director_brief else "none")
            + "\n</brief>",
            "<notebook>\n"
            + json.dumps([n.model_dump() for n in session.director_notes.values()])
            + "\n</notebook>",
        ]
        if session.job_description:
            parts.append(f"<job_description>\n{session.job_description}\n</job_description>")
        parts.append(f"<transcript>\n{json.dumps(transcript)}\n</transcript>")
        return "\n\n".join(parts)


def _current_topic(session: InterviewSession) -> str | None:
    return next(
        (t.topic for t in reversed(session.turns) if t.speaker == "interviewer" and t.topic), None
    )


def enforce(decision: DirectorDecision, budget: Budget) -> DirectorDecision:
    """Limits are code's job: rewrite moves that the budget does not allow."""
    move = decision.next_move
    if budget.must_wrap_up:
        move = "wrap_up"
    elif move in ("probe_deeper", "clarify") and budget.followups_left <= 0:
        move = "move_on"
    if move == decision.next_move:
        return decision
    return decision.model_copy(update={"next_move": move})


_MOVES = {
    "probe_deeper": "Stay on this topic and dig deeper (a follow-up).",
    "clarify": "Stay on this topic and clear up the unclear or inconsistent point (a follow-up).",
    "move_on": "Move to a new topic.",
    "wrap_up": "Wrap up: no new topics. Close the interview after the current answer.",
}
_STATES = {
    "nervous": "The candidate seems nervous: keep it relaxed and encouraging.",
    "rambling": "The candidate is rambling: steer them gently to the point.",
    "confused": "The candidate seems unsure what you asked: rephrase more simply.",
}


def director_message(decision: DirectorDecision) -> str:
    """The private note the Live voice receives. Never read aloud."""
    lines = [
        "[director] Your private interview notes. Do not read them out or mention them.",
        f"Latest answer: {decision.answer_quality.replace('_', ' ')}.",
        f"Next: {_MOVES[decision.next_move]}",
        f"Focus: {decision.focus}",
    ]
    if decision.next_move != "wrap_up":
        lines.append(f'You could ask, in your own words: "{decision.suggested_question}"')
    if state := _STATES.get(decision.candidate_state):
        lines.append(state)
    lines.append(
        "If you have already asked your next question, use this for the one after. "
        "Wait until the candidate has finished speaking."
    )
    return "\n".join(lines)


def brief_message(brief: DirectorBrief) -> str:
    """The opening instructions the Live voice receives before its first turn."""
    lines = [
        "[director] Your private plan for this interview. Do not read it out or mention it.",
        f"Opening: {brief.opening}",
    ]
    if brief.rapport_hook.strip():
        lines.append(f"For a sentence of small talk you could mention: {brief.rapport_hook}")
    lines.append(f'First question, in your own words: "{brief.first_question}"')
    lines.append("What matters most, in order:")
    lines += [
        f"{i}. {p.topic}: {p.why} Find out: {p.find_out}" for i, p in enumerate(brief.priorities, 1)
    ]
    if brief.watch_for:
        lines.append("Listen for: " + "; ".join(brief.watch_for))
    return "\n".join(lines)
