from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.deps import build_live_runner, build_service
from app.main import create_app
from app.providers.live.fake import FakeLive
from app.providers.llm.fake import FakeLLM
from app.providers.stt.fake import FakeSTT
from app.services.interviews import InterviewService

CVS = Path(__file__).parent / "fixtures" / "cvs"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        llm_provider="fake",
        stt_provider="fake",
        live_provider="fake",
        time_limit_minutes=15,
        data_dir=tmp_path,
        gemini_api_key=None,
        _env_file=None,  # type: ignore[call-arg]
    )


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def fake_stt() -> FakeSTT:
    return FakeSTT()


@pytest.fixture
def service(settings: Settings, fake_llm: FakeLLM, fake_stt: FakeSTT) -> InterviewService:
    return build_service(settings, llm=fake_llm, stt=fake_stt)


@pytest.fixture
def fake_live() -> FakeLive:
    return FakeLive(audio_seconds_per_answer=0.5, speech_seconds=0.05)


@pytest.fixture
def client(
    settings: Settings, service: InterviewService, fake_live: FakeLive
) -> Iterator[TestClient]:
    runner = build_live_runner(settings, service, fake_live)
    with TestClient(create_app(settings, service, runner)) as c:
        yield c


@pytest.fixture
def cv_pdf() -> bytes:
    return (CVS / "alex_example_ml_engineer.pdf").read_bytes()


def create_configured(client: TestClient, cv: bytes) -> str:
    r = client.post("/api/interviews", files={"cv": ("cv.pdf", cv, "application/pdf")})
    assert r.status_code == 201, r.text
    interview_id: str = r.json()["id"]
    r = client.patch(
        f"/api/interviews/{interview_id}",
        json={"target_role": "ml_engineer", "interview_type": "cv_screening"},
    )
    assert r.status_code == 204, r.text
    return interview_id
