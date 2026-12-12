"""Live tests against the real Gemini API. Run with: RUN_LIVE=1 uv run pytest -m live"""

import os

import pytest

from app.config import Settings
from app.deps import build_llm
from app.services.cv_parser import CvParser
from tests.conftest import CVS

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("RUN_LIVE") != "1", reason="set RUN_LIVE=1"),
]


def test_live_cv_parse() -> None:
    llm = build_llm(Settings(llm_provider="gemini"))
    parser = CvParser(llm, max_bytes=5 * 1024 * 1024, min_text_chars=200)
    profile = parser.parse("cv.pdf", (CVS / "alex_example_ml_engineer.pdf").read_bytes())
    assert profile.skills
    assert any("40%" in c for c in profile.notable_claims)
