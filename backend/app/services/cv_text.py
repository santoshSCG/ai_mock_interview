"""Extract plain text from uploaded CV files."""

import io
import logging
import zipfile
from enum import StrEnum

import docx
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.services.errors import InvalidInputError

logger = logging.getLogger(__name__)


class CvFormat(StrEnum):
    PDF = "pdf"
    DOCX = "docx"


def detect_format(filename: str, data: bytes) -> CvFormat:
    """Detect by magic bytes, not by the client's content type."""
    if data.startswith(b"%PDF-"):
        return CvFormat.PDF
    if data.startswith(b"PK\x03\x04") and filename.lower().endswith(".docx"):
        return CvFormat.DOCX
    raise InvalidInputError("Upload a PDF or DOCX file.")


def extract_text(fmt: CvFormat, data: bytes) -> str:
    try:
        text = _extract_pdf(data) if fmt is CvFormat.PDF else _extract_docx(data)
    except (PdfReadError, zipfile.BadZipFile, ValueError, KeyError, OSError) as exc:
        logger.info("CV text extraction failed: %s", type(exc).__name__)
        raise InvalidInputError("The file could not be read. Is it a valid PDF or DOCX?") from exc
    return "\n".join(line.rstrip() for line in text.splitlines() if line.strip())


def _extract_pdf(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _extract_docx(data: bytes) -> str:
    document = docx.Document(io.BytesIO(data))
    parts: list[str] = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)
