"""Structured output for text clients and schema-aware JSON models."""
import json
from collections.abc import Callable
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.core.contracts import TextGenerator

Response = TypeVar("Response", bound=BaseModel)


class StructuredGenerator:
    def __init__(self, client: TextGenerator):
        self.client = client

    def generate_checked(self, prompt: str, schema: type[Response], error: str) -> Response:
        raw = self.client.generate(prompt)
        try:
            return schema.model_validate_json(raw)
        except ValidationError as exc:
            raise ValueError(error) from exc


Result = TypeVar("Result")


class JsonWorker:
    """Bounded generation for models that accept a separate system prompt and JSON schema."""

    SYSTEM: str
    retry_key = "上一轮格式错误"
    separator = " | "

    def __init__(
        self, model, attempts: int, *, max_attempts: int = 3, attempts_error: str = "attempts必须为1~3",
    ):
        if type(attempts) is not int or not 1 <= attempts <= max_attempts:
            raise ValueError(attempts_error)
        self.model = model
        self.attempts = attempts

    def _error_messages(self, attempt: int, message: str) -> tuple[str, str]:
        """Return the diagnostic for the caller and the correction sent to the model."""
        numbered = f"第{attempt}次：{message}"
        return numbered, numbered

    def _generate(
        self, payload: dict, schema: dict, validate: Callable[[object], Result], *,
        failure: str, limit: int, retry_hint: str = "", describe: Callable[[Exception], str] = str,
    ) -> Result:
        errors = []
        for attempt in range(1, self.attempts + 1):
            try:
                raw = self.model.generate_json(
                    self.SYSTEM, json.dumps(payload, ensure_ascii=False), schema
                )
                return validate(raw)
            except (TypeError, ValueError) as exc:
                diagnostic, correction = self._error_messages(attempt, describe(exc)[:limit])
                errors.append(diagnostic)
                if attempt < self.attempts:
                    payload[self.retry_key] = correction + retry_hint
        raise ValueError(failure + self.separator.join(errors))
