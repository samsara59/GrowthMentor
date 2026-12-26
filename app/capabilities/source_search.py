
"""从已建立的教材原文集合检索，缺失时显式停用。"""

import os

from pathlib import Path

from app.core.paths import get_books_dir, get_data_dir


COLLECTION = "growthmentor_source_chunks_v1"


# ============================================
# 1. 原始教材检索器
# ============================================

class LocalSourceSearch:

    def __init__(
        self,
        collection,
        model: str = "bge-m3",
        base_url: str | None = None,
    ):

        self.collection = collection

        self.model = model

        self.base_url = (
            base_url or os.getenv("GROWTH_OLLAMA_URL", "http://127.0.0.1:11434")
        ).rstrip("/")
        from app.modeling.gateway import ModelGateway
        from app.modeling.providers import OllamaProvider, OpenAICompatibleProvider
        api_base = os.getenv("EMBEDDING_BASE_URL") or os.getenv("GM_API_BASE_URL") or None
        api_key = os.getenv("EMBEDDING_API_KEY") or os.getenv("GM_API_KEY") or os.getenv("OPENAI_API_KEY") or None
        api_model = os.getenv("EMBEDDING_MODEL_NAME") or os.getenv("GM_API_EMBEDDING_MODEL") or "text-embedding-3-small"
        self._gateway = ModelGateway({
            "ollama": OllamaProvider(base_url=self.base_url, default_model=model),
            "api": OpenAICompatibleProvider(base_url=api_base, api_key=api_key, default_model=api_model),
        })

    # ========================================
    # 2. 把检索问题转换为向量
    # ========================================

    def _embed_openai(
        self, text: str, *, cloud_consent: bool = False, redacted: bool = False
    ) -> list[float]:
        """Explicitly consented/redacted API embedding; never selected implicitly."""
        if not cloud_consent or not redacted:
            raise PermissionError(
                "云端向量化需要调用方显式提供 cloud_consent=True 和 redacted=True"
            )
        model_name = os.getenv("EMBEDDING_MODEL_NAME") or os.getenv("GM_API_EMBEDDING_MODEL") or "text-embedding-3-small"
        vectors = self._gateway.embed(
            [text], routing_mode="cloud_redacted_only", preferred_model=model_name,
            cloud_consent=True, redacted=True, privacy_scope="private_synced",
        )
        return vectors[0]

    def _embed(
        self, text: str, *, cloud_consent: bool = False, redacted: bool = False
    ) -> list[float]:
        backend = os.getenv("GROWTH_EMBEDDING_BACKEND", "ollama").strip().lower()
        if backend == "openai":
            return self._embed_openai(text, cloud_consent=cloud_consent, redacted=redacted)
        if backend != "ollama":
            raise ValueError("Unsupported embedding backend: " + backend)
        return self._gateway.embed(
            [text], routing_mode="local_only", preferred_model=self.model
        )[0]

    # ========================================
    # 3. 通过Chroma检索教材原文
    # ========================================

    def search(
        self,
        query: str,
        limit: int = 3,
        *,
        cloud_consent: bool = False,
        query_redacted: bool = False,
    ) -> list[dict]:

        if (
            not query.strip()
            or not 1 <= limit <= 10
        ):

            raise ValueError(
                "检索问题或数量无效"
            )

        count = self.collection.count()

        if count == 0:
            return []

        raw = self.collection.query(
            query_embeddings=[
                self._embed(query, cloud_consent=cloud_consent, redacted=query_redacted)
            ],

            n_results=min(
                limit,
                count,
            ),

            include=[
                "documents",
                "metadatas",
                "distances",
            ],
        )

        documents = (
            raw.get("documents") or [[]]
        )[0]

        metadatas = (
            raw.get("metadatas") or [[]]
        )[0]

        distances = (
            raw.get("distances") or [[]]
        )[0]

        results = []

        for doc, metadata, distance in zip(
            documents,
            metadatas,
            distances,
        ):

            meta = metadata or {}

            source = meta.get("source")

            if (
                not isinstance(source, str)
                or not source.strip()
                or not isinstance(doc, str)
                or not doc.strip()
            ):
                continue

            results.append({
                "source": source,

                "location": str(
                    meta.get(
                        "location",
                        "not_recorded",
                    )
                ),

                "quote": doc[:500],

                "distance": float(distance),

                "verification": (
                    "retrieved_not_checked"
                ),
            })

        return results


# ============================================
# 4. 将原文检索绑定到现有能力注册表
# ============================================



def verify_retrieved_sources(results, books_dir):
    """
    Check retrieved excerpts against original books.

    Only trusted local verification may set the
    verified_against_original status.
    """
    from app.knowledge.source_provenance import (
        SourceCatalog,
        verify_excerpt,
    )

    if not Path(books_dir).is_dir():
        return results

    catalog = SourceCatalog(books_dir)
    checked = []

    for item in results:
        record = dict(item)

        record["verification"] = "retrieved_not_checked"
        record.pop("original_text", None)

        result = verify_excerpt(
            catalog,
            record.get("source", ""),
            record.get("quote", ""),
        )

        record["provenance_status"] = result.status
        record["provenance_location"] = result.located_at

        if result.status == "matched_original_text":
            # Verification was performed against a real file.
            # Keep only the matched excerpt in session data,
            # not the entire private source document.
            record["verification"] = (
                "verified_against_original"
            )
            record["original_text"] = record["quote"]

        checked.append(record)

    return checked

def connect_source_search(
    registry,
    root: Path,
) -> str:

    folder = get_data_dir(root=root) / "chroma"

    if not folder.is_dir():

        return (
            "教材原文Chroma目录不存在；"
            "可先完成第63课索引。"
        )

    try:

        import chromadb

        client = chromadb.PersistentClient(
            path=str(folder)
        )

        # 只打开已存在的Collection
        collection = client.get_collection(
            name=COLLECTION
        )

        if collection.count() == 0:

            return (
                "原文索引存在，但向量数量为0。"
            )

        backend = LocalSourceSearch(
            collection
        )

        books_dir = get_books_dir(root=root)

        def checked_search(query: str, limit: int = 3):
            results = backend.search(
                query=query,
                limit=limit,
            )

            return verify_retrieved_sources(
                results,
                books_dir,
            )

        registry.bind(
            "knowledge.retrieve",
            checked_search,
        )

        return (
            "已连接原文索引："
            f"{collection.count()}个文本块；"
            "尚未逐字核验来源。"
        )

    except Exception as exc:

        return (
            "未绑定原文检索："
            f"{type(exc).__name__}"
            "（检查Collection和依赖）。"
        )
