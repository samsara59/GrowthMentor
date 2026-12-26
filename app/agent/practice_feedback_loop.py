"""P1.5 / milestone 2.3: user-confirmed practice-to-decision-to-outcome loop.

Existing tables only: original PracticeStore + confirmed GrowthMemoryStore notes.
No model calls, no independent verification of self-reported scores, no new tables.
A *decision* is registered before its follow-up practice is completed;
results are reconstructed from current source records, not inferred from LLM text.
"""
from __future__ import annotations
from app.core.sqlite_utils import temporary_snapshot
from app.core.paths import get_data_dir

import argparse
import json
from contextlib import contextmanager
from pathlib import Path

from app.agent.experience_learning import completed_cards, make_card, _session_id

DECISION_PREFIX = "GM23_DECISION|"
RESULT_PREFIX = "GM23_RESULT|"
METRICS = ("engagement", "willingness")
PREDICTIONS = ("A", "B", "uncertain")
MIN_DIFF = 0.75  # Descriptive threshold, not statistical significance.


def _check_id(pid: int) -> int:
    if type(pid) is not int or pid <= 0:
        raise ValueError("实践 ID 必须为正整数")
    return pid


def _check_text(value: str, *, minimum: int = 10, maximum: int = 180) -> str:
    if not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum:
        raise ValueError(f"说明必须在 {minimum}–{maximum} 字符之间")
    return value.strip()


def _note_json(prefix: str, payload: dict) -> str:
    value = prefix + json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if len(value) > 500:
        raise ValueError("记录超过原 GrowthMemoryStore 的 500 字符上限")
    return value


def _decode_notes(memory, sid: str) -> tuple[list[dict], list[dict]]:
    # Original notes have a max limit of 50. Never silently claim to see older notes.
    notes = memory.list_notes(sid, limit=50)
    decisions, results = [], []
    for note in notes:
        if note.get("category") != "experiment":
            continue
        value = note.get("content", "")
        for prefix, output in ((DECISION_PREFIX, decisions), (RESULT_PREFIX, results)):
            if not isinstance(value, str) or not value.startswith(prefix):
                continue
            try:
                payload = json.loads(value[len(prefix):])
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(payload, dict):
                output.append({"note_id": note["note_id"], **payload})
    return decisions, results


def _complete_card(sid: str, store, pid: int) -> dict:
    plan = store.get_plan(sid, _check_id(pid))
    card = make_card(sid, plan, store.list_logs(sid, pid))
    if card is None:
        raise ValueError(f"实践 #{pid} 未完成、A/B 记录不足或方向错误；不能作为真实经验证据")
    return card


def _same_options(a: dict, b: dict) -> bool:
    for arm in ("A", "B"):
        if a["options"][arm].strip() != b["options"][arm].strip():
            return False
    return True


def _winner(gap: float) -> str:
    if gap >= MIN_DIFF:
        return "A"
    if gap <= -MIN_DIFF:
        return "B"
    return "uncertain"


def _gap(card: dict, metric: str) -> float:
    if metric not in METRICS:
        raise ValueError("metric 只能是 engagement 或 willingness")
    return round(card["scores"]["A"][f"{metric}_mean"] - card["scores"]["B"][f"{metric}_mean"], 2)


def preview(sid: str, source_id: int, store, metric: str = "engagement") -> dict:
    """Suggest where to gather information; never claim an optimal career choice."""
    sid = _session_id(sid)
    card = _complete_card(sid, store, source_id)
    gap = _gap(card, metric)
    other = next(x for x in METRICS if x != metric)
    other_gap = _gap(card, other)
    direction = _winner(gap)
    if direction == "uncertain":
        goal = "当前指标差异不清晰；优先减少任务难度、熟悉度和时间差异"
    elif _winner(other_gap) not in (direction, "uncertain"):
        goal = "两项指标方向冲突；优先查明短期投入感与继续意愿为何不一致"
    else:
        goal = f"记录暂时倾向 {direction}；下次检查这种差异能否在可比任务中重复"
    return {
        "stage": "2.3_preview", "source_id": card["source_id"],
        "source_plan_id": card["plan_id"],
        "source_fingerprint": card["fingerprint"],
        "source_verification": "user_self_report_only", "metrics": card["scores"],
        "metric": metric, "observed_gap_A_minus_B": gap,
        "second_metric_gap_A_minus_B": other_gap,
        "descriptive_direction": direction, "information_goal": goal,
        "next_practice": "在原 GUI 中使用相同的方向 A/B 新建并由你确认一项后续实践；"
                         "保持任务时长接近，采用 A→B→B→A 或 B→A→A→B；"
                         "记录交付物、疲劳、熟悉度及每次自述评分；不要将计划当作执行事实。",
        "limitations": "两次每组只是最低日志要求，主观评分差值不等于能力或因果影响；后续应核验交付物。",
    }


def status(sid: str, store, memory) -> dict:
    sid = _session_id(sid)
    plans = store.list_plans(sid, limit=50)
    cards = completed_cards(sid, store)
    decisions, results = _decode_notes(memory, sid)
    closed = {x.get("d") for x in results}
    return {
        "session_id": sid,
        "eligible_completed_cards": len(cards),
        "completed_sources": [{"plan_id": c["plan_id"], "options": c["options"],
                               "pattern": c["pattern"], "source_id": c["source_id"]} for c in cards],
        "unfinished_plans": [{"plan_id": p["plan_id"], "status": p["status"],
                              "options": {"A": p["protocol"].get("option_a"),
                                          "B": p["protocol"].get("option_b")}}
                             for p in plans if p["status"] in ("proposed", "active")],
        "registered_decisions": [{"note_id": d["note_id"], "source": d.get("s"),
                                  "followup": d.get("t"), "prediction": d.get("p"),
                                  "closed": d["note_id"] in closed} for d in decisions],
        "message": ("尚无合格完成的实践；不能生成真实经验结论。请先通过已有实践 GUI 完成实际 A/B 记录。"
                    if not cards else "可使用 preview 查看经验，再关联一项真实后续实践。"),
        "scope": "最近 50 条原始方案和最近 50 条原始成长笔记；更早记录未纳入此视图。",
    }


def register(sid: str, source_id: int, followup_id: int, metric: str, prediction: str,
             reason: str, store, memory, *, confirmed: bool = False,
             expected_source_fingerprint: str | None = None) -> dict:
    sid = _session_id(sid)
    if not confirmed:
        raise PermissionError("记录下一项决策必须由用户明确添加 --confirm")
    reason = _check_text(reason)
    if metric not in METRICS or prediction not in PREDICTIONS:
        raise ValueError("metric 或 prediction 不在支持的枚举中")
    src = _complete_card(sid, store, source_id)
    if expected_source_fingerprint and src["fingerprint"] != expected_source_fingerprint:
        raise RuntimeError("基线实践在预览后发生变化；请重新预览，禁止基于旧结果登记决策")
    p = store.get_plan(sid, _check_id(followup_id))
    if followup_id <= source_id:
        raise ValueError("后续实践 ID 必须晚于基线实践")
    if p["status"] != "active":
        raise ValueError("仅允许关联已经由用户确认、尚未完成的 active 后续实践")
    follow = {"options": {"A": p["protocol"].get("option_a", ""),
                          "B": p["protocol"].get("option_b", "")}}
    if not _same_options(src, follow):
        raise ValueError("后续实践的 A/B 方向与基线不一致；禁止错误关联")
    decisions, _ = _decode_notes(memory, sid)
    if any(d.get("t") == followup_id for d in decisions):
        raise ValueError("该后续实践已有关联决策；禁止重复登记")
    receipt = {"v": 1, "s": source_id, "t": followup_id, "m": metric,
               "p": prediction, "h": src["fingerprint"], "r": reason}
    content = _note_json(DECISION_PREFIX, receipt)
    note_id = memory.add_note(sid, "experiment", content)
    return {"status": "registered_before_outcome", "decision_note_id": note_id,
            "source_plan_id": source_id, "followup_plan_id": followup_id,
            "prediction": prediction, "human_confirmed": True,
            "note": "仅记录事前假设，没有声称下一次实践已经完成。"}


def evaluate(sid: str, decision_note_id: int, store, memory) -> dict:
    sid = _session_id(sid)
    decisions, results = _decode_notes(memory, sid)
    matches = [x for x in decisions if x["note_id"] == _check_id(decision_note_id)]
    if len(matches) != 1:
        raise ValueError("找不到最近 50 条确认笔记中的决策；不可自行推断历史记录")
    d = matches[0]
    if d.get("v") != 1 or d.get("m") not in METRICS or d.get("p") not in PREDICTIONS:
        raise ValueError("决策记录协议无法验证")
    source = _complete_card(sid, store, d["s"])
    if source["fingerprint"] != d.get("h"):
        raise RuntimeError("原基线实践日志或方案已发生变化；禁止生成未经核实的比较")
    p = store.get_plan(sid, d["t"])
    if p["status"] != "completed":
        return {"status": "awaiting_real_outcome", "decision_note_id": decision_note_id,
                "followup_plan_id": d["t"], "followup_status": p["status"],
                "note": "没有完成的后续实践，不生成结果或学习经验。"}
    target = _complete_card(sid, store, d["t"])
    if not _same_options(source, target):
        raise RuntimeError("基线与后续实践的方向发生变化，禁止直接比较")
    before = _gap(source, d["m"])
    after = _gap(target, d["m"])
    arm_means = {arm: {"before": source["scores"][arm][f"{d['m']}_mean"],
                        "after": target["scores"][arm][f"{d['m']}_mean"]} for arm in ("A", "B")}
    predicted = d["p"]
    observed = _winner(after)
    closed = next((x for x in results if x.get("d") == decision_note_id), None)
    if closed and closed.get("f") != target["fingerprint"][:16]:
        raise RuntimeError("后续实践在确认结果后发生变化；已保存的闭环结果失效，需重新复核")
    return {
        "status": "evaluated_self_report_only", "decision_note_id": decision_note_id,
        "source_plan_id": d["s"], "followup_plan_id": d["t"],
        "metric": d["m"], "predicted_direction": predicted,
        "baseline_gap_A_minus_B": before,
        "followup_gap_A_minus_B": after,
        "change_in_gap": round(after - before, 2),
        "observed_direction": observed,
        "descriptively_consistent": observed == predicted,
        "arm_means": arm_means,
        "samples": {"baseline": {a: source["scores"][a]["n"] for a in ("A", "B")},
                    "followup": {a: target["scores"][a]["n"] for a in ("A", "B")}},
        "source_fingerprint": source["fingerprint"],
        "followup_fingerprint": target["fingerprint"],
        "closure_note_id": closed["note_id"] if closed else None,
        "limitations": "用户自述的两轮描述性对照；任务可能变化，不能证明模型建议造成改善、统计显著性、能力或长期优势。",
    }


def close(sid: str, decision_note_id: int, reflection: str, store, memory,
          *, confirmed: bool = False,
          expected_source_fingerprint: str | None = None,
          expected_followup_fingerprint: str | None = None) -> dict:
    sid = _session_id(sid)
    if not confirmed:
        raise PermissionError("回写经验必须由用户明确添加 --confirm")
    reflection = _check_text(reflection)
    report = evaluate(sid, decision_note_id, store, memory)
    if report["status"] != "evaluated_self_report_only":
        raise ValueError("后续实践尚未完成，不允许写入学习结果")
    if expected_source_fingerprint and report["source_fingerprint"] != expected_source_fingerprint:
        raise RuntimeError("基线实践在评估后发生变化；请重新评估，禁止确认旧结果")
    if expected_followup_fingerprint and report["followup_fingerprint"] != expected_followup_fingerprint:
        raise RuntimeError("后续实践在评估后发生变化；请重新评估，禁止确认旧结果")
    if report["closure_note_id"] is not None:
        raise ValueError("该决策的后续结果已确认；禁止重复写入")
    receipt = {"v": 1, "d": decision_note_id, "s": report["source_plan_id"],
               "t": report["followup_plan_id"], "m": report["metric"],
               "before": report["baseline_gap_A_minus_B"],
               "after": report["followup_gap_A_minus_B"],
               "p": report["predicted_direction"], "o": report["observed_direction"],
               "f": report["followup_fingerprint"][:16], "r": reflection,
               "scope": "user_self_report_only"}
    content = _note_json(RESULT_PREFIX, receipt)
    new_id = memory.add_note(sid, "experiment", content)
    return {"status": "human_confirmed_outcome_saved", "result_note_id": new_id,
            "source_decision_note_id": decision_note_id,
            "note": "已存入原 confirmed growth notes；仍属于用户自述，不是客观因果证据。"}


@contextmanager
def _read_snapshot(db_path: Path):
    """Use backup API rather than constructing read-capable stores on live SQLite.

    Original store constructors issue CREATE TABLE/INDEX; on Windows close all SQLite
    connections explicitly before removing temporary snapshot.
    """
    if not db_path.is_file():
        raise FileNotFoundError(f"找不到原用户数据库：{db_path}")
    with temporary_snapshot(db_path, prefix="gm23_read_", filename="copy.db") as snapshot:
        yield snapshot


def main() -> None:
    p = argparse.ArgumentParser(description="GrowthMentor 阶段2.3：真实实践-决策-结果反馈闭环")
    p.add_argument("command", choices=("status", "preview", "register", "evaluate", "close"))
    p.add_argument("--session", required=True, help="已有成长会话ID")
    p.add_argument("--source", type=int, help="基线：已经完成的实践 ID")
    p.add_argument("--followup", type=int, help="后续：已确认 active 的实践 ID")
    p.add_argument("--metric", choices=METRICS, default="engagement")
    p.add_argument("--prediction", choices=PREDICTIONS)
    p.add_argument("--reason", help="你为什么选择后续方向（真实确认）")
    p.add_argument("--decision-id", type=int, help="原成长笔记的决策 ID")
    p.add_argument("--reflection", help="对后续结果的个人复盘（不是模型自动判断）")
    p.add_argument("--confirm", action="store_true", help="仅此参数允许在原 GrowthMemoryStore 写入确认笔记")
    args = p.parse_args()
    sid = _session_id(args.session)
    from app.desktop.data import ROOT
    from app.memory.practice_store import PracticeStore
    from app.memory.growth_store import GrowthMemoryStore
    db_path = get_data_dir(root=ROOT) / "user_memory.db"
    if args.command in ("register", "close") and not args.confirm:
        p.error("任何确认笔记写入都必须显式提供 --confirm")
    if args.command == "register" and (args.source is None or args.followup is None or
                                        args.prediction is None or args.reason is None):
        p.error("register 需要 --source --followup --prediction --reason --confirm")
    if args.command == "close" and (args.decision_id is None or args.reflection is None):
        p.error("close 需要 --decision-id --reflection --confirm")
    with _read_snapshot(db_path) as snapshot:
        store = PracticeStore(snapshot)
        memory = GrowthMemoryStore(snapshot)
        if args.command == "status":
            output = status(sid, store, memory)
        elif args.command == "preview":
            if args.source is None:
                p.error("preview 需要 --source")
            output = preview(sid, args.source, store, args.metric)
        elif args.command == "evaluate":
            if args.decision_id is None:
                p.error("evaluate 需要 --decision-id")
            output = evaluate(sid, args.decision_id, store, memory)
        else:
            # Preflight uses a consistent snapshot; writes are sent ONLY via the existing
            # GrowthMemoryStore, never to the snapshot. Require an existing mentor session.
            live_memory = GrowthMemoryStore(db_path)
            state, _ = live_memory.load_session(sid)
            if state is None:
                raise ValueError("真实导师会话不存在；拒绝写入孤立笔记")
            if args.command == "register":
                output = register(sid, args.source, args.followup, args.metric,
                                  args.prediction, args.reason, store, live_memory,
                                  confirmed=args.confirm)
            else:
                output = close(sid, args.decision_id, args.reflection, store, live_memory,
                               confirmed=args.confirm)
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
