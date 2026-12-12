"""CV file -> CandidateProfile."""

import logging

from app.models.profile import CandidateProfile
from app.prompts import load_prompt
from app.providers.llm.base import LLMProvider
from app.services.cv_text import detect_format, extract_text
from app.services.errors import InvalidInputError
from app.services.structured import generate_validated

PROMPT_NAME, PROMPT_VERSION = "cv_parser", "v1"
MAX_CV_CHARS = 30_000
logger = logging.getLogger(__name__)


class CvParser:
    def __init__(self, llm: LLMProvider, *, max_bytes: int, min_text_chars: int) -> None:
        self._llm = llm
        self._max_bytes = max_bytes
        self._min_text_chars = min_text_chars

    @property
    def model_name(self) -> str:
        return self._llm.model_name

    def parse(self, filename: str, data: bytes) -> CandidateProfile:
        if not data:
            raise InvalidInputError("The file is empty.")
        if len(data) > self._max_bytes:
            raise InvalidInputError(
                f"The file is larger than {self._max_bytes // (1024 * 1024)} MB."
            )
        fmt = detect_format(filename, data)
        text = extract_text(fmt, data)
        logger.info("Extracted CV text: format=%s chars=%d", fmt.value, len(text))
        if len(text) < self._min_text_chars:
            # OCR fallback is in docs/backlog.md.
            raise InvalidInputError(
                "We could not find enough text in this CV. Scanned or image-only CVs "
                "are not supported yet; please upload a text-based PDF or DOCX."
            )
        user = f"<cv>\n{text[:MAX_CV_CHARS]}\n</cv>"
        return generate_validated(
            self._llm,
            system=load_prompt(PROMPT_NAME, PROMPT_VERSION),
            user=user,
            schema=CandidateProfile,
            purpose="CV parsing",
        )
