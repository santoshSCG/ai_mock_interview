from typing import Annotated

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile, status
from starlette.concurrency import run_in_threadpool

from app.models.api import (
    CandidateAnswer,
    InterviewCreated,
    InterviewerMessage,
    InterviewSetup,
    InterviewView,
    Meta,
    Option,
    Transcription,
)
from app.models.interview import InterviewSession, InterviewType, Turn
from app.models.profile import ProfileSummary
from app.models.report import FeedbackReport
from app.services.errors import InvalidInputError
from app.services.interviews import InterviewService

router = APIRouter(prefix="/api")

ROLES = [Option(id="ml_engineer", label="ML Engineer", enabled=True)]
INTERVIEW_TYPES = [
    Option(id=InterviewType.CV_SCREENING.value, label="CV screening first round", enabled=True),
    Option(id="ml_technical", label="ML technical screen (coming soon)", enabled=False),
    Option(id="ml_system_design", label="ML system design (coming soon)", enabled=False),
]
ROLE_LABELS = {r.id: r.label for r in ROLES if r.enabled}


def get_service(request: Request) -> InterviewService:
    service: InterviewService = request.app.state.service
    return service


Service = Annotated[InterviewService, Depends(get_service)]


async def _read_limited(upload: UploadFile, limit: int) -> bytes:
    data = await upload.read(limit + 1)
    if len(data) > limit:
        raise InvalidInputError(f"The file is larger than {limit // (1024 * 1024)} MB.")
    return data


def _message(
    service: InterviewService, session: InterviewSession, turn: Turn
) -> InterviewerMessage:
    return InterviewerMessage(
        text=turn.text,
        stage=turn.stage,
        is_final=session.state == "completed",
        main_question_count=session.main_question_count,
        max_main_questions=service.orchestrator.limits.max_main_questions,
    )


@router.get("/meta")
def meta(request: Request) -> Meta:
    return Meta(
        roles=ROLES,
        interview_types=INTERVIEW_TYPES,
        voice_mode_enabled=request.app.state.live_runner is not None,
    )


@router.post("/interviews", status_code=status.HTTP_201_CREATED)
async def create_interview(
    service: Service, request: Request, cv: Annotated[UploadFile, File()]
) -> InterviewCreated:
    data = await _read_limited(cv, request.app.state.settings.max_cv_bytes)
    # The parser makes a blocking LLM call; keep it off the event loop.
    session = await run_in_threadpool(service.create_from_cv, cv.filename or "", data)
    return InterviewCreated(
        id=session.id, profile_summary=ProfileSummary.from_profile(session.profile)
    )


@router.get("/interviews/{interview_id}")
def get_interview(interview_id: str, service: Service) -> InterviewView:
    session = service.get(interview_id)
    return InterviewView(
        id=session.id,
        state=session.state,
        stage=session.stage,
        target_role=session.target_role,
        interview_type=session.interview_type,
        profile_summary=ProfileSummary.from_profile(session.profile),
        turns=session.turns,
        main_question_count=session.main_question_count,
        max_main_questions=service.orchestrator.limits.max_main_questions,
        started_at=session.started_at,
        has_report=session.report is not None,
        mode=session.mode,
    )


@router.patch("/interviews/{interview_id}", status_code=status.HTTP_204_NO_CONTENT)
def configure_interview(interview_id: str, body: InterviewSetup, service: Service) -> Response:
    role = ROLE_LABELS.get(body.target_role, body.target_role)
    if role not in ROLE_LABELS.values():
        raise InvalidInputError("Only ML Engineer is available right now.")
    service.configure(
        interview_id,
        target_role=role,
        interview_type=body.interview_type,
        job_description=body.job_description,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/interviews/{interview_id}/start")
def start_interview(interview_id: str, service: Service) -> InterviewerMessage:
    session, turn = service.start(interview_id)
    return _message(service, session, turn)


@router.post("/interviews/{interview_id}/turns")
def answer(interview_id: str, body: CandidateAnswer, service: Service) -> InterviewerMessage:
    session, turn = service.answer(interview_id, body.text, body.source)
    return _message(service, session, turn)


@router.post("/interviews/{interview_id}/transcriptions")
async def transcribe(
    interview_id: str,
    service: Service,
    request: Request,
    audio: Annotated[UploadFile, File()],
) -> Transcription:
    data = await _read_limited(audio, request.app.state.settings.max_audio_bytes)
    text = await run_in_threadpool(service.transcribe, interview_id, data, audio.content_type or "")
    return Transcription(text=text)


@router.post("/interviews/{interview_id}/end", status_code=status.HTTP_204_NO_CONTENT)
def end_interview(interview_id: str, service: Service) -> Response:
    service.end(interview_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/interviews/{interview_id}/report")
def get_report(interview_id: str, service: Service) -> FeedbackReport:
    return service.report(interview_id)


@router.delete("/interviews/{interview_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_interview(interview_id: str, service: Service) -> Response:
    service.delete(interview_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
