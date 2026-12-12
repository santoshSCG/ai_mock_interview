"""Structured LLM calls with one retry on validation failure (project rule)."""

import logging
from collections.abc import Callable

from pydantic import BaseModel

from app.providers.errors import ProviderError, StructuredOutputError
from app.providers.llm.base import LLMProvider
from app.services.errors import UpstreamError
from app.services.timing import timed

logger = logging.getLogger(__name__)


def generate_validated[T: BaseModel](
    llm: LLMProvider,
    *,
    system: str,
    user: str,
    schema: type[T],
    validate: Callable[[T], list[str]] | None = None,
    purpose: str,
    fast: bool = False,
) -> T:
    """Call the LLM; on schema or semantic validation failure retry once with the errors.

    `validate` returns a list of problems (empty when the result is acceptable).
    Raises UpstreamError after the second failure or on provider errors.
    """
    prompt = user
    for attempt in (1, 2):
        try:
            with timed(f"llm:{purpose}:attempt{attempt}"):
                result = llm.generate_structured(
                    system=system, user=prompt, schema=schema, fast=fast
                )
        except StructuredOutputError as exc:
            problems = [f"Response did not match the schema: {exc}"]
        except ProviderError as exc:
            raise UpstreamError(f"{purpose}: {exc}") from exc
        else:
            problems = validate(result) if validate else []
            if not problems:
                return result
        logger.info("%s: attempt %d invalid (%d problems)", purpose, attempt, len(problems))
        prompt = (
            f"{user}\n\nYour previous response was rejected for these reasons:\n"
            + "\n".join(f"- {p}" for p in problems[:10])
            + "\nReturn a corrected response."
        )
    raise UpstreamError(f"{purpose}: the model returned invalid output twice")
