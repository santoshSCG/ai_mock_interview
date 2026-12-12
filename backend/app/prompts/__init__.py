"""Versioned prompt files. Load by name and version, e.g. load_prompt("interviewer", "v1")."""

from functools import cache
from pathlib import Path

_DIR = Path(__file__).parent


@cache
def load_prompt(name: str, version: str) -> str:
    path = _DIR / f"{name}_{version}.md"
    return path.read_text(encoding="utf-8").strip()
