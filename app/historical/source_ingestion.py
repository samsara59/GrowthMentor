"""Local historical-source ingestion and lightweight BM25-style retrieval.

No URLs are fetched. The user selects a local document and the source metadata
must already exist in the historical-person registry.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable

from app.historical.matcher import tokens

MAX_SOURCE_BYTES = 25 * 1024 * 1024
CHUNK_SIZE = 1400
CHUNK_OVERLAP = 180


class _TextHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._hidden_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self._hidden_depth += 1
        if tag in {"p", "div", "br", "li", "h1", "h2", "h3", "section"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"} and self._hidden_depth:
            self._hidden_depth -= 1
        if tag in {"p", "div", "li", "h1", "h2", "h3", "section"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._hidden_depth and data.strip():
            self.parts.append(data.strip())


def extract_source_text(path: str | Path) -> str:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"史料文件不存在：{source}")
    if source.stat().st_size > MAX_SOURCE_BYTES:
        raise ValueError("史料文件超过 25 MB")
    suffix = source.suffix.casefold()
    if suffix in {".txt", ".md", ".rst", ".csv"}:
        text = source.read_text(encoding="utf-8-sig", errors="replace")
    elif suffix in {".html", ".htm"}:
        parser = _TextHTMLParser()
        parser.feed(source.read_text(encoding="utf-8-sig", errors="replace"))
        text = "\n".join(parser.parts)
    elif suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise RuntimeError("读取 PDF 需要安装 pypdf；可先将史料另存为 TXT/HTML/Markdown") from exc
        reader = PdfReader(str(source))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    else:
        raise ValueError("支持的史料格式：TXT、Markdown、HTML、PDF、RST、CSV")
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 100:
        raise ValueError("未提取到足够的史料正文（至少 100 个字符）")
    return text


def chunk_text(text: str, *, chunk_size: int = CHUNK_SIZE,
               overlap: int = CHUNK_OVERLAP) -> list[dict]:
    if not isinstance(text, str) or not text.strip():
        return []
    if not 300 <= chunk_size <= 5000 or not 0 <= overlap < chunk_size // 2:
        raise ValueError("chunk_size/overlap 参数无效")
    normalized = text.strip()
    chunks = []
    start = 0
    while start < len(normalized):
        end = min(len(normalized), start + chunk_size)
        if end < len(normalized):
            boundary = max(normalized.rfind("\n", start, end),
                           normalized.rfind("。", start, end),
                           normalized.rfind(". ", start, end))
            if boundary > start + chunk_size // 2:
                end = boundary + 1
        content = normalized[start:end].strip()
        if content:
            chunks.append({"chunk_index": len(chunks), "char_start": start,
                           "char_end": end, "content": content})
        if end >= len(normalized):
            break
        start = max(start + 1, end - overlap)
    return chunks


def retrieve_chunks(query: str, documents: Iterable[dict], *, top_k: int = 5) -> list[dict]:
    if not isinstance(query, str) or not query.strip():
        return []
    if not 1 <= top_k <= 20:
        raise ValueError("top_k 必须为 1-20")
    docs = list(documents)
    if not docs:
        return []
    query_terms = tokens(query)
    if not query_terms:
        return []
    token_sets = [tokens(item.get("content", "")) for item in docs]
    df = Counter(term for values in token_sets for term in values)
    total = len(docs)
    scored = []
    for item, values in zip(docs, token_sets):
        if not values:
            continue
        common = query_terms & values
        if not common:
            continue
        score = sum(math.log(1 + (total - df[term] + 0.5) / (df[term] + 0.5))
                    for term in common)
        length_norm = 0.75 + 0.25 * (len(values) / max(1, sum(len(x) for x in token_sets) / total))
        score = score / length_norm
        scored.append({**item, "retrieval_score": round(score, 5),
                       "matched_terms": sorted(common)[:30]})
    return sorted(scored, key=lambda item: item["retrieval_score"], reverse=True)[:top_k]
