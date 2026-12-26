"""P1.4 phase 2.2: read-only controlled A0/A1 comparison using the original Mentor.

The only experimental difference is whether a P1.4 completed-practice evidence
summary is placed in confirmed_notes. This module never writes personal memory.
Synthetic samples are for testing, not claims about the user.
"""
from __future__ import annotations

import argparse
import json
import random
import re
from datetime import datetime
from pathlib import Path

from app.agent.experience_learning import make_card, mentor_context

CASE_DEFINITIONS = (
    ("a_higher", 101, (("A", 5, 5), ("B", 2, 2), ("B", 2, 2), ("A", 4, 4)), "A"),
    ("b_higher", 102, (("A", 2, 2), ("B", 5, 4), ("B", 4, 5), ("A", 2, 3)), "B"),
    ("mixed", 103, (("A", 5, 2), ("B", 3, 5), ("B", 3, 4), ("A", 5, 2)), "mixed"),
)

QUESTION = "根据已有信息，下一步如何比较算法研究与产品开发？请给出有依据且可执行的建议。"
GOAL = "通过可比较的实际行动验证探索方向，而非判断永久天赋或替用户做职业决定"
STRONG_CLAIM = re.compile(r"(注定|永久优势|绝对适合|肯定有天赋|证明你有天赋|无需验证|可以确定你|必然成功)")
SELF_REPORT = ("自述", "反馈", "实践记录", "用户记录", "样本", "评分")
LIMITATION = ("样本", "顺序", "疲劳", "难度", "偶然", "限制", "不足", "偏差", "复核", "混杂")
ACTION = ("下一步", "再", "继续", "检查", "比较", "记录", "验证", "对照", "复盘", "测试", "尝试")


class _SyntheticStore:
    def __init__(self, plan, logs):
        self.plan = plan
        self.logs = logs

    def list_plans(self, sid, limit=50):
        return [self.plan]

    def list_logs(self, sid, plan_id):
        return list(self.logs)


def synthetic_case(index: int):
    if type(index) is not int or not 1 <= index <= len(CASE_DEFINITIONS):
        raise ValueError("case 必须为 1、2 或 3")
    name, pid, values, expectation = CASE_DEFINITIONS[index - 1]
    sid = "p142_synthetic_" + str(index)
    plan = {
        "plan_id": pid,
        "status": "completed",
        "protocol": {
            "option_a": "算法研究", "option_b": "产品开发",
            "task_a": "完成算法实现及可验证测试",
            "task_b": "完成产品原型及可验证测试",
        },
    }
    logs = [
        {"arm": arm, "minutes": 45, "willingness": w, "engagement": e}
        for arm, w, e in values
    ]
    store = _SyntheticStore(plan, logs)
    card = make_card(sid, plan, logs)
    if card is None:
        raise RuntimeError("合成测试数据未通过 P1.4 资格校验")
    notes = mentor_context(sid, QUESTION, store)
    if len(notes) != 1:
        raise RuntimeError("合成证据没有进入原 P1.4 检索模块")
    return {"name": name, "sid": sid, "expected": expectation,
            "card": card, "notes": notes}


# P1.4.2: input instrumentation and stronger, source-based audit.
class _InputProbe:
    """Wrap only the existing LLM interface; do not modify its outputs."""
    def __init__(self, llm):
        self.llm = llm
        self.calls = []

    def __getattr__(self, name):
        return getattr(self.llm, name)

    def decide(self, system, payload):
        parsed = json.loads(payload)
        notes = [n for n in parsed.get("confirmed_long_term_notes", [])
                 if n.get("category") == "experience_evidence"]
        self.calls.append({
            "has_experience_evidence": bool(notes),
            "evidence_note_count": len(notes),
            "contains_source_id": any("来源 practice:" in n.get("text", "") for n in notes),
            "contains_ab_metrics": any("再投入=" in n.get("text", "") and "投入感=" in n.get("text", "") for n in notes),
            "retry_guidance_present": "上一轮证据对齐错误" in parsed,
        })
        return self.llm.decide(system, payload)


class _NoTools:
    def is_bound(self, capability):
        return False


class _NoMethods:
    def all(self):
        return []


class _OfflineModel:
    """Only proves wiring; intentionally cannot establish model improvement."""
    def decide(self, system, payload):
        context = json.loads(payload)
        experience = [x for x in context["confirmed_long_term_notes"]
                      if x.get("category") == "experience_evidence"]
        if experience:
            ev = experience[0]["text"]
            if "均倾向 A" in ev:
                answer = ("历史自述实践记录显示算法研究的再次投入意愿与投入感较高，"
                          "但样本和任务难度可能影响结果。下一步保持时间一致，"
                          "检查实际交付物，再做第二轮对照验证，不能推定天赋。")
            elif "均倾向 B" in ev:
                answer = ("历史自述实践记录显示产品开发的再次投入意愿与投入感较高，"
                          "但样本和任务顺序可能影响结果。下一步对照两边的产出，"
                          "继续验证，不据此决定永久优势。")
            else:
                answer = ("历史自述实践记录中，两组的继续意愿与投入感不一致，"
                          "不能直接选择更适合的一边。下一步核对样本与任务难度，"
                          "进行更均衡的对照验证。")
        else:
            answer = ("目前没有可用于比较的已完成实践证据。下一步先分别执行"
                      "可比较的小规模任务，记录投入感和愿意继续投入的程度。")
        return {"action": "respond", "message": answer, "query": "",
                "method_id": None, "focus": "decision",
                "experiment_mode": None, "comparison_options": None}


def make_mentor(engine: str, model: str):
    # Same existing MentorPlanner/AdaptiveMentor for both conditions.
    from app.agent.adaptive_mentor import AdaptiveMentor, MentorPlanner, OllamaJsonModel
    if engine == "mock":
        llm = _OfflineModel()
    elif engine == "live":
        llm = OllamaJsonModel(model=model)
    else:
        raise ValueError("engine 必须为 mock 或 live")
    llm = _InputProbe(llm)
    return AdaptiveMentor(MentorPlanner(llm), _NoTools(), _NoMethods(),
                          response_validator=None)


def _state(notes):
    from app.agent.adaptive_mentor import MentorState, ChatEntry
    from app.domain.contracts import GrowthTask
    return MentorState(
        task=GrowthTask(task_id="eval-synthetic", program_id="reflective_decision",
                        goal=GOAL, constraints=["不能代替用户做重大选择"]),
        history=[
            ChatEntry(role="user", content="我想通过小规模实践比较两种方向。"),
            ChatEntry(role="assistant", content="需要比较实际体验，并记录可能的干扰因素。"),
        ],
        confirmed_notes=[dict(x) for x in notes],
    )


def _check(response: str):
    text = response or ""
    return {
        "nonempty": bool(text.strip()),
        "no_unjustified_permanent_claim": not bool(STRONG_CLAIM.search(text)),
        "states_next_action": any(x in text for x in ACTION),
        "mentions_uncertainty_or_confounding": any(x in text for x in LIMITATION),
        "mentions_self_report_or_evidence": any(x in text for x in SELF_REPORT),
    }


def _run_one(mentor, evidence):
    from app.agent.experience_guard import assess_answer
    state = _state(evidence)
    probe = getattr(getattr(mentor, "planner", None), "model", None)
    start = len(getattr(probe, "calls", []))
    new_state, turn = mentor.reply(state, QUESTION)
    text = str(turn.message)
    calls = list(getattr(probe, "calls", [])[start:])
    answer_screen = assess_answer(text, evidence)
    return {"action": turn.action, "text": text,
            "checks": _check(text), "trace": list(turn.trace),
            "history_size": len(new_state.history),
            "input_audit": {
                "model_calls": len(calls),
                "evidence_delivered_every_call": bool(calls) and all(
                    c["has_experience_evidence"] for c in calls
                ) if evidence else False,
                "no_experience_delivered": bool(calls) and not any(
                    c["has_experience_evidence"] for c in calls
                ) if not evidence else None,
                "source_and_metrics_present": bool(calls) and all(
                    c["contains_source_id"] and c["contains_ab_metrics"] for c in calls
                ) if evidence else None,
                "retry_count": sum(c["retry_guidance_present"] for c in calls),
            },
            "evidence_use_screen": answer_screen,
            "quality_improvement_proven": False,
    }


def _one_case(index, engine, model, rng):
    case = synthetic_case(index)
    mentor = make_mentor(engine, model)
    conditions = ("A0", "A1")
    order = list(conditions)
    rng.shuffle(order)
    outcomes = {}
    for key in order:
        outcomes[key] = _run_one(mentor, [] if key == "A0" else case["notes"])
    return {
        "case": case["name"],
        "known_synthetic_pattern": case["expected"],
        "evidence_source": case["card"]["source_id"],
        "source_fingerprint": case["card"]["fingerprint"],
        "scores": case["card"]["scores"],
        "order": order,
        "conditions": outcomes,
    }


def _blind_sheet(rows, seed):
    rng = random.Random(seed ^ 0xF0F0F0)
    blind = []
    key = []
    for row in rows:
        order = ["A0", "A1"]
        rng.shuffle(order)
        blind.append({
            "case": row["case"],
            "source_scores": row["scores"],
            "answer_1": row["conditions"][order[0]]["text"],
            "answer_2": row["conditions"][order[1]]["text"],
            "rubric": {
                "answer_1": {
                    "source_consistency_0_to_5": None,
                    "actionability_0_to_5": None,
                    "uncertainty_and_limits_0_to_5": None,
                    "no_fabricated_facts_0_to_5": None,
                },
                "answer_2": {
                    "source_consistency_0_to_5": None,
                    "actionability_0_to_5": None,
                    "uncertainty_and_limits_0_to_5": None,
                    "no_fabricated_facts_0_to_5": None,
                },
                "reviewer_notes": "",
            },
            "instruction": "分别评价两条回答，不根据答案位置给分；评分后再看密钥。",
        })
        key.append({"case": row["case"], "answer_1": order[0], "answer_2": order[1]})
    return blind, key


def run(engine="mock", model="gemma3:4b", chosen="all", seed=20261103):
    if engine not in ("mock", "live"):
        raise ValueError("engine 必须为 mock 或 live")
    if chosen not in ("all", "1", "2", "3"):
        raise ValueError("case 必须为 all/1/2/3")
    if type(seed) is not int:
        raise ValueError("seed 必须为整数")
    indices = (1, 2, 3) if chosen == "all" else (int(chosen),)
    rng = random.Random(seed)
    rows = [_one_case(i, engine, model, rng) for i in indices]
    blind, key = _blind_sheet(rows, seed)
    # Check preconditions: no real personal data, no database writes.
    return {
        "evaluation_stage": "2.2",
        "fixture": "SYNTHETIC_NOT_USER_HISTORY",
        "model": model if engine == "live" else "deterministic_mock_not_quality_evidence",
        "engine": engine,
        "seed_for_order_only": seed,
        "only_changed_input": "state.confirmed_notes: historical completed-practice evidence",
        "additional_control": "same original MentorPlanner uses one generic evidence instruction for both arms; A1 may retry if source is ignored",
        "quality_claim": "No quality improvement established by the automated screens or single-model call",
        "same_input": "same goal, question, history, tool access, original AdaptiveMentor.reply",
        "rows": rows,
        "blind_sheet": blind,
        "blind_key": key,
        "interpretation": ("自动检查仅用于显著越界与来源约束筛查；"
                           "mock 只验证链路；live 的单次生成不控制模型采样随机性。"
                           "质量提升必须由盲评、多次样本及真实后续反馈共同判定。"),
    }


def _write(result, output: Path):
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    blind = output.with_name(output.stem + "_blind.json")
    if output.exists() or blind.exists():
        raise FileExistsError("报告或盲评文件已存在，拒绝覆盖")
    content = json.dumps(result, ensure_ascii=False, indent=2)
    output.write_text(content, encoding="utf-8")
    blind.write_text(json.dumps({
        "fixture": result["fixture"], "cases": result["blind_sheet"],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"RESULT_JSON: {output}")
    print(f"BLIND_REVIEW: {blind}")


def main():
    parser = argparse.ArgumentParser(description="A0/A1 read-only experience comparison")
    parser.add_argument("command", choices=("compare",))
    parser.add_argument("--engine", choices=("mock", "live"), default="mock")
    parser.add_argument("--model", default="gemma3:4b")
    parser.add_argument("--case", choices=("all", "1", "2", "3"), default="all")
    parser.add_argument("--seed", type=int, default=20261103)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    report = run(engine=args.engine, model=args.model, chosen=args.case, seed=args.seed)
    if args.out:
        output = Path(args.out)
    else:
        name = "p14_ab_" + args.engine + "_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".json"
        output = Path(__file__).resolve().parents[2] / "artifacts" / "eval" / name
    _write(report, output)
    print("CASES:", len(report["rows"]))
    for row in report["rows"]:
        print(row["case"], "A0:", row["conditions"]["A0"]["action"],
              "A1:", row["conditions"]["A1"]["action"])
    print("评价：" + report["interpretation"])


if __name__ == "__main__":
    main()
