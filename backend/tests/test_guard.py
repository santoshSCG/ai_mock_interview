import pytest

from app.services.guard import protected_terms_in


@pytest.mark.parametrize(
    "text",
    ["How old are you?", "Are you married?", "Do you need a visa?", "What is your nationality?"],
)
def test_flags_protected(text: str) -> None:
    assert protected_terms_in(text)


@pytest.mark.parametrize(
    "text",
    [
        "How did you manage the MLflow migration?",
        "Tell me about the medical imaging model on your CV.",
        "What is your notice period?",
        "How do you trace latency regressions?",
    ],
)
def test_allows_normal(text: str) -> None:
    assert protected_terms_in(text) == []
