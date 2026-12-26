"""Legacy chat API backed by the canonical OpenAI-compatible provider."""

from dataclasses import dataclass
import os

from app.modeling.providers import OpenAICompatibleProvider, ProviderError
from app.modeling.transport import HTTPTransportError


@dataclass
class ModelConfig:
    base_url: str
    model_name: str
    api_key: str = ""
    timeout: int = 60


class ModelProvider:
    """Compatibility facade for older MentorModelAdapter and semantic-NLI callers."""

    def __init__(self, config: ModelConfig):
        self.config = config

    def chat(self, system_prompt: str, user_prompt: str) -> str:
        if not self.config.base_url.strip():
            raise ValueError("未配置模型 API 地址")
        if not self.config.model_name.strip():
            raise ValueError("未配置模型名称")

        provider = OpenAICompatibleProvider(
            base_url=self.config.base_url,
            api_key=self.config.api_key,
            default_model=self.config.model_name,
            timeout=self.config.timeout,
            # Preserve the legacy explicitly-configured endpoint contract.
            # New ModelGateway callers retain the secure default (True).
            require_api_key=False,
        )
        try:
            content, _ = provider.chat(
                model=self.config.model_name,
                messages=(
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ),
                parameters={"temperature": 0},
                timeout=self.config.timeout,
            )
            return content
        except ProviderError as exc:
            raise RuntimeError("模型返回格式不符合预期") from exc
        except HTTPTransportError as exc:
            raise RuntimeError(f"模型连接失败：{exc}") from exc


def provider_from_env():
    config = ModelConfig(
        base_url=os.getenv("MODEL_BASE_URL", ""),
        model_name=os.getenv("MODEL_NAME", ""),
        api_key=os.getenv("MODEL_API_KEY", ""),
    )
    return ModelProvider(config)
