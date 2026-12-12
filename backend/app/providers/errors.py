class ProviderError(Exception):
    """A provider call failed (network, auth, quota, or unusable response)."""


class StructuredOutputError(ProviderError):
    """The model's response did not validate against the requested schema."""
