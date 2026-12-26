from __future__ import annotations

from dataclasses import replace

from app.modeling.providers import OpenAICompatibleProvider as _CanonicalOpenAICompatibleProvider
from growthmentor.core.contracts import ModelRequest, ModelResponse


class OpenAICompatibleProvider:
    """V2 compatibility adapter over the canonical OpenAI-compatible provider."""

    provider_id = "api"

    def __init__(self, base_url: str, api_key: str, model_id: str, timeout: int = 120):
        if not base_url.strip() or not api_key.strip() or not model_id.strip():
            raise ValueError("API base_url, api_key and model_id are required.")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_id = model_id
        self.timeout = int(timeout)
        self._delegate = _CanonicalOpenAICompatibleProvider(
            base_url=self.base_url,
            api_key=self.api_key,
            default_model=self.model_id,
            timeout=self.timeout,
        )

    def generate(self, request: ModelRequest) -> ModelResponse:
        response = self._delegate.generate(request)
        raw_usage = dict(response.usage or {})
        usage = {}
        if isinstance(raw_usage.get("prompt_tokens"), int):
            usage["input_tokens"] = raw_usage["prompt_tokens"]
        if isinstance(raw_usage.get("completion_tokens"), int):
            usage["output_tokens"] = raw_usage["completion_tokens"]
        return replace(
            response,
            usage=usage,
            provenance={"endpoint": self.base_url, "transport": "openai_compatible_chat"},
        )
