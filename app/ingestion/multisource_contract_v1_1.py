"""GrowthMentor 多端/多模态采集 V1.1 —— 无副作用纯模型，不执行导入。

此模块是源证据层的契约与验证器，不是连接器或数据库迁移工具。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from hashlib import sha256
from typing import Any
import json
import re

SCHEMA_VERSION = '1.1.0'
BLOCK_TYPES = frozenset({'text','image','audio','video','table','structured','timeseries','attachment'})
ANCHOR_TYPES = frozenset({'page','bbox','timestamp','time_range','frame','cell','row','json_path','message_id','document_section','sample_range'})
CAPTURE_STATES = frozenset({'CAPTURED','PARSED','PARTIAL','UNSUPPORTED','FAILED','QUARANTINED'})
SYNC_STATES = frozenset({'LOCAL_ONLY','PENDING','SYNCED','CONFLICT','REVOKED'})
PROPOSAL_STATES = frozenset({'PROPOSED','REVIEW_REQUIRED','VERIFIED','REJECTED'})


def _time(value: str | None, name: str) -> None:
    if value is None:
        return
    try:
        parsed = datetime.fromisoformat(value.replace('Z','+00:00'))
    except (TypeError, ValueError) as exc:
        raise ValueError(f'{name}: invalid ISO8601') from exc
    if parsed.tzinfo is None:
        raise ValueError(f'{name}: timezone required')


def _slug(value: str, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{name}: required nonempty string')


@dataclass(frozen=True)
class CaptureEnvelope:
    """由接入端形成的不可变事实描述；仅包含元数据，不含原始正文。"""
    capture_id: str
    source_system: str
    source_event_id: str
    device_id: str
    captured_at: str
    source_locator: str
    mime_type: str
    sha256_hex: str
    size_bytes: int
    privacy_scope: str
    actor_attribution: str
    ingest_method: str
    consent_basis: str
    occurred_at: str | None = None
    origin_timezone: str | None = None
    original_name: str | None = None
    source_version: str | None = None
    raw_asset_ref: str | None = None
    capture_state: str = 'CAPTURED'
    sync_state: str = 'LOCAL_ONLY'
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self):
        for name in ('capture_id','source_system','source_event_id','device_id','source_locator',
                     'mime_type','privacy_scope','actor_attribution','ingest_method','consent_basis'):
            _slug(getattr(self,name),name)
        _time(self.captured_at,'captured_at')
        _time(self.occurred_at,'occurred_at')
        if not re.fullmatch('[0-9a-f]{64}',self.sha256_hex):
            raise ValueError('sha256_hex must be lowercase sha256')
        if self.size_bytes < 0:
            raise ValueError('size_bytes negative')
        if self.capture_state not in CAPTURE_STATES or self.sync_state not in SYNC_STATES:
            raise ValueError('invalid capture/sync state')
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError('unsupported envelope schema')

    @property
    def event_identity(self) -> str:
        """幂等标识；同文本不同消息必须视为不同事件。"""
        return sha256(f'{self.source_system}\0{self.source_event_id}\0{self.source_version or ""}'.encode()).hexdigest()


@dataclass(frozen=True)
class SourceAnchor:
    anchor_type: str
    selector: dict[str, Any]

    def __post_init__(self):
        if self.anchor_type not in ANCHOR_TYPES:
            raise ValueError('invalid anchor type')
        if not isinstance(self.selector, dict) or not self.selector:
            raise ValueError('anchor selector is required')


@dataclass(frozen=True)
class ContentBlock:
    block_id: str
    capture_id: str
    block_type: str
    source_anchor: SourceAnchor
    content_ref: str | None = None
    extraction_method: str | None = None
    confidence: float | None = None
    parent_block_id: str | None = None
    ordinal: int = 0

    def __post_init__(self):
        _slug(self.block_id,'block_id')
        _slug(self.capture_id,'capture_id')
        if self.block_type not in BLOCK_TYPES:
            raise ValueError('invalid block_type')
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError('confidence out of range')
        if self.ordinal < 0:
            raise ValueError('ordinal negative')


@dataclass(frozen=True)
class DomainProposal:
    """模型抽取的领域候选，不自动等同于已确认项目/任务/证据。"""
    proposal_id: str
    target_entity_type: str
    evidence_block_ids: tuple[str, ...]
    proposed_fields: dict[str, Any] = field(default_factory=dict)
    confidence: float | None = None
    review_state: str = 'PROPOSED'
    mapped_record_id: str | None = None

    def __post_init__(self):
        _slug(self.proposal_id,'proposal_id')
        _slug(self.target_entity_type,'target_entity_type')
        if not self.evidence_block_ids:
            raise ValueError('proposal requires evidence block ids')
        if self.review_state not in PROPOSAL_STATES:
            raise ValueError('invalid proposal state')
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError('confidence out of range')
        if self.mapped_record_id is not None and self.review_state != 'VERIFIED':
            raise ValueError('unverified proposal cannot claim committed record')


def from_bytes(*, content: bytes, source_system: str, source_event_id: str,
               device_id: str, captured_at: str, source_locator: str, mime_type: str,
               privacy_scope: str='PRIVATE_LOCAL', actor_attribution: str='USER',
               ingest_method: str='explicit_import', consent_basis: str='explicit_user_action',
               **kwargs: Any) -> CaptureEnvelope:
    """构造幂等采集元数据；不写文件、SQLite、网络或原始内容。"""
    if not isinstance(content,bytes) or not content:
        raise ValueError('non-empty bytes required')
    event_key = sha256(f'{source_system}\0{source_event_id}\0{kwargs.get("source_version") or ""}'.encode()).hexdigest()
    return CaptureEnvelope(
        capture_id='cap_'+event_key[:28], source_system=source_system,
        source_event_id=source_event_id, device_id=device_id,
        captured_at=captured_at, source_locator=source_locator,
        mime_type=mime_type, sha256_hex=sha256(content).hexdigest(),
        size_bytes=len(content), privacy_scope=privacy_scope,
        actor_attribution=actor_attribution, ingest_method=ingest_method,
        consent_basis=consent_basis, **kwargs)


def safe_manifest(envelope: CaptureEnvelope, blocks: list[ContentBlock],
                  proposals: list[DomainProposal]) -> dict[str, Any]:
    """仅元数据的可序列化清单；校验引用完整性，无源文件内容。"""
    if len({b.block_id for b in blocks}) != len(blocks):
        raise ValueError('duplicate block IDs')
    block_ids = {b.block_id for b in blocks}
    if any(b.capture_id != envelope.capture_id for b in blocks):
        raise ValueError('cross-envelope block not allowed')
    if any(any(e not in block_ids for e in p.evidence_block_ids) for p in proposals):
        raise ValueError('proposal with missing evidence')
    return {'capture': asdict(envelope), 'blocks': [asdict(b) for b in blocks],
            'proposals': [asdict(p) for p in proposals]}


def to_json(manifest: dict[str,Any]) -> str:
    return json.dumps(manifest,ensure_ascii=False,sort_keys=True,indent=2)
