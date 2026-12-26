"""Backward-compatible Ollama text client backed by the shared model provider."""
from app.modeling.providers import OllamaProvider


class OllamaClient:
    def __init__(self, model="gemma3:4b", base_url="http://127.0.0.1:11434",
                 timeout=300, num_gpu=None, response_format="json", api_mode="generate",
                 think=None, num_predict=None, keep_alive=None):
        if api_mode not in ("generate", "chat"):
            raise ValueError("api_mode must be generate or chat")
        if num_predict is not None and num_predict <= 0:
            raise ValueError("num_predict must be positive")
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.num_gpu = num_gpu
        self.response_format = response_format
        self.api_mode = api_mode
        self.think = think
        self.num_predict = num_predict
        self.keep_alive = keep_alive
        self._provider = OllamaProvider(base_url=self.base_url, default_model=model, timeout=timeout)

    def generate(self, prompt: str) -> str:
        return self._provider.generate_text(
            prompt, model=self.model, api_mode=self.api_mode,
            response_format=self.response_format, num_gpu=self.num_gpu,
            num_predict=self.num_predict, think=self.think,
            keep_alive=self.keep_alive, timeout=self.timeout,
        )
