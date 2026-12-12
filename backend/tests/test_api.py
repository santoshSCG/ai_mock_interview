from datetime import timedelta

from fastapi.testclient import TestClient

from app.models.interview import InterviewPlan, utcnow
from app.providers.llm.fake import FakeLLM
from app.providers.stt.fake import FakeSTT
from app.services.interviews import InterviewService
from tests.conftest import CVS, create_configured


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_meta_only_screening_enabled(client: TestClient) -> None:
    meta = client.get("/api/meta").json()
    assert [r["id"] for r in meta["roles"]] == ["ml_engineer"]
    enabled = [t["id"] for t in meta["interview_types"] if t["enabled"]]
    assert enabled == ["cv_screening"]


def test_upload_returns_summary(client: TestClient, cv_pdf: bytes) -> None:
    r = client.post("/api/interviews", files={"cv": ("cv.pdf", cv_pdf, "application/pdf")})
    assert r.status_code == 201
    body = r.json()
    assert body["profile_summary"]["headline"] == "Machine Learning Engineer"
    view = client.get(f"/api/interviews/{body['id']}").json()
    assert view["state"] == "created"
    assert "name" not in body["profile_summary"]


def test_upload_rejects_image_pdf(client: TestClient) -> None:
    data = (CVS / "image_only.pdf").read_bytes()
    r = client.post("/api/interviews", files={"cv": ("cv.pdf", data, "application/pdf")})
    assert r.status_code == 400
    assert "text-based" in r.json()["detail"]


def test_configure_rejects_other_roles(client: TestClient, cv_pdf: bytes) -> None:
    r = client.post("/api/interviews", files={"cv": ("cv.pdf", cv_pdf, "application/pdf")})
    interview_id = r.json()["id"]
    r = client.patch(
        f"/api/interviews/{interview_id}",
        json={"target_role": "Astronaut", "interview_type": "cv_screening"},
    )
    assert r.status_code == 400
    r = client.patch(
        f"/api/interviews/{interview_id}",
        json={"target_role": "ml_engineer", "interview_type": "ml_technical"},
    )
    assert r.status_code == 422


def test_full_flow_typed_and_voice(client: TestClient, cv_pdf: bytes, fake_stt: FakeSTT) -> None:
    interview_id = create_configured(client, cv_pdf)
    r = client.post(f"/api/interviews/{interview_id}/start")
    assert r.status_code == 200
    assert r.json()["is_final"] is False

    r = client.post(
        f"/api/interviews/{interview_id}/transcriptions",
        files={"audio": ("a.webm", b"\x1aE\xdf\xa3fake", "audio/webm;codecs=opus")},
    )
    assert r.status_code == 200
    transcript = r.json()["text"]
    assert fake_stt.calls == 1

    msg = client.post(
        f"/api/interviews/{interview_id}/turns", json={"text": transcript, "source": "voice"}
    ).json()
    for _ in range(20):
        if msg["is_final"]:
            break
        msg = client.post(
            f"/api/interviews/{interview_id}/turns", json={"text": "A typed answer about MLflow."}
        ).json()
    assert msg["is_final"] is True

    view = client.get(f"/api/interviews/{interview_id}").json()
    assert view["state"] == "completed"
    assert {t["source"] for t in view["turns"] if t["speaker"] == "candidate"} == {
        "voice",
        "typed",
    }

    report = client.get(f"/api/interviews/{interview_id}/report").json()
    assert report["outcome"] in {"proceed", "borderline", "not_yet"}
    assert all(item["evidence"] for item in report["per_question"])
    assert client.get(f"/api/interviews/{interview_id}").json()["has_report"] is True

    assert client.delete(f"/api/interviews/{interview_id}").status_code == 204
    assert client.get(f"/api/interviews/{interview_id}").status_code == 404
    assert client.get(f"/api/interviews/{interview_id}/report").status_code == 404


def test_report_before_end_conflicts(client: TestClient, cv_pdf: bytes) -> None:
    interview_id = create_configured(client, cv_pdf)
    client.post(f"/api/interviews/{interview_id}/start")
    assert client.get(f"/api/interviews/{interview_id}/report").status_code == 409


def test_end_early_then_report(client: TestClient, cv_pdf: bytes) -> None:
    interview_id = create_configured(client, cv_pdf)
    client.post(f"/api/interviews/{interview_id}/start")
    client.post(f"/api/interviews/{interview_id}/turns", json={"text": "My only answer."})
    assert client.post(f"/api/interviews/{interview_id}/end").status_code == 204
    report = client.get(f"/api/interviews/{interview_id}/report")
    assert report.status_code == 200


def test_transcription_rejects_bad_type(client: TestClient, cv_pdf: bytes) -> None:
    interview_id = create_configured(client, cv_pdf)
    client.post(f"/api/interviews/{interview_id}/start")
    r = client.post(
        f"/api/interviews/{interview_id}/transcriptions",
        files={"audio": ("a.exe", b"MZ", "application/octet-stream")},
    )
    assert r.status_code == 400


def test_unknown_id_404(client: TestClient) -> None:
    assert client.post("/api/interviews/nope/start").status_code == 404
    assert client.delete("/api/interviews/nope").status_code == 404


def test_retention_purge(service: InterviewService, cv_pdf: bytes) -> None:
    session = service.create_from_cv("cv.pdf", cv_pdf)
    assert service.purge_older_than(utcnow() - timedelta(days=30)) == 0
    assert service.purge_older_than(utcnow() + timedelta(seconds=1)) == 1
    assert service.purge_older_than(utcnow()) == 0
    del session


def test_session_records_cv_prompt_version(service: InterviewService, cv_pdf: bytes) -> None:
    session = service.create_from_cv("cv.pdf", cv_pdf)
    assert session.prompt_versions == {"cv_parser": "v1"}
    assert session.model == "fake-llm"


def test_plan_is_prepared_during_setup(
    client: TestClient, service: InterviewService, fake_llm: FakeLLM, cv_pdf: bytes
) -> None:
    interview_id = create_configured(client, cv_pdf)
    service._wait("plan", interview_id)
    assert service.get(interview_id).plan
    client.post(f"/api/interviews/{interview_id}/start")
    plan_calls = [c for c in fake_llm.calls if c[0] is InterviewPlan]
    assert len(plan_calls) == 1


def test_changing_setup_discards_prepared_plan(
    client: TestClient, service: InterviewService, fake_llm: FakeLLM, cv_pdf: bytes
) -> None:
    interview_id = create_configured(client, cv_pdf)
    service._wait("plan", interview_id)
    client.patch(
        f"/api/interviews/{interview_id}",
        json={
            "target_role": "ml_engineer",
            "interview_type": "cv_screening",
            "job_description": "Serving LLMs at scale",
        },
    )
    client.post(f"/api/interviews/{interview_id}/start")
    plan_calls = [c for c in fake_llm.calls if c[0] is InterviewPlan]
    assert len(plan_calls) == 2
    assert "Serving LLMs at scale" in plan_calls[-1][2]


def test_report_is_prepared_when_interview_completes(
    client: TestClient, service: InterviewService, cv_pdf: bytes
) -> None:
    interview_id = create_configured(client, cv_pdf)
    client.post(f"/api/interviews/{interview_id}/start")
    client.post(f"/api/interviews/{interview_id}/turns", json={"text": "My only answer."})
    client.post(f"/api/interviews/{interview_id}/end")
    service._wait("report", interview_id)
    assert service.get(interview_id).report is not None
    assert client.get(f"/api/interviews/{interview_id}").json()["has_report"] is True
