"""Read-only, provenance-aware GrowthMentor conversation trajectory projection.

Does not turn assistant claims or chat timestamps into verified real-world events.
Never modifies a database. Old and new sources merge idempotently by source IDs.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
import hashlib
import json

DATA_REL = Path('data/storage/chat_history/trajectory_events.jsonl')
V13_PROPOSALS = Path('data/storage/registry/domain_proposals.jsonl')
V13_BATCHES = Path('data/storage/normalized/batches')
MAX_LINES = 150000
MAX_BYTES = 256 * 1024 * 1024
MAX_EVIDENCE_CHARS = 3000

PROJECT_WORDS = (
    ('growthmentor', 'GrowthMentor'), ('scholarrsi', 'ScholarRSI'),
    ('personal_growth', '成长与职业'),
)


def safe_str(obj: Any, limit: int = 2000) -> str:
    return str(obj or '').strip()[:limit]


def valid_time(value: Any) -> str:
    s = safe_str(value, 40)
    if len(s) < 10 or not s[:4].isdigit() or s[4] != '-' or not s[5:7].isdigit() or s[7] != '-' or not s[8:10].isdigit():
        return ''
    return s


def _records(path: Path, *, max_lines: int = MAX_LINES):
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        return
    with path.open('r', encoding='utf-8-sig') as f:
        for i, line in enumerate(f):
            if i >= max_lines:
                break
            try:
                data = json.loads(line)
                if isinstance(data, dict):
                    yield data
            except (ValueError, TypeError):
                continue


def _project_labels(root: Path) -> dict[str, str]:
    """Resolve practice projects once per load, without opening any project paths."""
    from app.core.paths import get_config_dir
    from app.superagent.registry import load_projects

    try:
        projects = load_projects(get_config_dir(root=root) / "superagent_projects.json")
    except (OSError, ValueError):
        projects = []
    labels = {p["id"].casefold(): p["name"] for p in projects}
    # Keep the historical short names used by the existing timeline.
    labels.update(PROJECT_WORDS)
    return labels


def _extract_text(obj: Any) -> str:
    if isinstance(obj, str):
        return obj[:MAX_EVIDENCE_CHARS]
    if isinstance(obj, dict):
        if 'parts' in obj and isinstance(obj['parts'], list):
            return '\n'.join(_extract_text(x) for x in obj['parts'])[:MAX_EVIDENCE_CHARS]
        for k in ('text', 'content', 'value'):
            if k in obj:
                return _extract_text(obj[k])
    if isinstance(obj, list):
        return '\n'.join(_extract_text(x) for x in obj)[:MAX_EVIDENCE_CHARS]
    return ''


def _from_v13_proposal(obj: dict, labels: dict[str, str] | None = None) -> dict | None:
    f = obj.get('proposed_fields') or {}
    if not isinstance(f, dict):
        return None
    origin = safe_str(f.get('origin'))
    # Accept only ChatGPT export or previously curated user-chat records.
    if not (origin in {'current_conversation_visible_excerpt', 'chatgpt_export', 'chat_history_export'} or
            'chatgpt' in safe_str(f.get('source_ref')).casefold()):
        return None
    record_at = valid_time(f.get('message_created_at') or f.get('form_submitted_at') or f.get('timeline_at'))
    title = safe_str(f.get('title') or f.get('evidence_quote'), 140)
    if not record_at or not title:
        return None
    source_key = safe_str(f.get('source_message_key') or f.get('source_ref') or obj.get('proposal_id'))
    proj = safe_str(f.get('project_id')) or 'growthmentor'
    if labels is None:
        labels = dict(PROJECT_WORDS)
    label = safe_str(f.get("project_label")) or labels.get(proj.casefold(), proj)
    return {
        'event_id': 'chatmsg:'+source_key if f.get('source_message_key') else 'proposal:'+safe_str(obj.get('proposal_id')),
        'chat_recorded_at': record_at, 'time_precision': 'second' if len(record_at)>10 else 'day',
        'occurred_at': valid_time(f.get('event_occurred_at')) or None,
        'project_id': proj, 'project_label': label,
        'title': title, 'category': safe_str(f.get('event_category') or obj.get('target_entity_type') or 'chat_event'),
        'evidence': safe_str(f.get('evidence_quote'), MAX_EVIDENCE_CHARS), 'source_role':'user',
        'source_kind': 'user_message_excerpt', 'source_ref': safe_str(f.get('source_ref') or 'v13-proposal://'+source_key),
        'confidence_class': 'candidate_from_v13_registry', 'completeness':'partial',
        'fact_status':safe_str(obj.get('review_state') or 'PROPOSED'),
    }


def _from_export_message(obj: dict) -> dict | None:
    role = safe_str(obj.get('role')).lower()
    if role not in ('user', 'assistant', 'system', 'tool'):
        return None
    at = valid_time(obj.get('message_created_at'))
    if not at:
        return None
    cid = safe_str(obj.get('conversation_id'))
    mid = safe_str(obj.get('message_id'))
    if not cid or not mid:
        return None
    content = _extract_text(obj.get('content'))
    if not content.strip():
        return None
    label = safe_str(obj.get('conversation_title'), 120) or '未命名对话'
    # Do not infer domain projects based on model-generated text.
    return {
        'event_id': 'export:'+cid+':'+mid,
        'chat_recorded_at':at, 'time_precision':'second' if len(at)>10 else 'day', 'occurred_at':None,
        'project_id':'chatgpt_history', 'project_label':'全部 ChatGPT 历史',
        'title': label+' · '+('我的消息' if role=='user' else 'AI 回复' if role=='assistant' else role),
        'category':'chat_turn', 'evidence':content, 'source_role':role,
        'source_kind':'exported_chat_message', 'source_ref':'chatgpt-export://'+cid+'/'+mid,
        'confidence_class':'raw_message_not_verified_activity', 'completeness':'imported_source',
        'fact_status':'MESSAGE_ONLY_NOT_REAL_WORLD_EVENT',
    }


def load_trajectory(root: Path, max_events: int = 20000) -> tuple[list[dict], dict]:
    """Load local projection + V1.3 proposals + imported full chat turns, without writes."""
    root = Path(root)
    by_id = {}
    source_stats = {'seed':0, 'proposals':0, 'exported_messages':0, 'errors':[], 'source_coverage':'PARTIAL_CONTEXT'}
    labels = _project_labels(root)
    curated = root / DATA_REL
    for rec in _records(curated) or ():
        if not valid_time(rec.get('chat_recorded_at')) or not rec.get('event_id'):
            continue
        by_id[rec['event_id']] = rec
        if safe_str(rec.get("project_id")) and safe_str(rec.get("project_label")):
            labels.setdefault(safe_str(rec["project_id"]).casefold(), safe_str(rec["project_label"]))
        source_stats['seed'] += 1
    prop = root / V13_PROPOSALS
    try:
        for obj in _records(prop) or ():
            rec = _from_v13_proposal(obj, labels)
            if rec:
                by_id[rec['event_id']] = rec  # More direct original source replaces curated seed.
                source_stats['proposals'] += 1
    except (OSError, PermissionError) as exc:
        source_stats['errors'].append('proposal: '+type(exc).__name__)
    batches = root / V13_BATCHES
    if batches.is_dir():
        try:
            for path in sorted(batches.glob('*/raw_messages.jsonl'))[:300]:
                for obj in _records(path) or ():
                    rec = _from_export_message(obj)
                    if rec:
                        by_id[rec['event_id']] = rec
                        source_stats['exported_messages'] += 1
                        if len(by_id) >= max_events:
                            break
                if len(by_id) >= max_events:
                    break
        except (OSError, PermissionError) as exc:
            source_stats['errors'].append('batches: '+type(exc).__name__)
    values = sorted(by_id.values(), key=lambda e:(safe_str(e.get('chat_recorded_at')),safe_str(e.get('event_id'))), reverse=True)
    if len(values) > max_events:
        values = values[:max_events]
        source_stats['truncated'] = True
    else:
        source_stats['truncated'] = False
    source_stats['event_count'] = len(values)
    source_stats['source_coverage'] = ('IMPORTED_EXPORT_AND_PARTIAL_CONTEXT' if source_stats['exported_messages']
                                       else 'PARTIAL_CONTEXT_NO_FULL_EXPORT')
    return values, source_stats


__all__ = ['load_trajectory', 'valid_time', '_from_v13_proposal', '_from_export_message']
