"""Canonical model request/response contracts shared by the runtime and V2 facade."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Mapping

@dataclass(frozen=True)
class ModelRequest:
    request_id: str
    purpose: str
    messages: tuple[Mapping[str, Any], ...]
    routing_mode: Any = "local_only"
    privacy_scope: Any = "private_local"
    cloud_consent: bool = False
    redacted: bool = False
    preferred_model: str | None = None
    response_format: Any = "text"
    parameters: Mapping[str, Any] = field(default_factory=dict)
    timeout_seconds: int | None = None

@dataclass(frozen=True)
class ModelResponse:
    request_id: str
    provider_id: str
    model_id: str
    content: str
    latency_ms: int | None = None
    usage: Mapping[str, int] = field(default_factory=dict)
    provenance: Mapping[str, str] = field(default_factory=dict)
