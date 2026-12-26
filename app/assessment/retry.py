"""Single retry loop for local assessments with domain-specific evidence checks."""
from collections.abc import Callable
from typing import TypeVar

from app.core.contracts import TextGenerator


Result = TypeVar("Result")


class RetryingAssessor:
    model_label: str
    retry_hint: str
    validation_failure: str
    empty_result_message: str
    error_limit = 1000
    include_error_type = False
    invalid_attempts_message: str

    def __init__(self, client: TextGenerator, max_attempts: int = 2):
        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or max_attempts < 1:
            raise ValueError(self.invalid_attempts_message)
        self.client = client
        self.max_attempts = max_attempts

    def _generate_validated(self, base_prompt: str, validate: Callable[[str], Result]) -> Result:
        """Retry invalid output only. A model transport failure stops immediately."""
        prompt = base_prompt
        for attempt in range(1, self.max_attempts + 1):
            try:
                raw = self.client.generate(prompt)
            except Exception as exc:
                raise RuntimeError(
                    f"{self.model_label}模型调用失败：{type(exc).__name__}: {exc}"
                ) from exc

            try:
                return validate(raw)
            except ValueError as exc:
                error = f"{type(exc).__name__}: {exc}" if self.include_error_type else str(exc)
                if attempt >= self.max_attempts:
                    raise ValueError(self.validation_failure.format(attempt=attempt, error=error)) from exc
                prompt = base_prompt + self.retry_hint.format(error=error[:self.error_limit])

        raise RuntimeError(self.empty_result_message)
