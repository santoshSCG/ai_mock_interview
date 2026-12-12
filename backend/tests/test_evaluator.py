import pytest

from app.models.interview import InterviewSession, InterviewType, Stage, Turn
from app.models.profile import CandidateProfile
from app.models.report import EvaluationDraft
from app.providers.llm.fake import FakeLLM, _fake_evaluation
from app.services.errors import ConflictError, UpstreamError
from app.services.evaluator import Evaluator, derive_outcome


def completed_session() -> InterviewSession:
    s = InterviewSession(
        id="s1",
        profile=CandidateProfile(),
        target_role="ML Engineer",
        interview_type=InterviewType.CV_SCREENING,
        state="completed",
    )
    s.turns = [
        Turn(speaker="interviewer", text="Walk me through your CV.", stage=Stage.INTRO),
        Turn(
            speaker="candidate", text="I build recommendation systems at scale.", stage=Stage.INTRO
        ),
        Turn(speaker="interviewer", text="Thanks, goodbye.", stage=Stage.CLOSE),
    ]
    return s


@pytest.mark.parametrize(
    ("scores", "answered", "expected"),
    [
        ([4, 4, 4, 3, 4], 6, "proceed"),
        ([4, 4, 4, 3, 4], 2, "borderline"),
        ([5, 5, 5, 5, 2], 6, "borderline"),
        ([3, 3, 2, 3, 2], 6, "borderline"),
        ([2, 2, 2, 2, 3], 6, "not_yet"),
        ([], 0, "not_yet"),
    ],
)
def test_outcome_rule(scores: list[int], answered: int, expected: str) -> None:
    assert derive_outcome(scores, answered) == expected


def test_report_with_valid_evidence() -> None:
    report = Evaluator(FakeLLM()).evaluate(completed_session())
    assert report.outcome == "borderline"
    assert report.per_question[0].evidence[0].turn_index == 1
    assert report.prompt_version == "evaluator_v1"


def test_rejects_invented_quotes_after_retry() -> None:
    calls: list[int] = []

    def bad(system: str, user: str) -> EvaluationDraft:
        calls.append(1)
        draft = _fake_evaluation(system, user)
        draft.per_question[0].evidence[0].quote = "I invented this quote"
        return draft

    with pytest.raises(UpstreamError):
        Evaluator(FakeLLM({EvaluationDraft: bad})).evaluate(completed_session())
    assert len(calls) == 2


def test_rejects_interviewer_turn_as_evidence() -> None:
    def bad(system: str, user: str) -> EvaluationDraft:
        draft = _fake_evaluation(system, user)
        draft.per_question[0].evidence[0].turn_index = 0
        draft.per_question[0].evidence[0].quote = "Walk me through your CV."
        return draft

    with pytest.raises(UpstreamError):
        Evaluator(FakeLLM({EvaluationDraft: bad})).evaluate(completed_session())


def test_requires_completed() -> None:
    s = completed_session()
    s.state = "in_progress"
    with pytest.raises(ConflictError):
        Evaluator(FakeLLM()).evaluate(s)
