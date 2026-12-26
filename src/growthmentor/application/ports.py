from __future__ import annotations

from pathlib import Path
from typing import Protocol, Sequence

from growthmentor.core.contracts import ModelRequest, ModelResponse, SourceRef, TaskRequest, TaskResult
from growthmentor.domain.entities import ErrorCase, ExperienceCandidate, KnowledgeCard, ReflectionRecord, SkillManifest


class ModelProvider(Protocol):
    provider_id: str

    def generate(self, request: ModelRequest) -> ModelResponse: ...


class SourceRepository(Protocol):
    def register_source(self, source: SourceRef) -> None: ...
    def get_source(self, source_id: str) -> SourceRef | None: ...


class KnowledgeRepository(Protocol):
    def add_card(self, card: KnowledgeCard) -> None: ...
    def search_cards(self, query: str, limit: int = 10) -> Sequence[KnowledgeCard]: ...


class ExperienceRepository(Protocol):
    def add_candidate(self, item: ExperienceCandidate) -> None: ...
    def list_candidates(self, limit: int = 100) -> Sequence[ExperienceCandidate]: ...


class ErrorbookRepository(Protocol):
    def add_error(self, item: ErrorCase) -> None: ...


class ReflectionRepository(Protocol):
    def add_reflection(self, item: ReflectionRecord) -> None: ...


class SkillRegistryRepository(Protocol):
    def get(self, skill_id: str, version: str | None = None) -> SkillManifest | None: ...
    def list_active(self) -> Sequence[SkillManifest]: ...


class TaskExecutor(Protocol):
    def execute(self, request: TaskRequest) -> TaskResult: ...


class ReadOnlyFileCatalog(Protocol):
    def inventory(self, root: Path) -> Sequence[Path]: ...
