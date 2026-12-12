from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMProvider(Protocol):
    """Chat completion with structured output. Business logic depends only on this."""

    @property
    def model_name(self) -> str: ...

    def generate_structured(
        self, *, system: str, user: str, schema: type[T], fast: bool = False
    ) -> T:
        """Return a validated instance of `schema`.

        `fast` asks for low-latency generation (less reasoning) for interactive turns.

        Raises StructuredOutputError if the response does not validate,
        ProviderError for any other failure.
        """
        ...
