"""Post-check that interviewer utterances do not touch protected characteristics.

This is a backstop for the prompt rule, not a classifier: it flags obvious terms.
"""

import re

_PROTECTED_TERMS = [
    r"how old",
    r"your age",
    r"date of birth",
    r"birthday",
    r"married",
    r"marital",
    r"spouse",
    r"husband",
    r"wife",
    r"children",
    r"kids",
    r"pregnan\w*",
    r"religio\w*",
    r"church",
    r"mosque",
    r"temple",
    r"nationality",
    r"citizenship",
    r"visa",
    r"right to work",
    r"work permit",
    r"ethnic\w*",
    r"race",
    r"disabilit\w*",
    r"health condition",
    r"sexual orientation",
    r"gender",
    r"where are you (originally )?from",
]
_PATTERN = re.compile(r"\b(" + "|".join(_PROTECTED_TERMS) + r")\b", re.IGNORECASE)


def protected_terms_in(text: str) -> list[str]:
    return sorted({m.group(0).lower() for m in _PATTERN.finditer(text)})
