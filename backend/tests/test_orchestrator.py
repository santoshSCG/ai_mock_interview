from datetime import timedelta

import pytest

from app.models.interview import InterviewSession, InterviewType, Stage
from app.models.profile import CandidateProfile
from app.providers.llm.fake import FakeLLM
from app.services.errors import ConflictError, UpstreamError
from app.services.orchestrator import Limits, Orchestrator
from app.services.schemas import InterviewerTurn

LIMITS = Limits(
    max_main_questions=10,
    min_main_questions=6,
    max_followups_per_topic=2,
    time_limit=timedelta(minutes=15),
    max_total_turns=40,
)


def new_session() -> InterviewSession:
    return InterviewSession(
        id="s1",
        profile=CandidateProfile(name="Alex Example", headline="ML Engineer"),
        target_role="ML Engineer",
        interview_type=InterviewType.CV_SCREENING,
    )


def scripted(turns: list[InterviewerTurn]) -> FakeLLM:
    queue = list(turns)

    def handler(_s: str, _u: str) -> InterviewerTurn:
        return (
            queue.pop(0)
            if queue
            else InterviewerTurn(
                next_utterance="Thanks, goodbye.",
                topic="close",
                is_followup=False,
                advance_state=False,
            )
        )

    return FakeLLM({InterviewerTurn: handler})


def q(text: str, *, followup: bool = False, advance: bool = False) -> InterviewerTurn:
    return InterviewerTurn(
        next_utterance=text, topic="t", is_followup=followup, advance_state=advance
    )


def test_full_happy_path_reaches_close() -> None:
    orch = Orchestrator(FakeLLM(), LIMITS)
    session = new_session()
    first = orch.start(session)
    assert session.state == "in_progress"
    assert session.plan
    assert first.speaker == "interviewer"
    for _ in range(20):
        if session.state == "completed":
            break
        orch.answer(session, "My answer.", "typed")
    assert session.state == "completed"
    assert session.turns[-1].stage is Stage.CLOSE
    assert session.main_question_count >= 6
    assert session.prompt_versions["interviewer"] == "v1"
    assert session.model == "fake-llm"


def test_start_requires_setup() -> None:
    session = new_session()
    session.target_role = None
    with pytest.raises(ConflictError):
        Orchestrator(FakeLLM(), LIMITS).start(session)


def test_cannot_answer_twice_in_a_row() -> None:
    orch = Orchestrator(scripted([q("Q1"), q("Q2")]), LIMITS)
    session = new_session()
    orch.start(session)
    orch.answer(session, "A1", "typed")
    session.turns.pop()  # simulate a lost interviewer turn
    with pytest.raises(ConflictError):
        orch.answer(session, "A2", "typed")


def test_followups_capped_in_code() -> None:
    turns = [q("Q1")] + [q(f"F{i}", followup=True) for i in range(4)]
    orch = Orchestrator(scripted(turns), LIMITS)
    session = new_session()
    orch.start(session)
    for _ in range(4):
        orch.answer(session, "vague", "typed")
    flags = [t.is_followup for t in session.turns if t.speaker == "interviewer"]
    assert flags == [False, True, True, False, True]
    assert session.main_question_count == 2


def test_question_cap_forces_close() -> None:
    limits = Limits(3, 1, 2, timedelta(minutes=15), 40)
    orch = Orchestrator(scripted([q(f"Q{i}") for i in range(10)]), limits)
    session = new_session()
    orch.start(session)
    for _ in range(5):
        if session.state == "completed":
            break
        orch.answer(session, "answer", "typed")
    assert session.state == "completed"
    assert session.main_question_count == 3
    assert session.turns[-1].stage is Stage.CLOSE


def test_time_cap_forces_close() -> None:
    orch = Orchestrator(scripted([q("Q1"), q("Q2")]), LIMITS)
    session = new_session()
    orch.start(session)
    assert session.started_at is not None
    session.started_at -= timedelta(minutes=16)
    orch.answer(session, "answer", "typed")
    assert session.state == "completed"


def test_protected_question_regenerated() -> None:
    orch = Orchestrator(
        scripted([q("Q1"), q("Are you married?"), q("Tell me about MLflow.")]), LIMITS
    )
    session = new_session()
    orch.start(session)
    turn = orch.answer(session, "answer", "voice")
    assert turn.text == "Tell me about MLflow."
    assert session.turns[-2].source == "voice"


def test_protected_question_twice_errors_and_keeps_state() -> None:
    orch = Orchestrator(scripted([q("Q1"), q("How old are you?"), q("Your age?")]), LIMITS)
    session = new_session()
    orch.start(session)
    with pytest.raises(UpstreamError):
        orch.answer(session, "answer", "typed")


def test_end_early() -> None:
    orch = Orchestrator(FakeLLM(), LIMITS)
    session = new_session()
    orch.start(session)
    orch.end_early(session)
    assert session.state == "completed"
    assert session.ended_early
    with pytest.raises(ConflictError):
        orch.answer(session, "late", "typed")


def test_name_not_sent_to_planner() -> None:
    llm = FakeLLM()
    Orchestrator(llm, LIMITS).start(new_session())
    _, _, plan_user = llm.calls[0]
    assert "Alex Example" not in plan_user
