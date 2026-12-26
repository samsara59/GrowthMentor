from __future__ import annotations

from dataclasses import replace

from app.modeling.providers import OllamaProvider as _CanonicalOllamaProvider
from growthmentor.core.contracts import ModelRequest, ModelResponse


class OllamaProvider:
    """V2 compatibility adapter over the canonical app.modeling Ollama provider."""

    provider_id = "ollama"

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model_id: str = "gemma3:4b",
        timeout: int = 180,
    ):
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.timeout = int(timeout)
        self._delegate = _CanonicalOllamaProvider(
            base_url=self.base_url,
            default_model=self.model_id,
            timeout=self.timeout,
        )

    def generate(self, request: ModelRequest) -> ModelResponse:
        response = self._delegate.generate(request)
        return replace(
            response,
            provenance={"endpoint": self.base_url, "transport": "ollama_chat"},
        )
