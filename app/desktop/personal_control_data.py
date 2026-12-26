"""Read-only data aggregation for the original Personal Control dashboard.

This module uses only the existing GrowthMentor SQLite stores and the payload
already produced by the desktop's read-only cognition bridge.  It never creates
tables, writes records, invokes a model, or starts an Agent runtime.
"""
from __future__ import annotations

from app.core.sqlite_utils import connect_sqlite_readonly
import json
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        try:
            return value.model_dump(mode="json")
        except Exception:
            return {}
    if hasattr(value, "__dict__"):
        try:
            return dict(value.__dict__)
        except Exception:
            return {}
    return {}


def _text(value: Any, limit: int = 180) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list, tuple)):
        value = json.dumps(value, ensure_ascii=False)
    text = " ".join(str(value).split())
    return text[:limit] + ("…" if len(text) > limit else "")


def _timestamp(record: dict[str, Any]) -> datetime | None:
    for key in ("created_at", "updated_at", "timestamp", "time", "date", "occurred_at"):
        raw = record.get(key)
        if isinstance(raw, (int, float)):
            try:
                return datetime.fromtimestamp(raw)
            except (OverflowError, OSError, ValueError):
                continue
        if isinstance(raw, str) and raw.strip():
            value = raw.strip().replace("Z", "+00:00")
            try:
                parsed = datetime.fromisoformat(value)
                if parsed.tzinfo is not None:
                    parsed = parsed.astimezone().replace(tzinfo=None)
                return parsed
            except ValueError:
                for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S"):
                    try:
                        return datetime.strptime(raw.strip(), fmt)
                    except ValueError:
                        pass
    return None


def _readonly_rows(db_path: str | Path) -> dict[str, list[dict[str, Any]]]:
    path = Path(db_path)
    result: dict[str, list[dict[str, Any]]] = {
        "goals": [], "proposals": [], "attention": [], "tickets": [], "project_events": []
    }
    if not path.is_file():
        return result
    connection = connect_sqlite_readonly(path, timeout=3, query_only=True)
    try:
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if "explicit_goals_v1" in tables:
            columns = {row[1] for row in connection.execute('PRAGMA table_info("explicit_goals_v1")')}
            selected = [name for name in (
                "id", "project_id", "title", "importance", "state", "created_at", "updated_at"
            ) if name in columns]
            if selected:
                sql = f'SELECT {", ".join(selected)} FROM "explicit_goals_v1"'
                if "state" in columns:
                    sql += " WHERE state='active'"
                if "importance" in columns:
                    sql += " ORDER BY importance DESC"
                else:
                    sql += " ORDER BY rowid DESC"
                result["goals"] = [dict(row) for row in connection.execute(sql).fetchall()]

        if "goal_plan_current_v1" in tables and "explicit_goals_v1" in tables:
            current_columns = {row[1] for row in connection.execute('PRAGMA table_info("goal_plan_current_v1")')}
            goal_columns = {row[1] for row in connection.execute('PRAGMA table_info("explicit_goals_v1")')}
            if {"result_json", "goal_id"}.issubset(current_columns) and "id" in goal_columns:
                join_sql = (
                    "SELECT c.result_json FROM goal_plan_current_v1 c "
                    "JOIN explicit_goals_v1 g ON g.id=c.goal_id"
                )
                if "state" in goal_columns:
                    join_sql += " WHERE g.state='active'"
                join_sql += " ORDER BY " + ("c.sequence DESC" if "sequence" in current_columns else "c.rowid DESC") + " LIMIT 50"
                rows = connection.execute(join_sql).fetchall()
            else:
                rows = []
            for row in rows:
                try:
                    item = json.loads(row[0] or "{}")
                except (TypeError, ValueError):
                    continue
                if isinstance(item, dict):
                    result["proposals"].append(item)

        if "autonomy_attention_v1" in tables:
            columns = {row[1] for row in connection.execute('PRAGMA table_info("autonomy_attention_v1")')}
            fields = [name for name in ("id", "project_id", "kind", "summary", "state", "created_at") if name in columns]
            if fields:
                result["attention"] = [dict(row) for row in connection.execute(
                    f'SELECT {", ".join(fields)} FROM "autonomy_attention_v1" '
                    "WHERE state='open' ORDER BY created_at DESC LIMIT 20"
                ).fetchall()]

        if "tickets" in tables:
            columns = {row[1] for row in connection.execute('PRAGMA table_info("tickets")')}
            fields = [name for name in ("id", "project_id", "capability", "state", "updated_at") if name in columns]
            if fields:
                result["tickets"] = [dict(row) for row in connection.execute(
                    f'SELECT {", ".join(fields)} FROM "tickets" '
                    "WHERE state IN ('ready','running','queued','pending') "
                    "ORDER BY updated_at DESC LIMIT 20"
                ).fetchall()]

        if "project_events_v1" in tables:
            columns = {row[1] for row in connection.execute('PRAGMA table_info("project_events_v1")')}
            fields = [name for name in ("id", "project_id", "state", "changed_signals", "created_at") if name in columns]
            if fields:
                result["project_events"] = [dict(row) for row in connection.execute(
                    f'SELECT {", ".join(fields)} FROM "project_events_v1" '
                    "ORDER BY created_at DESC LIMIT 30"
                ).fetchall()]
    finally:
        connection.close()
    result["proposals"].sort(
        key=lambda item: (int(item.get("score") or 0), int(item.get("importance") or 0)),
        reverse=True,
    )
    return result


def _make_activity(growth: dict[str, Any], db_rows: dict[str, list[dict[str, Any]]], project_names: dict[str, str]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []

    def add(source: str, route: str, title: Any, detail: Any, raw: Any, fallback_date: Any = None):
        title_text = _text(title, 100)
        if not title_text:
            return
        item = _as_dict(raw)
        if fallback_date and not item.get("created_at"):
            item["created_at"] = fallback_date
        stamp = _timestamp(item)
        records.append({
            "source": source,
            "route": route,
            "title": title_text,
            "detail": _text(detail, 150),
            "timestamp": stamp,
            "time_label": stamp.strftime("%H:%M") if stamp else "時間未記錄",
            "date_label": stamp.strftime("%m-%d") if stamp else "",
        })

    for item in db_rows.get("experience", []):
        fields = item["fields"]
        if fields["occurred_at"]:
            add("本人自述", "growth.life_timeline", fields["title"], fields["action"], fields)
    for item in growth.get("personal_reflections", []) or []:
        row = _as_dict(item)
        add("个人反思", "personal_reflections", row.get("title") or row.get("observation") or row.get("lessons_candidate"),
            row.get("what_worked") or row.get("next_actions") or row.get("reflection_type"), row)
    for item in growth.get("personal_errors", []) or []:
        row = _as_dict(item)
        add("个人错题", "personal_errors", row.get("title") or row.get("error_description"),
            row.get("root_cause_hypothesis") or row.get("status"), row)

    growth_session = _as_dict(growth.get("growth"))
    adaptive = _as_dict(growth_session.get("adaptive"))
    for item in adaptive.get("notes", []) or []:
        row = _as_dict(item)
        add("成长笔记", "growth_overview", row.get("title") or row.get("content") or row.get("note") or row.get("text"),
            row.get("summary") or row.get("category"), row)

    for item in db_rows.get("project_events", []):
        row = _as_dict(item)
        project_id = str(row.get("project_id") or "")
        add("项目事件", "project_timeline",
            project_names.get(project_id, project_id or "项目事件"),
            row.get("changed_signals") or row.get("state"), row)

    records.sort(key=lambda item: item["timestamp"] or datetime.min, reverse=True)
    return records[:40]


def _build_focus(db_rows: dict[str, list[dict[str, Any]]], project_names: dict[str, str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for row in db_rows.get("attention", []):
        project_id = str(row.get("project_id") or "")
        items.append({
            "title": _text(row.get("summary") or row.get("kind") or "待处理事项", 90),
            "detail": project_names.get(project_id, project_id),
            "state": "需要处理",
            "route": "work",
            "kind": "attention",
        })
    for row in db_rows.get("tickets", []):
        project_id = str(row.get("project_id") or "")
        items.append({
            "title": _text(row.get("capability") or row.get("id") or "已登记工单", 90),
            "detail": f"{project_names.get(project_id, project_id)} · {row.get('state', '状态未知')}",
            "state": str(row.get("state") or "待处理"),
            "route": "work",
            "kind": "ticket",
        })
    for row in db_rows.get("proposals", []):
        if row.get("execution_allowed") is True:
            # The current planner explicitly emits proposals_only.  This guard
            # prevents a candidate suggestion from being rendered as a task.
            continue
        title = row.get("suggestion") or row.get("goal_title")
        if not title:
            continue
        items.append({
            "title": _text(title, 90),
            "detail": _text(row.get("goal_title") or row.get("project_id") or "候选行动", 90),
            "state": _text(row.get("level") or "候选建议", 24),
            "route": "long_term_goals",
            "kind": "proposal",
        })
    # Preserve source priority: unresolved attention, authorized work, then proposals.
    return items[:3]


def _build_insight(growth: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    cognition = _as_dict(growth.get("cognition"))
    report = _as_dict(cognition.get("report"))
    candidates = report.get("candidates") if isinstance(report.get("candidates"), list) else []
    if candidates:
        first = _as_dict(candidates[0])
        text = first.get("interpretation") or first.get("name") or first.get("summary")
        supports = first.get("supports") if isinstance(first.get("supports"), list) else []
        return {"text": _text(text, 260), "source": "已保存的跨经历分析候选", "evidence_count": len(supports)}
    for item in growth.get("personal_reflections", []) or []:
        row = _as_dict(item)
        lesson = row.get("lessons_candidate") or row.get("why_hypothesis")
        if lesson:
            refs = row.get("evidence_refs") or row.get("trigger_refs") or []
            return {"text": _text(lesson, 260), "source": "最近一条已保存的个人反思", "evidence_count": len(refs) if isinstance(refs, list) else 0}
    if records:
        return {"text": "已有真实记录。继续补充实践结果和证据后，可以进行跨经历比较；当前不把记录数量直接解释为能力提升。", "source": "本地记录状态", "evidence_count": len(records)}
    return {"text": "尚无可展示的已保存洞察。可以向 AI 助手提出问题；模型建议不会自动变成个人事实。", "source": "等待真实记录", "evidence_count": 0}


def build_personal_control_payload(
    growth_payload: dict[str, Any] | None,
    db_path: str | Path,
    project_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    growth = _as_dict(growth_payload)
    from app.memory.workspace_records import entries
    db_rows = _readonly_rows(db_path)
    db_rows["experience"] = entries(db_path, ["experience"])
    projects = (project_snapshot or {}).get("projects", []) if isinstance(project_snapshot, dict) else []
    project_names = {str(item.get("id")): str(item.get("name")) for item in projects if isinstance(item, dict)}
    activity = _make_activity(growth, db_rows, project_names)
    focus = _build_focus(db_rows, project_names)
    insight = _build_insight(growth, activity)

    today = date.today()
    start = today - timedelta(days=29)
    daily = Counter()
    for record in activity:
        stamp = record.get("timestamp")
        if stamp and start <= stamp.date() <= today:
            daily[stamp.date()] += 1
    trend = [{"date": (start + timedelta(days=i)).isoformat(), "count": daily[start + timedelta(days=i)]}
             for i in range(30)]
    observed_days = sum(1 for item in trend if item["count"] > 0)

    growth_session = _as_dict(growth.get("growth"))
    adaptive = _as_dict(growth_session.get("adaptive"))
    adaptive_state = _as_dict(adaptive.get("state"))
    task = _as_dict(adaptive_state.get("task"))
    goal = _text(task.get("goal"), 160)

    return {
        "goals": db_rows["goals"][:3],
        "focus": focus,
        "recent": activity[:4],
        "trend": trend if observed_days >= 2 else [],
        "trend_record_count": sum(daily.values()),
        "insight": insight,
        "growth_goal": goal,
        "growth_notes_count": len(adaptive.get("notes", []) or []),
        "experience_count": int((_as_dict(growth.get("cognition"))).get("experiences") or 0) + len(db_rows["experience"]),
        "project_count": len(projects),
        "project_available_count": sum(1 for item in projects if item.get("exists")),
        "data_status": "已读取现有本地记录；只读聚合，不写入数据库。",
        "source_errors": [
            str(growth.get(key)) for key in ("feedback_read_error", "growth_read_error", "cognition_read_error")
            if growth.get(key)
        ],
    }
