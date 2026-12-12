class ServiceError(Exception):
    """Base class for errors the API maps to 4xx/5xx responses."""


class InvalidInputError(ServiceError):
    """The client sent something unusable (bad file, wrong state)."""


class NotFoundError(ServiceError):
    pass


class ConflictError(ServiceError):
    """The request is not valid in the session's current state."""


class UpstreamError(ServiceError):
    """An LLM or STT provider failed after retries."""
