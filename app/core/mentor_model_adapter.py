"""
OpenAI-compatible model adapter for MentorPlanner.

Supports user-selected hosted or local APIs.
Does not require an Ollama installation.
"""

import json

from app.core.value_codec import parse_model_json

from app.agent.adaptive_mentor import (
    DECISION_JSON_SCHEMA as DECISION_JSON_SCHEMA,
    InvalidModelResponse,
    MentorDecisionModel,
)
from app.core.model_provider import ModelProvider


class MentorModelAdapter(MentorDecisionModel):

    def __init__(self, provider: ModelProvider):
        self.provider = provider

    def generate_json(
        self,
        system: str,
        payload: str,
        schema: dict,
    ) -> dict:
        schema_text = json.dumps(
            schema,
            ensure_ascii=False,
        )

        raw = self.provider.chat(
            system
            + "\nReturn only a JSON object matching "
              "this schema:\n"
            + schema_text,
            payload,
        )

        if not isinstance(raw, str):
            raise InvalidModelResponse(
                "Model response must be text"
            )

        try:
            result = parse_model_json(raw)
        except json.JSONDecodeError as exc:
            raise InvalidModelResponse(
                "Model response is not valid JSON"
            ) from exc

        if not isinstance(result, dict):
            raise InvalidModelResponse(
                "Model must return a JSON object"
            )

        return result
