"""Failures of assessment infrastructure, separate from invalid candidate requests."""


class MissingQuestionMaterial(ValueError):
    """The repair returned a question but omitted its required problem material."""


class JudgmentUnavailableError(RuntimeError):
    """No valid assessment was obtained; the original snapshot must remain unchanged."""
    error_code = "AI_JUDGMENT_VALIDATION_EXHAUSTED"


class QuestionUnavailableError(RuntimeError):
    """Generation failed after retries; preserve the stored session and allow retry."""
    error_code = "AI_QUESTION_VALIDATION_EXHAUSTED"


class BlueprintUnavailableError(RuntimeError):
    """The generated rubric failed review after repair, with valid client input."""
    error_code = "AI_BLUEPRINT_VALIDATION_EXHAUSTED"


class ProviderUnavailableError(RuntimeError):
    """A bounded provider retry was exhausted; never expose its raw response."""

    def __init__(self, message: str, *, status: int, error_code: str | None = None):
        super().__init__(message)
        self.status = status
        if error_code is not None:
            self.error_code = error_code
        elif status == 429:
            self.error_code = "AI_RATE_LIMITED"
        elif status in {401, 402}:
            self.error_code = "AI_PROVIDER_AUTH_OR_QUOTA"
        else:
            self.error_code = "AI_UPSTREAM_TRANSIENT"
