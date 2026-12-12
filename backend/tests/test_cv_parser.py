import pytest

from app.models.profile import CandidateProfile
from app.providers.llm.fake import FakeLLM
from app.services.cv_parser import CvParser
from app.services.errors import InvalidInputError, UpstreamError
from tests.conftest import CVS


def make_parser(llm: FakeLLM) -> CvParser:
    return CvParser(llm, max_bytes=5 * 1024 * 1024, min_text_chars=200)


@pytest.mark.parametrize("name", ["alex_example_ml_engineer.pdf", "alex_example_ml_engineer.docx"])
def test_parses_pdf_and_docx(name: str) -> None:
    llm = FakeLLM()
    profile = make_parser(llm).parse(name, (CVS / name).read_bytes())
    assert profile.headline == "Machine Learning Engineer"
    _, _, user = llm.calls[0]
    assert "Cut model serving latency by 40%" in user
    assert user.startswith("<cv>")


def test_image_only_pdf_rejected_without_llm_call() -> None:
    llm = FakeLLM()
    with pytest.raises(InvalidInputError, match="text-based"):
        make_parser(llm).parse("scan.pdf", (CVS / "image_only.pdf").read_bytes())
    assert llm.calls == []


@pytest.mark.parametrize(
    ("filename", "data"),
    [("cv.txt", b"hello world"), ("cv.pdf", b""), ("cv.docx", b"PK\x03\x04garbage")],
)
def test_bad_files_rejected(filename: str, data: bytes) -> None:
    with pytest.raises(InvalidInputError):
        make_parser(FakeLLM()).parse(filename, data)


def test_too_large_rejected() -> None:
    parser = CvParser(FakeLLM(), max_bytes=1024 * 1024, min_text_chars=1)
    with pytest.raises(InvalidInputError, match="1 MB"):
        parser.parse("cv.pdf", b"%PDF-" + b"x" * 1024 * 1024)


def test_retries_once_then_errors() -> None:
    attempts: list[int] = []

    def broken(_s: str, _u: str) -> CandidateProfile:
        attempts.append(1)
        from app.providers.errors import StructuredOutputError

        raise StructuredOutputError("bad json")

    llm = FakeLLM({CandidateProfile: broken})
    with pytest.raises(UpstreamError):
        make_parser(llm).parse("cv.pdf", (CVS / "alex_example_ml_engineer.pdf").read_bytes())
    assert len(attempts) == 2
