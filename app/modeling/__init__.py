"""统一模型调用边界：本地 Ollama 与显式授权的 OpenAI-compatible API。"""
from .contracts import ModelRequest, ModelResponse
from .gateway import ModelGateway, ModelRoutingError
from .providers import OllamaProvider, OpenAICompatibleProvider

__all__ = ["ModelRequest", "ModelResponse", "ModelGateway", "ModelRoutingError", "OllamaProvider", "OpenAICompatibleProvider"]
