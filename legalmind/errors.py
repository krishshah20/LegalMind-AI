"""Errors whose message is safe and useful to show to the user."""

from __future__ import annotations


class AppError(Exception):
    """Base class. `str(error)` is always written for the user."""

    status = 500
    code = "internal_error"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message

    def __str__(self) -> str:
        # LangGraph appends task names to `args`, which users should not see.
        return self.message


class ConfigurationError(AppError):
    status = 503
    code = "not_configured"


class NotFoundError(AppError):
    """Also used for things owned by someone else, so their existence is not revealed."""

    status = 404
    code = "not_found"


class ConflictError(AppError):
    status = 409
    code = "conflict"


class AuthError(AppError):
    status = 401
    code = "unauthorized"


class TooManyRequestsError(AppError):
    status = 429
    code = "rate_limited"


class RequestError(AppError):
    status = 422
    code = "invalid_request"


class DocumentError(AppError):
    """The file cannot be processed."""

    status = 422
    code = "invalid_document"


class FileTooLargeError(DocumentError):
    status = 413
    code = "file_too_large"


class LLMError(AppError):
    """A model call failed.

    `retry` means the same model may succeed if asked again.
    `fallback` means another model may succeed.
    """

    status = 502
    code = "llm_error"
    retry = False
    fallback = False

    def __init__(self, message: str, *, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class LLMTemporaryError(LLMError):
    """Timeouts, lost connections and server errors."""

    status = 503
    code = "llm_unavailable"
    retry = True
    fallback = True


class LLMRateLimitError(LLMTemporaryError):
    code = "llm_rate_limited"


class ModelUnavailableError(LLMError):
    """The model was retired, or this key cannot use it."""

    status = 503
    code = "llm_model_unavailable"
    fallback = True


class LLMAuthenticationError(LLMError):
    status = 503
    code = "llm_key_rejected"


class LLMRequestTooLargeError(LLMError):
    status = 413
    code = "llm_request_too_large"


class LLMInvalidOutputError(LLMError):
    """The model replied, but not in the required form."""

    code = "llm_invalid_output"
