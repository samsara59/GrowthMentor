from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
import hashlib
import re

from app.core.contracts import SearchBackend

@dataclass(frozen=True)
class MemoryEvidence:
    evidence_id: str
    category: str
    text: str
    source: str
    trust: str
    project_id: str | None = None

@dataclass(frozen=True)
class KnowledgeContext:
    query: str
    items: tuple[MemoryEvidence, ...]
    source_status: dict[str, str]
    limitations: tuple[str, ...]

    def as_prompt_context(self, max_chars: int = 9000) -> str:
        if type(max_chars) is not int or max_chars < 500:
            raise ValueError("max_chars 必须是至少 500 的整数")
        blocks = []
        remaining = max_chars
        for item in self.items:
            block = (
                f"[{item.evidence_id}] 类别={item.category}; "
                f"可信级别={item.trust}; 来源={item.source}; "
                f"项目={item.project_id or '未指定'}\n{item.text}"
            )
            if len(block) > remaining:
                if remaining > 100:
                    blocks.append(block[:remaining] + "…")
                break
            blocks.append(block)
            remaining -= len(block) + 2
        return "\n\n".join(blocks)

class KnowledgeRetriever(SearchBackend[Any], Protocol):
    """Knowledge providers can supply different native hit formats."""

class PersonalKnowledgeHub:
    """Read-through facade over existing memory/evidence/RAG stores.

    It does not copy source records into a new database. Evidence synchronization
    and review remain explicit user actions through the existing EvidenceBridge.
    """
    def __init__(
        self,
        root: str | Path,
        *,
        knowledge_retriever: KnowledgeRetriever | None = None,
        evidence_service: Any | None = None,
        cross_project_service: Any | None = None,
        ledger: Any | None = None,
    ):
        self.root = Path(root).resolve()
        self.knowledge_retriever = knowledge_retriever
        self._evidence_service = evidence_service
        self._cross_project_service = cross_project_service
        self.ledger = ledger

    @property
    def evidence_service(self):
        if self._evidence_service is None:
            from app.superagent.evidence_bridge import EvidenceBridgeService
            self._evidence_service = EvidenceBridgeService(self.root)
        return self._evidence_service

    @property
    def cross_project_service(self):
        if self._cross_project_service is None:
            from app.superagent.cross_project_learning import CrossProjectLearningService
            self._cross_project_service = CrossProjectLearningService(self.root)
        return self._cross_project_service

    @staticmethod
    def _stable_id(prefix: str, source: str, text: str) -> str:
        digest = hashlib.sha256((source + "\0" + text).encode("utf-8")).hexdigest()[:20]
        return f"{prefix}_{digest}"

    def retrieve(
        self,
        query: str,
        *,
        session_id: str,
        project_id: str | None = None,
        include_knowledge: bool = True,
        include_cross_project: bool = True,
        limit: int = 8,
    ) -> KnowledgeContext:
        if not isinstance(query, str) or not query.strip() or len(query) > 8000:
            raise ValueError("query 必须为 1–8000 个字符")
        if not isinstance(session_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session_id):
            raise ValueError("session_id 格式无效")
        if project_id is not None and (not isinstance(project_id, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", project_id)):
            raise ValueError("project_id 格式无效")
        if type(limit) is not int or not 1 <= limit <= 30:
            raise ValueError("limit 必须为 1–30")

        items: list[MemoryEvidence] = []
        status = {"personal_evidence": "not_checked", "cross_project": "not_checked",
                  "knowledge_rag": "not_requested"}
        limitations = [
            "经历证据和跨项目模式仅作为可追溯上下文，不自动推断个人能力或因果关系。",
            "未审核证据不会进入检索结果；来源发生变化后旧审核应失效。",
        ]

        # Existing EvidenceBridge retrieval: accepted records only, source DB remains authoritative.
        try:
            from app.superagent.evidence_bridge import mentor_context_from_db
            evidence_db = self.root / "data" / "superagent_evidence.db"
            contexts = mentor_context_from_db(
                evidence_db, session_id, query, root=self.root,
                max_cards=min(limit, 6),
            )
            for entry in contexts:
                text = str(entry.get("text", "")).strip()
                if not text:
                    continue
                # The source helper already restricts records to accepted review state.
                source = "superagent_evidence.db / accepted evidence_cards_v1"
                items.append(MemoryEvidence(
                    self._stable_id("ev", source, text),
                    str(entry.get("category", "experience_evidence")),
                    text, source, "human_reviewed_source_evidence",
                    project_id,
                ))
            status["personal_evidence"] = "available" if contexts else (
                "empty_or_no_relevant_accepted_evidence" if evidence_db.is_file() else "source_database_missing"
            )
        except Exception as exc:
            status["personal_evidence"] = f"unavailable:{type(exc).__name__}"
            limitations.append("个人证据检索发生错误，本轮已跳过该来源。")

        # Cross-project transfer hypotheses: accepted, user-scoped and evidence-validated only.
        if include_cross_project:
            try:
                from app.superagent.cross_project_learning import mentor_context_from_db as cross_context
                pattern_db = self.root / "data" / "superagent_experience.db"
                evidence_db = self.root / "data" / "superagent_evidence.db"
                contexts = cross_context(
                    pattern_db, evidence_db, session_id, query,
                    root=self.root, max_patterns=4,
                )
                for entry in contexts:
                    text = str(entry.get("text", "")).strip()
                    if not text:
                        continue
                    source = "superagent_experience.db / accepted cross_project_patterns_v1"
                    items.append(MemoryEvidence(
                        self._stable_id("xp", source, text),
                        str(entry.get("category", "cross_project_experience")),
                        text, source, "user_accepted_transfer_hypothesis",
                        project_id,
                    ))
                status["cross_project"] = "available" if contexts else "empty_or_not_relevant"
            except Exception as exc:
                status["cross_project"] = f"unavailable:{type(exc).__name__}"
                limitations.append("跨项目经验检索发生错误，本轮已跳过该来源。")
        else:
            status["cross_project"] = "disabled_by_request"

        # Existing RAG retriever returns only knowledge records approved by knowledge store.
        if include_knowledge:
            if self.knowledge_retriever is None:
                status["knowledge_rag"] = "not_configured"
                limitations.append("本次没有注入现有知识库 Retriever，因此未检索教材/文献知识。")
            else:
                try:
                    hits = self.knowledge_retriever.search(query, limit=min(limit, 10))
                    for hit in hits:
                        review = getattr(hit, "result", None)
                        item = getattr(review, "item", None)
                        if item is None:
                            continue
                        concept = str(getattr(item, "concept", "")).strip()
                        statement = str(getattr(item, "statement", "")).strip()
                        evidence_list = getattr(item, "evidence", None) or []
                        quotes = [str(getattr(e, "quote", "")).strip() for e in evidence_list]
                        quotes = [x for x in quotes if x]
                        if not concept or not statement:
                            continue
                        text = f"知识概念：{concept}\n知识陈述：{statement}"
                        if quotes:
                            text += "\n证据摘录：" + "；".join(quotes[:4])
                        source_refs = [
                            f"{getattr(e, 'source', 'unknown')}#{getattr(e, 'location', 'unknown')}"
                            for e in evidence_list[:4]
                        ]
                        source = "knowledge.db / supported review"
                        if source_refs:
                            source += " / " + " | ".join(source_refs)
                        distance = getattr(hit, "distance", None)
                        if distance is not None:
                            text += f"\n语义距离：{float(distance):.5f}"
                        items.append(MemoryEvidence(
                            self._stable_id("kb", source, concept + statement),
                            "approved_knowledge", text, source,
                            "knowledge_review_supported", project_id,
                        ))
                    status["knowledge_rag"] = "available" if hits else "no_supported_hits"
                except Exception as exc:
                    status["knowledge_rag"] = f"unavailable:{type(exc).__name__}"
                    limitations.append("知识库检索发生错误，本轮已跳过该来源。")
        else:
            status["knowledge_rag"] = "disabled_by_request"

        # Deduplicate by stable evidence id; preserve source-specific ordering.
        unique = {}
        for item in items:
            unique.setdefault(item.evidence_id, item)
        selected = tuple(list(unique.values())[:limit])
        result = KnowledgeContext(query.strip(), selected, status, tuple(dict.fromkeys(limitations)))

        if self.ledger is not None:
            try:
                self.ledger.event(
                    "knowledge.context_retrieved", actor="kernel",
                    project_id=project_id or "",
                    payload={
                        "session_id": session_id,
                        "query_length": len(query),
                        "item_count": len(selected),
                        "categories": sorted({x.category for x in selected}),
                        "source_status": status,
                    },
                )
            except Exception:
                # Observability must not break read-only retrieval.
                pass
        return result

    def sync_evidence(self, session_id: str) -> dict:
        """Explicitly sync source records into the existing EvidenceBridge ledger."""
        return self.evidence_service.sync(session_id)

    def review_evidence(self, evidence_id: str, *, action: str,
                        expected_fingerprint: str, actor: str = "unknown",
                        related_project_id: str | None = None, note: str = "") -> dict:
        return self.evidence_service.review(
            evidence_id, action=action, expected_fingerprint=expected_fingerprint,
            actor=actor, related_project_id=related_project_id, note=note,
        )

    def cross_project_snapshot(self) -> dict:
        return self.cross_project_service.snapshot()

    def scan_cross_project(self) -> dict:
        """Explicit scan; delegates to existing read-only evidence scanner."""
        return self.cross_project_service.scan()

    def create_transfer_pattern(self, suggestion_id: str, fields: dict) -> dict:
        return self.cross_project_service.create_pattern(suggestion_id, fields)

    def review_transfer_pattern(self, pattern_id: str, action: str, note: str = "") -> dict:
        return self.cross_project_service.review_pattern(pattern_id, action, note)
