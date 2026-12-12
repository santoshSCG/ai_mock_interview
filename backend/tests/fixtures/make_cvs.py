"""Generate the synthetic CV fixtures. All people and companies are fictional.

Run: uv run python tests/fixtures/make_cvs.py
"""

from pathlib import Path

import docx

OUT = Path(__file__).parent / "cvs"

CV_LINES = [
    "Alex Example",
    "Machine Learning Engineer",
    "Experience",
    "ML Engineer, Synthetic Analytics Ltd, Jan 2021 to present",
    "- Built a real-time recommendation service in Python and PyTorch serving 2M users",
    "- Cut model serving latency by 40% by moving inference to ONNX Runtime on Kubernetes",
    "- Set up MLflow model registry and CI for 12 production models",
    "Data Scientist, Example Retail plc, Jan 2019 to Dec 2020",
    "- Built a churn model with XGBoost that reduced churn by 8%",
    "Education",
    "MSc Computer Science, University of Nowhere, 2018",
    "Skills: Python, PyTorch, Kubernetes, MLflow, SQL, AWS, Docker",
]


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_text_pdf(lines: list[str]) -> bytes:
    """Minimal single-page PDF with Helvetica text (no extra dependencies)."""
    ops = ["BT", "/F1 11 Tf", "50 780 Td", "14 TL"]
    for line in lines:
        ops.append(f"({_pdf_escape(line)}) Tj T*")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


def make_docx(lines: list[str], path: Path) -> None:
    document = docx.Document()
    for line in lines:
        document.add_paragraph(line)
    document.save(str(path))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "alex_example_ml_engineer.pdf").write_bytes(make_text_pdf(CV_LINES))
    make_docx(CV_LINES, OUT / "alex_example_ml_engineer.docx")
    (OUT / "image_only.pdf").write_bytes(make_text_pdf([]))


if __name__ == "__main__":
    main()
