"""Failures of assessment infrastructure, separate from invalid candidate requests."""
from app.provider_routing import classify_provider_error


class MissingQuestionMaterial(ValueError):
    """The draft omitted its required problem material."""


class JudgmentUnavailableError(RuntimeError):
    """No valid assessment was obtained; the original snapshot must remain unchanged."""
    error_code = "AI_JUDGMENT_VALIDATION_EXHAUSTED"


class QuestionUnavailableError(RuntimeError):
    """Generation failed after retries; preserve the stored session and allow retry."""
    error_code = "AI_QUESTION_VALIDATION_EXHAUSTED"


class BlueprintUnavailableError(RuntimeError):
    """The generated rubric failed review after repair, with valid client input."""
    error_code = "AI_BLUEPRINT_VALIDATION_EXHAUSTED"


RATE_LIMIT_MESSAGE = "Hệ thống AI đang quá tải tạm thời. Vui lòng thử lại sau ít phút."
PROVIDER_UNAVAILABLE_MESSAGE = "Dịch vụ AI tạm thời không khả dụng. Vui lòng thử lại sau."


class ProviderUnavailableError(RuntimeError):
    """A bounded provider retry was exhausted; never expose its raw response."""

    def __init__(self, message: str | None = None, *, status: int = 503, error_code: str | None = None):
        resolved = message or (RATE_LIMIT_MESSAGE if status == 429 else PROVIDER_UNAVAILABLE_MESSAGE)
        super().__init__(resolved)
        self.status = status
        self.error_code = error_code or classify_provider_error(status)
