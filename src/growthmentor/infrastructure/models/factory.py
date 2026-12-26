from __future__ import annotations

import os

from growthmentor.application.services.model_gateway import ModelGateway
from growthmentor.infrastructure.models.ollama_provider import OllamaProvider
from growthmentor.infrastructure.models.openai_compatible_provider import OpenAICompatibleProvider


def build_model_gateway_from_env() -> ModelGateway:
    """Build providers from environment variables without making any model call."""
    local = OllamaProvider(
        base_url=os.getenv("GROWTHMENTOR_OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
        model_id=os.getenv("GROWTHMENTOR_OLLAMA_MODEL", "gemma3:4b"),
        timeout=int(os.getenv("GROWTHMENTOR_LOCAL_TIMEOUT", "180")),
    )
    providers = {"ollama": local}

    api_base = os.getenv("GROWTHMENTOR_API_BASE_URL", "").strip()
    api_key = os.getenv("GROWTHMENTOR_API_KEY", "").strip()
    api_model = os.getenv("GROWTHMENTOR_API_MODEL", "").strip()
    if api_base and api_key and api_model:
        providers["api"] = OpenAICompatibleProvider(
            base_url=api_base,
            api_key=api_key,
            model_id=api_model,
            timeout=int(os.getenv("GROWTHMENTOR_API_TIMEOUT", "120")),
        )

    return ModelGateway(providers)
