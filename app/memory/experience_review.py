"""Personal claims and practice observations. Neither implies an ability assessment."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path

from app.core.record_origin import example_source
from app.core.value_codec import sha256_json
from app.memory.workspace_records import append_entry, entries

STRENGTHS = {
    "共情力": "03",
    "学习力": "06",
    "目标力": "09",
    "交往力": "12",
    "分析力": "15",
    "驱动力": "18",
    "创新力": "21",
    "引领力": "25",
    "行动力": "29",
}
TRIALS = ("日常记录", "A · 自主拆解与设计", "B · 按既定方案执行")
KIND = "experience"
INITIATION = ("", "自然而然就做了", "有意识地练习", "按要求完成")
# Practice suggestions only. These are not occupational fit scores.
PRACTICE = {
    "共情力": "用户访谈中复述对方的感受，请对方核对理解是否准确。",
    "学习力": "自学一项新工具，交给同伴照着你的说明独立复现。",
    "目标力": "为一个跨周项目拆出验收目标，复盘按期达成的比例。",
    "交往力": "在新团队建立合作关系，记录是否出现第二次主动合作。",
    "分析力": "独立排查一个项目的返工原因，用下一轮数据验证判断。",
    "驱动力": "自选一项无人催促的难题，连续一周记录推进和受阻情况。",
    "创新力": "为同一需求设计两种原型，邀请实际使用者试用并记录反馈。",
    "引领力": "主持一次有分歧的项目讨论，回访分工是否清晰并落实。",
    "行动力": "把一个积压想法做成可试用的初版，记录完成时间和返工。",
}


def _candidate(proposal):
    if not isinstance(proposal, dict) or proposal.get("target_entity_type") not in (
        "event",
        "experience",
    ):
        return
    pid = proposal.get("proposal_id")
    f = proposal.get("proposed_fields")
    if not isinstance(f, dict) or not isinstance(pid, str) or not pid.strip():
        return
    ref = str(f.get("source_ref") or "")
    if (
        not ref.startswith(("growthmentor-form://growth.", "chatgpt-export://conversation/"))
        or f.get("actor_attribution") != "USER"
        or proposal.get("source_role", "user") != "user"
        or proposal.get("review_state") != "PROPOSED"
        or example_source(ref, f.get("session_id"), f.get("trust_class"), pid)
        or f.get("provenance_class") not in (None, "user_self_report")
    ):
        return
    text = str(f.get("evidence_quote") or f.get("description") or f.get("title") or "").strip()
    if text:
        return dict(
            entry_id="import:" + pid, source_ref=ref, quote=text, source_hash=sha256_json(proposal)
        )


def pending(data_dir, path, *, issues=None):
    """Group versions for explicit review. Broken lines must not hide unrelated candidates."""
    storage = Path(data_dir) / "storage"
    completed = {r["entry_id"]: r for r in entries(path, [KIND], include_inactive=True)}
    from app.ingestion.device_sync import incoming

    versions = {}
    for item in incoming(path):
        versions.setdefault(item["entry_id"], {}).setdefault(item["source_hash"], item)
    files = [
        storage / "registry/domain_proposals.jsonl",
        *sorted((storage / "normalized/batches").glob("*/domain_proposals.jsonl")),
    ]
    for source in files:
        if not source.is_file():
            continue
        bad = 0
        try:
            with source.open("rb") as stream:
                for raw in stream:
                    if not raw.strip():
                        continue
                    try:
                        obj = json.loads(raw.decode("utf-8-sig"))
                        if not isinstance(obj, dict):
                            raise ValueError()
                        candidate = _candidate(obj)
                    except (ValueError, TypeError, RecursionError):
                        bad += 1
                        continue
                    if candidate:
                        versions.setdefault(candidate["entry_id"], {})[candidate["source_hash"]] = (
                            candidate
                        )
        except OSError:
            if issues is not None:
                issues.append(f"{source.parent.name} 读取失败")
        if bad and issues is not None:
            issues.append(f"{source.parent.name} 有 {bad} 行格式异常，已保留原件")
    result = []
    for key, group in versions.items():
        saved = completed.get(key)
        if saved and saved["state"] != "active":
            continue
        original = saved["fields"] if saved else {}
        known = set(original.get("reviewed_hashes", []))
        if original.get("source_hash"):
            known.add(original["source_hash"])
        unseen = set(group) - known
        if not unseen:
            continue
        for digest, candidate in group.items():
            if digest not in unseen:
                continue
            if len(group) > 1 or saved:
                candidate.update(
                    reviewed_hashes=sorted(known | set(group)),
                    revision=saved["revision"] if saved else 0,
                    existing=original.get("title", ""),
                )
            result.append(candidate)
    return result


def history_candidates(rows, path):
    used = {r["entry_id"] for r in entries(path, [KIND], include_inactive=True)}
    for row in rows:
        source = row.get("source_ref")
        if (
            not source
            or row.get("lane") != "life"
            or row.get("is_chat_message")
            or example_source(source)
        ):
            continue
        key = "history:" + source
        if key in used:
            continue
        used.add(key)
        yield dict(
            entry_id=key,
            source_ref=source,
            quote=row["title"],
            source_hash=sha256_json(row),
            date_hint=row.get("date_label", ""),
            history=True,
        )


def commit_review(data_dir, path, values, proposal, *, reject=False, history_rows=()):
    """Check for import edits between selecting a version and clicking Save."""
    current = (
        history_candidates(history_rows, path)
        if proposal.get("history")
        else pending(data_dir, path)
    )
    if proposal not in current:
        raise ValueError("候选版本已变化。请刷新待审核列表，重新核对来源。")
    return decide(path, values, proposal, reject=reject)


def decide(path, values, proposal=None, *, reject=False, previous=None):
    if reject and not proposal:
        raise ValueError("请选择待审核来源。")
    if previous and (proposal or previous["kind"] != KIND):
        raise ValueError("不能更换原始来源。")
    source = proposal or (previous or {}).get("fields", {})
    fields = {
        k: source[k]
        for k in ("source_ref", "quote", "source_hash", "reviewed_hashes")
        if k in source
    }
    key = (proposal or previous or {}).get("entry_id")
    revision = (proposal or previous or {}).get("revision", 0)
    if reject:
        if revision:
            old = next(
                (
                    r
                    for r in entries(path, [KIND])
                    if r["entry_id"] == key and r["revision"] == revision
                ),
                None,
            )
            if not old:
                raise ValueError("原记录已经更新，请刷新后重新审核。")
            retained = dict(old["fields"], reviewed_hashes=fields["reviewed_hashes"])
            return append_entry(path, KIND, retained, entry_id=key, revision=revision)
        return append_entry(path, KIND, fields, entry_id=key, state="rejected")
    for k in (
        "title",
        "action",
        "result",
        "context",
        "occurred_at",
        "strength",
        "trial",
        "next_day",
        "evidence",
        "project_id",
        "item_id",
        "evidence_ref",
        "initiation",
    ):
        fields[k] = str(values.get(k) or "").strip()
    if fields["item_id"]:
        from app.memory.project_items import ITEMS

        item = next(
            (
                r
                for r in entries(path, ITEMS, project_id=fields["project_id"])
                if r["entry_id"] == fields["item_id"]
            ),
            None,
        )
        if not fields["project_id"] or not item:
            raise ValueError("项目事项已撤回或不属于所选项目。")
        fields["item_revision"] = item["revision"]
        fields["item_title"] = item["fields"]["title"]
    if not fields["title"] or len(fields["title"]) > 180:
        raise ValueError("请输入 1 至 180 字的标题。")
    when = fields["occurred_at"]
    if when:
        try:
            day = date.fromisoformat(when)
        except ValueError as exc:
            raise ValueError("请填写实际日期 YYYY-MM-DD，未知时留空。") from exc
        if day > date.today() or day.isoformat() != when:
            raise ValueError("请用 YYYY-MM-DD 填写已经发生的日期。")
    if fields["strength"] and fields["strength"] not in STRENGTHS:
        raise ValueError("未知优势。")
    if fields["trial"] not in ("", *TRIALS) or fields["next_day"] not in ("", "愿意", "不愿意"):
        raise ValueError("请选择有效的实践记录。")
    if fields["initiation"] not in INITIATION:
        raise ValueError("请选择行动方式。")
    if fields["evidence"] not in ("", "支持", "反例"):
        raise ValueError("请选择证据方向。")
    if proposal and not fields["action"]:
        raise ValueError("请确认自己做了什么，不能直接采纳聊天内容。")
    if fields["evidence"] and not all(fields[k] for k in ("strength", "action", "result")):
        raise ValueError("标注证据需要优势、本人行动和实际结果。")
    for k in ("before", "after"):
        value = values.get(k)
        if value is not None and (type(value) is not int or not 1 <= value <= 5):
            raise ValueError("精力评分为 1 至 5 分。")
        fields[k] = value
    if fields["trial"] in TRIALS[1:] and not all(
        fields[k]
        for k in ("strength", "action", "result", "context", "occurred_at", "before", "after")
    ):
        raise ValueError("验证实践请填写实际日期、场景、优势、行动、结果及前后精力。")
    if fields["next_day"] and (not when or day >= date.today()):
        raise ValueError("次日意愿请在实践翌日或之后补记。")
    return append_entry(path, KIND, fields, entry_id=key, revision=revision)


def report(records):
    rows = [r["fields"] for r in records if r["kind"] == KIND and r["state"] == "active"]
    lines = ["依据本人记录 · 优势力课程术语 · 仅作假设，保留反例"]
    for name, lesson in STRENGTHS.items():
        group = [r for r in rows if r["strength"] == name]
        if not group:
            continue
        # Only merge an explicitly shared evidence locator, never a fuzzy title match.
        distinct = {}
        for index, r in enumerate(group):
            locator = r.get("evidence_ref") or r.get("source_ref")
            global_ref = str(locator or "").startswith(
                ("document:", "joplin:", "https://", "http://", "offline:", "chatgpt-export:")
            )
            key = (None if global_ref else r.get("project_id"), locator) if locator else index
            distinct.setdefault(key, []).append(r)
        conflicts = [
            rows
            for rows in distinct.values()
            if len({r["evidence"] for r in rows if r["evidence"]}) > 1
        ]
        disputed = {id(bucket) for bucket in conflicts}
        group = [
            next((r for r in bucket if r["evidence"]), bucket[0])
            for bucket in distinct.values()
            if id(bucket) not in disputed
        ]
        support = [r for r in group if r["evidence"] == "支持"]
        contexts = {r["context"] for r in support if r["context"]}
        counters = [r for r in group if r["evidence"] == "反例"]
        lines.extend(
            [
                "",
                f"{name}  ·  第 {lesson} 课",
                f"支持 {len(support)} 条，涉及 {len(contexts)} 个已填场景。反例 {len(counters)} 条。",
            ]
        )
        if conflicts:
            lines.append(f"同一依据有 {len(conflicts)} 组相反标注，暂不计入。请核对已保存记录。")
        for r in support + counters:
            lines.append(f"  {r['evidence']} · {r['title']}  {r['action']} → {r['result']}")
            ref = r.get("evidence_ref") or r.get("source_ref")
            if ref:
                lines.append("  依据 · " + ref)
        energized = [
            r
            for r in support
            if r.get("after")
            and r.get("before")
            and r["after"] > r["before"]
            and r.get("next_day") == "愿意"
        ]
        if energized:
            lines.append("精力上升且次日愿意继续 · " + "、".join(r["title"] for r in energized))
        else:
            lines.append("尚无同时记录精力上升与次日愿意继续的支持证据。")
        natural = [r for r in support if r.get("initiation") == INITIATION[1]]
        if natural:
            lines.append("自述自然表现 · " + "、".join(r["title"] for r in natural))
        else:
            lines.append("尚未记录自然表现，暂不能区分天赋与后天熟练。")
        repeated = [r for r in energized if r.get("initiation") == INITIATION[1]]
        if (
            len({r["occurred_at"][:7] for r in repeated if r.get("occurred_at")}) >= 2
            and len({r["context"] for r in repeated if r.get("context")}) >= 2
        ):
            lines.append(
                f"值得进一步验证的天赋假设 · {name}。多个月份和场景中同时出现自然表现、正向结果、精力上升和次日意愿。"
            )
        if support:
            lines.append("迁移实践建议 · " + PRACTICE[name])
        dated = sorted(
            (r for r in support + counters if r.get("occurred_at")), key=lambda r: r["occurred_at"]
        )
        months = {}
        for event in dated:
            month = event["occurred_at"][:7]
            months.setdefault(month, []).append(event)
        if months:
            lines.append(
                f"观察跨度 · {dated[0]['occurred_at']} 至 {dated[-1]['occurred_at']}，覆盖 {len(months)} 个有记录的月份"
            )
            for month, observations in months.items():
                positives = sum(r["evidence"] == "支持" for r in observations)
                lines.append(f"  {month} · 支持 {positives}，反例 {len(observations) - positives}")
        projects = {r["project_id"] for r in support if r.get("project_id")}
        if projects:
            lines.append(f"独立支持来源覆盖 {len(projects)} 个项目。无记录的月份保持未知。")
        for trial in TRIALS[1:]:
            observed = [r for r in group if r["trial"] == trial]
            if not observed:
                lines.append(trial + "　暂无记录")
                continue
            change = sum(r["after"] - r["before"] for r in observed) / len(observed)
            willing = sum(r["next_day"] == "愿意" for r in observed)
            answered = sum(bool(r["next_day"]) for r in observed)
            follow = f"次日愿意 {willing}/{answered}" if answered else "次日意愿未填"
            lines.append(f"{trial}　{len(observed)} 次，平均精力变化 {change:+.1f}，{follow}")
    if len(lines) == 1:
        lines.append("尚无已标注的本人记录。先记录一次具体行动，再选择想验证的优势。")
    lines.extend(
        [
            "",
            "下次实践",
            "选同一场景，两种任务各做 45 分钟，轮换顺序。记录结果、返工、前后精力，次日再补意愿。",
        ]
    )
    return "\n".join(lines)
