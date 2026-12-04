"""Domain and API exceptions for Nova Study."""


class NovaStudyError(Exception):
    """Base exception for Nova Study."""


class DatabaseOperationError(NovaStudyError):
    """Raised when a database operation fails."""


class UnsupportedTypeException(NovaStudyError):
    """Raised when an unsupported file type is uploaded."""


class InvalidInputError(NovaStudyError):
    """Raised when invalid user input is supplied."""


class NotFoundError(NovaStudyError):
    """Raised when a requested resource does not exist."""


class ConflictError(NovaStudyError):
    """Raised on duplicate or conflicting state."""


class AuthenticationError(NovaStudyError):
    """Raised when authentication fails."""


class ConfigurationError(NovaStudyError):
    """Raised when required configuration (such as GEMINI_API_KEY) is missing."""


class ExternalServiceError(NovaStudyError):
    """Raised when an external AI or network service fails."""


class IncompleteGenerationError(ExternalServiceError):
    """Raised when AI output is empty or truncated."""


class ContextLengthExceededError(ExternalServiceError):
    """Raised when input exceeds model context limits."""


class RateLimitError(NovaStudyError):
    """Raised when transient API rate limits are hit."""


class QuotaExhaustedError(RateLimitError):
    """Raised when free-tier Gemini quota is exhausted."""


class FileOperationError(NovaStudyError):
    """Raised when reading or parsing an uploaded study file fails."""


class NetworkError(NovaStudyError):
    """Raised when a network request fails or times out."""
