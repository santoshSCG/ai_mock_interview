"""Deterministic LLM used by tests and by LLM_PROVIDER=fake (local demo, e2e tests).

Handlers are keyed by the requested schema. Tests can override any handler.
"""

import json
import re
from collections.abc import Callable
from typing import Any, TypeVar

from pydantic import BaseModel

from app.models.director import DirectorBrief, DirectorDecision, Priority, TopicNote
from app.models.interview import InterviewPlan, PlannedTopic, Stage
from app.models.profile import CandidateProfile, Project, Role
from app.models.report import EvaluationDraft
from app.services.schemas import InterviewerTurn

T = TypeVar("T", bound=BaseModel)
Handler = Callable[[str, str], BaseModel]


class FakeLLM:
    def __init__(self, handlers: dict[type[BaseModel], Handler] | None = None) -> None:
        self.calls: list[tuple[type[BaseModel], str, str]] = []
        self._handlers: dict[type[BaseModel], Handler] = {
            CandidateProfile: _fake_profile,
            InterviewPlan: _fake_plan,
            InterviewerTurn: _fake_turn,
            EvaluationDraft: _fake_evaluation,
            DirectorDecision: _fake_director,
            DirectorBrief: _fake_brief,
        }
        if handlers:
            self._handlers.update(handlers)

    @property
    def model_name(self) -> str:
        return "fake-llm"

    def generate_structured(
        self, *, system: str, user: str, schema: type[T], fast: bool = False
    ) -> T:
        self.calls.append((schema, system, user))
        handler = self._handlers.get(schema)
        if handler is None:
            raise NotImplementedError(f"FakeLLM has no handler for {schema.__name__}")
        result = handler(system, user)
        return schema.model_validate(result.model_dump())


def _fake_profile(_system: str, _user: str) -> CandidateProfile:
    return CandidateProfile(
        name="Alex Example",
        headline="Machine Learning Engineer",
        total_years_experience=5.0,
        roles=[
            Role(
                title="ML Engineer",
                company="Synthetic Analytics Ltd",
                start="2021-01",
                end="present",
                highlights=["Cut model serving latency by 40%"],
            ),
            Role(title="Data Scientist", company="Example Retail", start="2019-01", end="2020-12"),
        ],
        skills=["Python", "PyTorch", "Kubernetes", "MLflow", "SQL"],
        projects=[Project(name="Churn model", technologies=["XGBoost"])],
        notable_claims=["Cut model serving latency by 40%"],
        gaps_or_flags=[],
    )


def _fake_plan(_system: str, _user: str) -> InterviewPlan:
    return InterviewPlan(
        topics=[
            PlannedTopic(stage=s, topic=f"{s.value} topic", cv_evidence="CV", goal="Learn more")
            for s in Stage
            if s is not Stage.CLOSE
        ]
    )


_STAGE_RE = re.compile(r"Current stage: (\w+)")
_MAIN_RE = re.compile(r"Main questions asked so far: (\d+)")


def _fake_turn(_system: str, user: str) -> InterviewerTurn:
    stage_match = _STAGE_RE.search(user)
    stage = Stage(stage_match.group(1)) if stage_match else Stage.INTRO
    count_match = _MAIN_RE.search(user)
    count = int(count_match.group(1)) if count_match else 0
    if stage is Stage.CLOSE:
        return InterviewerTurn(
            next_utterance="Thank you for your time today. That is the end of the interview.",
            topic="close",
            is_followup=False,
            advance_state=False,
        )
    return InterviewerTurn(
        next_utterance=f"Question {count + 1}: tell me about your {stage.value.replace('_', ' ')}.",
        topic=f"{stage.value} topic",
        is_followup=False,
        advance_state=count % 2 == 1,
    )


_TRANSCRIPT_RE = re.compile(r"<transcript>\s*(.*?)\s*</transcript>", re.DOTALL)


def _fake_evaluation(_system: str, user: str) -> EvaluationDraft:
    match = _TRANSCRIPT_RE.search(user)
    turns: list[dict[str, Any]] = json.loads(match.group(1)) if match else []
    per_question = []
    first_answer: dict[str, Any] | None = None
    for i, turn in enumerate(turns):
        if turn["speaker"] != "candidate":
            continue
        if first_answer is None:
            first_answer = turn
        question = turns[i - 1]["text"] if i > 0 else ""
        per_question.append(
            {
                "question": question,
                "answer_summary": turn["text"][:120],
                "score": 3,
                "notes": "Answer was relevant but could include more specific detail.",
                "evidence": [{"turn_index": turn["index"], "quote": turn["text"][:60]}],
            }
        )
    evidence = (
        [{"turn_index": first_answer["index"], "quote": first_answer["text"][:60]}]
        if first_answer
        else []
    )
    dim = {"score": 3, "rationale": "Adequate.", "evidence": evidence}
    return EvaluationDraft.model_validate(
        {
            "summary": "A reasonable screening with room for more concrete examples.",
            "per_question": per_question,
            "dimensions": {
                "communication_clarity": dim,
                "cv_consistency": dim,
                "depth_on_claimed_work": dim,
                "role_fit": dim,
                "motivation": dim,
            },
            "strengths": ["Answered every question directly."],
            "gaps_vs_role": ["Limited detail on production ML systems."],
            "cv_suggestions": ["Quantify the impact of each project."],
        }
    )


_DIRECTOR_TRANSCRIPT_RE = re.compile(r"<transcript>\s*(.*?)\s*</transcript>", re.DOTALL)


def _fake_director(_system: str, user: str) -> DirectorDecision:
    """Probe a short latest answer, move on from a long one."""
    match = _DIRECTOR_TRANSCRIPT_RE.search(user)
    turns: list[dict[str, Any]] = json.loads(match.group(1)) if match else []
    answers = [t["text"] for t in turns if t["speaker"] == "candidate"]
    shallow = not answers or len(answers[-1].split()) < 12
    return DirectorDecision(
        answer_quality="shallow" if shallow else "specific",
        candidate_state="neutral",
        note=TopicNote(
            topic="current topic",
            claimed=["Cut model serving latency by 40%"],
            evidenced=[] if shallow else ["Explained the approach"],
            missing=["Their own part"] if shallow else [],
            depth=2 if shallow else 4,
        ),
        next_move="probe_deeper" if shallow else "move_on",
        focus="What they personally did" if shallow else "Next plan topic",
        suggested_question="What was your part in that, specifically?",
    )


def _fake_brief(_system: str, _user: str) -> DirectorBrief:
    return DirectorBrief(
        rapport_hook="The churn model project",
        opening="Relaxed and businesslike; keep the intro short.",
        first_question="Can you walk me through how you got into ML engineering?",
        priorities=[
            Priority(
                topic="Serving latency",
                why="Core to the role",
                find_out="How they cut latency by 40% and their own part",
            )
        ],
        watch_for=["The 40% latency claim"],
    )
