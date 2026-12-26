"""One policy-enforcing entry point for chat and embedding calls."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from .providers import OllamaProvider, OpenAICompatibleProvider


class ModelRoutingError(RuntimeError):
    pass


class ModelGateway:
    """Selects exactly one provider; local failures never trigger cloud fallback."""

    def __init__(self, providers: Mapping[str, Any], *,
                 local_provider_id: str = "ollama", cloud_provider_id: str = "api"):
        self._providers = dict(providers)
        self._local_provider_id = local_provider_id
        self._cloud_provider_id = cloud_provider_id

    @classmethod
    def from_environment(cls) -> "ModelGateway":
        return cls({
            "ollama": OllamaProvider(),
            "api": OpenAICompatibleProvider(),
        })

    @staticmethod
    def _mode_value(value: Any) -> str:
        return str(getattr(value, "value", value)).lower()

    def _select(self, *, routing_mode: Any, cloud_consent: bool = False,
                redacted: bool = False, privacy_scope: Any = "private_local"):
        mode = self._mode_value(routing_mode)
        if mode in ("local_only", "local_preferred_no_fallback"):
            provider = self._providers.get(self._local_provider_id)
            if provider is None:
                raise ModelRoutingError("Local provider unavailable; cloud fallback is disabled.")
            return provider
        if mode == "cloud_redacted_only":
            scope = self._mode_value(privacy_scope)
            if not cloud_consent:
                raise ModelRoutingError("Explicit cloud consent is required.")
            if not redacted:
                raise ModelRoutingError("Cloud request must be redacted.")
            if scope == "private_local":
                raise ModelRoutingError("Private-local data cannot be sent to a cloud provider.")
            provider = self._providers.get(self._cloud_provider_id)
            if provider is None:
                raise ModelRoutingError("Cloud provider is not configured.")
            return provider
        raise ModelRoutingError(f"Unsupported routing mode: {routing_mode}")

    def generate(self, request: Any):
        provider = self._select(
            routing_mode=request.routing_mode,
            cloud_consent=bool(getattr(request, "cloud_consent", False)),
            redacted=bool(getattr(request, "redacted", False)),
            privacy_scope=getattr(request, "privacy_scope", "private_local"),
        )
        response = provider.generate(request)
        if getattr(response, "request_id", None) != request.request_id:
            raise ModelRoutingError("Provider response request_id mismatch.")
        return response

    def embed(self, texts: Sequence[str], *, routing_mode: Any = "local_only",
              preferred_model: str | None = None, cloud_consent: bool = False,
              redacted: bool = False, privacy_scope: Any = "private_local") -> list[list[float]]:
        provider = self._select(
            routing_mode=routing_mode, cloud_consent=cloud_consent,
            redacted=redacted, privacy_scope=privacy_scope,
        )
        if not hasattr(provider, "embed"):
            raise ModelRoutingError("Selected provider does not support embeddings.")
        return provider.embed(texts, model=preferred_model)


def default_model_gateway() -> ModelGateway:
    return ModelGateway.from_environment()
