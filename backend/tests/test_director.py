import json
import time
from datetime import timedelta

from fastapi.testclient import TestClient

from app.models.director import DirectorDecision, TopicNote
from app.models.interview import InterviewSession, InterviewType, Stage, Turn, utcnow
from app.models.profile import CandidateProfile
from app.providers.live.fake import FakeLive
from app.providers.llm.fake import FakeLLM
from app.services.director import Budget, Director, director_message, enforce
from app.services.interviews import InterviewService
from app.services.orchestrator import Limits
from tests.conftest import create_configured
from tests.test_live_ws import spoken_turn

LIMITS = Limits(
    max_main_questions=8,
    min_main_questions=6,
    max_followups_per_topic=2,
    time_limit=timedelta(minutes=15),
    max_total_turns=40,
)
ORIGIN = {"origin": "http://localhost:3000"}


def decision(move: str = "probe_deeper") -> DirectorDecision:
    return DirectorDecision(
        answer_quality="shallow",
        candidate_state="nervous",
        note=TopicNote(topic="serving", claimed=["40% latency cut"], depth=2),
        next_move=move,  # type: ignore[arg-type]
        focus="How they measured the latency cut",
        suggested_question="How did you measure that 40 percent?",
    )


def session() -> InterviewSession:
    s = InterviewSession(
        id="s",
        profile=CandidateProfile(),
        target_role="ML Engineer",
        interview_type=InterviewType.CV_SCREENING,
        state="in_progress",
        mode="live",
        started_at=utcnow(),
        stage=Stage.PROBE_CLAIMS,
    )
    s.turns = [
        Turn(
            speaker="interviewer",
            text="Tell me about the serving work.",
            stage=Stage.PROBE_CLAIMS,
            topic="serving",
        ),
    ]
    return s


def test_enforce_keeps_limits_in_code() -> None:
    plenty = Budget(followups_left=2, main_questions_left=4, minutes_left=8)
    assert enforce(decision(), plenty).next_move == "probe_deeper"
    no_followups = Budget(followups_left=0, main_questions_left=4, minutes_left=8)
    assert enforce(decision("clarify"), no_followups).next_move == "move_on"
    out_of_time = Budget(followups_left=2, main_questions_left=4, minutes_left=1)
    assert enforce(decision(), out_of_time).next_move == "wrap_up"
    out_of_questions = Budget(followups_left=2, main_questions_left=0, minutes_left=8)
    assert enforce(decision("move_on"), out_of_questions).next_move == "wrap_up"


def test_director_message_is_private_and_directive() -> None:
    text = director_message(decision())
    assert text.startswith("[director]")
    assert "Do not read them out" in text
    assert "dig deeper" in text and "How did you measure that 40 percent?" in text
    assert "nervous" in text
    assert "You could ask" not in director_message(decision("wrap_up"))


def test_decide_sees_the_answer_in_progress_and_the_budget() -> None:
    llm = FakeLLM()
    result, tokens = Director(llm, LIMITS).decide(session(), "We used the native monitoring")
    assert result.next_move == "probe_deeper" and tokens > 0
    _, _, user = llm.calls[-1]
    transcript = json.loads(user.split("<transcript>")[1].split("</transcript>")[0])
    assert transcript[-1] == {
        "speaker": "candidate",
        "text": "We used the native monitoring",
        "in_progress": True,
    }
    assert "Follow-ups left on this topic: 2" in user
    assert "Current topic: serving" in user


def test_voice_interview_feeds_director_notes_to_the_voice(
    client: TestClient, service: InterviewService, fake_live: FakeLive, cv_pdf: bytes
) -> None:
    interview_id = create_configured(client, cv_pdf)
    with client.websocket_connect(f"/api/interviews/{interview_id}/live", headers=ORIGIN) as ws:
        spoken_turn(ws)
        ws.send_text(json.dumps({"type": "text", "text": "Yes."}))
        deadline = time.monotonic() + 3

        def notes() -> list[str]:
            return [c for c in fake_live.sessions[0].context if "Latest answer" in c]

        while not notes() and time.monotonic() < deadline:
            time.sleep(0.02)
        ws.send_text(json.dumps({"type": "end"}))
    assert notes() and notes()[0].startswith("[director]")
    assert "dig deeper" in notes()[0]  # "Yes." is a shallow answer
    stored = service.get(interview_id)
    assert stored.director_notes["current topic"].depth == 2
    assert stored.prompt_versions["director"] == "v1"


def test_director_prepares_a_brief_with_the_plan_and_opens_with_it(
    client: TestClient, service: InterviewService, fake_live: FakeLive, cv_pdf: bytes
) -> None:
    interview_id = create_configured(client, cv_pdf)
    with client.websocket_connect(f"/api/interviews/{interview_id}/live", headers=ORIGIN) as ws:
        spoken_turn(ws)
        ws.send_text(json.dumps({"type": "end"}))
    live = fake_live.sessions[0]
    assert live.context[0].startswith("[director] Your private plan")
    assert "Serving latency" in live.context[0] and "walk me through" in live.context[0]
    assert live.received_text[0].startswith("[control] Start the interview")
    stored = service.get(interview_id)
    assert stored.director_brief is not None
    assert stored.prompt_versions["director_brief"] == "v1"


def test_new_setup_drops_the_old_brief(
    client: TestClient, service: InterviewService, cv_pdf: bytes
) -> None:
    interview_id = create_configured(client, cv_pdf)
    service._wait("plan", interview_id)
    assert service.get(interview_id).director_brief is not None
    service.configure(
        interview_id,
        target_role="ML Engineer",
        interview_type=InterviewType.CV_SCREENING,
        job_description="A different job",
    )
    service._wait("plan", interview_id)
    stored = service.get(interview_id)
    assert stored.director_brief is not None and stored.job_description == "A different job"
