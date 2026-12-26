"""Concrete chat and embedding providers; no implicit provider fallback."""
from __future__ import annotations

import os
import time
from typing import Any, Mapping, Sequence
from urllib.parse import urlsplit

from .contracts import ModelResponse
from .transport import request_json


class ProviderError(RuntimeError):
    pass


def _format_for_ollama(value: Any) -> Any:
    if value in (None, "text"):
        return None
    if value == "json":
        return "json"
    return value


def _extract_openai_content(payload: dict[str, Any]) -> str:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ProviderError("OpenAI-compatible response has no choices")
    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise ProviderError("OpenAI-compatible response has no message")
    content = message.get("content")
    if isinstance(content, str):
        result = content
    elif isinstance(content, list):
        result = "".join(
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict) and part.get("type") in ("text", "output_text")
        )
    else:
        result = ""
    if not result.strip():
        raise ProviderError("OpenAI-compatible provider returned empty content")
    return result.strip()


class OllamaProvider:
    provider_id = "ollama"

    def __init__(self, *, base_url: str | None = None, default_model: str | None = None,
                 timeout: int = 300):
        self.base_url = (base_url or os.getenv("GM_OLLAMA_URL") or
                         os.getenv("GROWTH_OLLAMA_URL") or
                         "http://127.0.0.1:11434").rstrip("/")
        self.default_model = (default_model or os.getenv("GM_CHAT_MODEL") or
                              os.getenv("GROWTH_OLLAMA_MODEL") or "gemma3:4b")
        self.timeout = int(timeout)
        parsed = urlsplit(self.base_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Invalid Ollama base URL")
        if self.timeout <= 0:
            raise ValueError("Ollama timeout must be positive")

    def _post_chat(self, *, model: str, messages: Sequence[Mapping[str, Any]],
                   response_format: Any = "text", options: Mapping[str, Any] | None = None,
                   think: bool | None = None, keep_alive: str | int | None = None,
                   timeout: int | None = None, max_response_bytes: int = 4_000_000) -> tuple[str, dict[str, Any]]:
        if not model:
            raise ValueError("Ollama model is required")
        if not messages:
            raise ValueError("At least one chat message is required")
        body: dict[str, Any] = {
            "model": model,
            "stream": False,
            "messages": [dict(item) for item in messages],
            "options": dict(options or {}),
        }
        fmt = _format_for_ollama(response_format)
        if fmt is not None:
            body["format"] = fmt
        if think is not None:
            body["think"] = think
        if keep_alive is not None:
            body["keep_alive"] = keep_alive
        raw = request_json(
            self.base_url + "/api/chat", body,
            timeout=timeout or self.timeout,
            bypass_proxy=True,
            max_response_bytes=max_response_bytes,
        )
        message = raw.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ProviderError("Ollama returned empty chat content")
        if raw.get("done") is False:
            raise ProviderError("Ollama generation incomplete")
        if raw.get("done_reason") == "length":
            raise ProviderError("Ollama output truncated by token limit")
        return content.strip(), raw

    def chat(self, *, model: str | None, messages: Sequence[Mapping[str, Any]],
             response_format: Any = "text", options: Mapping[str, Any] | None = None,
             think: bool | None = None, keep_alive: str | int | None = None,
             timeout: int | None = None, max_response_bytes: int = 4_000_000) -> str:
        return self._post_chat(
            model=model or self.default_model, messages=messages,
            response_format=response_format, options=options, think=think,
            keep_alive=keep_alive, timeout=timeout,
            max_response_bytes=max_response_bytes,
        )[0]

    def chat_json(self, *, system: str, prompt: str, schema: dict[str, Any],
                  model: str | None = None, options: Mapping[str, Any] | None = None,
                  timeout: int | None = None) -> dict[str, Any]:
        import json
        content = self.chat(
            model=model,
            messages=({"role": "system", "content": system},
                      {"role": "user", "content": prompt}),
            response_format=schema,
            options=options or {"temperature": 0.1, "num_predict": 1300},
            timeout=timeout,
        )
        try:
            value = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ProviderError("Ollama did not return valid JSON") from exc
        if not isinstance(value, dict):
            raise ProviderError("Ollama JSON response must be an object")
        return value

    def generate_text(self, prompt: str, *, model: str | None = None, api_mode: str = "generate",
                      response_format: Any = "json", num_gpu: int | None = None,
                      num_predict: int | None = None, think: bool | None = None,
                      keep_alive: str | int | None = None, timeout: int | None = None) -> str:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt cannot be empty")
        if api_mode not in ("generate", "chat"):
            raise ValueError("api_mode must be generate or chat")
        options: dict[str, Any] = {"temperature": 0}
        if num_gpu is not None:
            options["num_gpu"] = num_gpu
        if num_predict is not None:
            if num_predict <= 0:
                raise ValueError("num_predict must be positive")
            options["num_predict"] = num_predict
        body: dict[str, Any] = {
            "model": model or self.default_model,
            "stream": False,
            "options": options,
        }
        fmt = _format_for_ollama(response_format)
        if fmt is not None:
            body["format"] = fmt
        if keep_alive is not None:
            body["keep_alive"] = keep_alive
        if think is not None:
            body["think"] = think
        if api_mode == "chat":
            body["messages"] = [{"role": "user", "content": prompt}]
            endpoint = "/api/chat"
        else:
            body["prompt"] = prompt
            endpoint = "/api/generate"
        raw = request_json(
            self.base_url + endpoint, body,
            timeout=timeout or self.timeout,
            bypass_proxy=True,
            max_response_bytes=4_000_000,
        )
        if raw.get("done") is False:
            raise ProviderError("Ollama generation incomplete")
        if raw.get("done_reason") == "length":
            raise ProviderError("Ollama output truncated by token limit")
        if api_mode == "chat":
            message = raw.get("message")
            output = message.get("content") if isinstance(message, dict) else None
        else:
            output = raw.get("response")
        if not isinstance(output, str) or not output.strip():
            raise ProviderError("Ollama returned empty final content")
        return output.strip()

    def embed(self, texts: Sequence[str], *, model: str | None = None,
              options: Mapping[str, Any] | None = None, timeout: int | None = None) -> list[list[float]]:
        if not texts or any(not isinstance(text, str) or not text.strip() for text in texts):
            raise ValueError("Embedding input must contain non-empty strings")
        body: dict[str, Any] = {"model": model or os.getenv("GM_EMBEDDING_MODEL", "bge-m3"),
                                "input": list(texts)}
        if options:
            body["options"] = dict(options)
        raw = request_json(self.base_url + "/api/embed", body,
                           timeout=timeout or self.timeout, bypass_proxy=True,
                           max_response_bytes=16_000_000)
        vectors = raw.get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            raise ProviderError("Ollama embedding response count mismatch")
        return _validate_vectors(vectors)

    def generate(self, request: Any) -> ModelResponse:
        started = time.monotonic()
        parameters = dict(getattr(request, "parameters", {}) or {})
        options = dict(parameters.pop("options", {}) or {})
        for key in ("temperature", "num_predict", "num_ctx", "num_gpu", "num_batch",
                    "top_k", "top_p", "repeat_penalty", "seed"):
            if key in parameters:
                options[key] = parameters.pop(key)
        requested_model = getattr(request, "preferred_model", None) or self.default_model
        content, raw = self._post_chat(
            model=requested_model,
            messages=getattr(request, "messages", ()),
            response_format=getattr(request, "response_format", "text"),
            options=options,
            think=parameters.pop("think", None),
            keep_alive=parameters.pop("keep_alive", None),
            timeout=getattr(request, "timeout_seconds", None) or parameters.pop("timeout_seconds", None),
        )
        usage = {}
        if isinstance(raw.get("prompt_eval_count"), int):
            usage["input_tokens"] = raw["prompt_eval_count"]
        if isinstance(raw.get("eval_count"), int):
            usage["output_tokens"] = raw["eval_count"]
        return ModelResponse(
            request_id=request.request_id, provider_id=self.provider_id,
            model_id=str(raw.get("model") or requested_model),
            content=content, latency_ms=int((time.monotonic() - started) * 1000),
            usage=usage,
            provenance={"endpoint": "ollama_local", "routing": "local_only"},
        )


def _validate_vectors(vectors: Any) -> list[list[float]]:
    if not isinstance(vectors, list) or not vectors:
        raise ProviderError("Embedding response is empty")
    output: list[list[float]] = []
    dimension = None
    for vector in vectors:
        if not isinstance(vector, list) or not vector:
            raise ProviderError("Embedding vector is invalid")
        if any(type(value) not in (int, float) for value in vector):
            raise ProviderError("Embedding vector contains non-numeric values")
        if dimension is None:
            dimension = len(vector)
        elif len(vector) != dimension:
            raise ProviderError("Embedding vector dimensions are inconsistent")
        output.append([float(value) for value in vector])
    return output


class OpenAICompatibleProvider:
    provider_id = "api"

    def __init__(self, *, base_url: str | None = None, api_key: str | None = None,
                 default_model: str | None = None, timeout: int = 120,
                 require_api_key: bool = True):
        self.base_url = (base_url or os.getenv("GM_API_BASE_URL") or
                         os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        self.api_key = api_key if api_key is not None else (
            os.getenv("GM_API_KEY") or os.getenv("OPENAI_API_KEY") or "")
        self.default_model = (default_model or os.getenv("GM_API_MODEL") or
                              os.getenv("OPENAI_MODEL") or "gpt-4o-mini")
        self.timeout = int(timeout)
        self.require_api_key = bool(require_api_key)
        parsed = urlsplit(self.base_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Invalid OpenAI-compatible base URL")
        if self.timeout <= 0:
            raise ValueError("API timeout must be positive")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        local_hosts = {"localhost", "127.0.0.1", "::1"}
        if self.require_api_key and not self.api_key and urlsplit(self.base_url).hostname not in local_hosts:
            raise ProviderError("API key is not configured")
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        return headers

    def chat(self, *, model: str | None, messages: Sequence[Mapping[str, Any]],
             response_format: Any = "text", parameters: Mapping[str, Any] | None = None,
             timeout: int | None = None) -> tuple[str, dict[str, Any]]:
        body: dict[str, Any] = {
            "model": model or self.default_model,
            "messages": [dict(item) for item in messages],
            "stream": False,
        }
        allowed_parameters = {
            "temperature", "top_p", "max_tokens", "max_completion_tokens",
            "frequency_penalty", "presence_penalty", "stop", "seed", "user",
        }
        supplied_parameters = dict(parameters or {})
        if "num_predict" in supplied_parameters:
            budget = supplied_parameters.pop("num_predict")
            supplied_parameters.setdefault("max_tokens", budget)
        unknown = set(supplied_parameters) - allowed_parameters
        if unknown:
            raise ValueError("Unsupported API model parameters: " + ", ".join(sorted(unknown)))
        body.update(supplied_parameters)
        if response_format == "json":
            body["response_format"] = {"type": "json_object"}
        elif isinstance(response_format, dict):
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "growthmentor_response", "strict": True,
                                "schema": response_format},
            }
        raw = request_json(
            self.base_url + "/chat/completions", body,
            timeout=timeout or self.timeout, headers=self._headers(),
            max_response_bytes=8_000_000,
        )
        return _extract_openai_content(raw), raw

    def embed(self, texts: Sequence[str], *, model: str | None = None,
              timeout: int | None = None) -> list[list[float]]:
        if not texts or any(not isinstance(text, str) or not text.strip() for text in texts):
            raise ValueError("Embedding input must contain non-empty strings")
        raw = request_json(
            self.base_url + "/embeddings",
            {"model": model or os.getenv("GM_API_EMBEDDING_MODEL") or "text-embedding-3-small",
             "input": list(texts)},
            timeout=timeout or self.timeout, headers=self._headers(),
            max_response_bytes=16_000_000,
        )
        data = raw.get("data")
        if not isinstance(data, list) or len(data) != len(texts):
            raise ProviderError("API embedding response count mismatch")
        data = sorted(data, key=lambda item: int(item.get("index", 0)) if isinstance(item, dict) else 0)
        vectors = [item.get("embedding") for item in data if isinstance(item, dict)]
        return _validate_vectors(vectors)

    def generate(self, request: Any) -> ModelResponse:
        started = time.monotonic()
        content, raw = self.chat(
            model=getattr(request, "preferred_model", None),
            messages=getattr(request, "messages", ()),
            response_format=getattr(request, "response_format", "text"),
            parameters=getattr(request, "parameters", {}) or {},
            timeout=getattr(request, "timeout_seconds", None),
        )
        usage_raw = raw.get("usage") if isinstance(raw.get("usage"), dict) else {}
        usage = {key: int(value) for key, value in usage_raw.items()
                 if key in ("prompt_tokens", "completion_tokens", "total_tokens")
                 and isinstance(value, (int, float))}
        return ModelResponse(
            request_id=request.request_id, provider_id=self.provider_id,
            model_id=str(raw.get("model") or getattr(request, "preferred_model", None) or self.default_model),
            content=content, latency_ms=int((time.monotonic() - started) * 1000),
            usage=usage, provenance={"endpoint": "openai_compatible_api", "routing": "explicit_cloud"},
        )
