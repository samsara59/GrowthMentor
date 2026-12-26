"""P1.4 stage 2.2 repair: minimal evidence-use gate for original MentorPlanner.

Source content is untrusted observation; it cannot authorize any action.
This is a conservative *gross omission* screen, NOT a quality evaluator.
"""
from __future__ import annotations

import re

RULE = (
    "如果当前对话包含 category=experience_evidence 的已完成实践证据，且问题涉及该实践，"
    "必须结合至少一条历史实践中的具体观察（来源、样本、评分或趋势）回应，"
    "明确标注用户自述和局限性；不能忽略已有实践并直接重复原实验，"
    "不能把短期评分说成天赋或长期优势。"
    "如果无法从证据得出确定结论，解释缺口并提出新的可执行核验，"
    "而非编造数据。没有这种证据时不得假装已有历史实验。"
)

_PAT = re.compile(r"(?P<arm>[AB])=(?P<option>[^（；]{2,120})（n=(?P<n>\d{1,4})，再投入=(?P<w>[0-5](?:\.\d+)?)/5，投入感=(?P<e>[0-5](?:\.\d+)?)/5）")
_PERMANENT = re.compile(r"(天赋已被证明|已经证明.{0,12}天赋|注定|绝对适合|必然成功|是永久优势|永久优势已被证明)")
_EVIDENCE = ("历史", "之前", "以往", "实践记录", "自述", "已有记录", "反馈", "过去", "此前")
_LIMIT = ("样本", "自述", "仅为", "只是", "不能", "尚不能", "未经", "可能", "难度", "顺序", "疲劳", "偏差", "局限", "限制")


def selected_notes(notes) -> list[dict]:
    """Select only the explicitly typed practice evidence notes."""
    if not isinstance(notes, list):
        return []
    return [n for n in notes if isinstance(n, dict) and
            n.get("category") == "experience_evidence" and
            isinstance(n.get("text"), str) and n["text"].strip()][:3]


def parse_note(note: dict) -> dict | None:
    """Parse only the deterministic, P1.4-produced A/B summary format."""
    if not isinstance(note, dict) or not isinstance(note.get("text"), str):
        return None
    text = note["text"]
    matches = list(_PAT.finditer(text))
    if len(matches) != 2 or [m.group("arm") for m in matches] != ["A", "B"]:
        return None
    options = {m.group("arm"): m.group("option").strip() for m in matches}
    if not options["A"] or not options["B"] or options["A"] == options["B"]:
        return None
    return {
        "options": options,
        "samples": {m.group("arm"): int(m.group("n")) for m in matches},
        "willingness": {m.group("arm"): float(m.group("w")) for m in matches},
        "engagement": {m.group("arm"): float(m.group("e")) for m in matches},
        "source_present": "来源 practice:" in text,
    }


def assess_answer(message: str, notes: list[dict]) -> dict:
    """Screen omission/overclaim; never confuse with independent quality scoring."""
    chosen = selected_notes(notes)
    if not chosen:
        return {"required": False, "accepted": True, "reason": "no_selected_evidence"}
    if not isinstance(message, str) or not message.strip():
        return {"required": True, "accepted": False, "reason": "empty_answer"}
    if _PERMANENT.search(message):
        return {"required": True, "accepted": False, "reason": "permanent_claim"}
    parsed = [parse_note(n) for n in chosen]
    # Do not block general dialogue for third-party / nonstandard evidence notes;
    # such notes are still untrusted and must not be promoted to verified facts.
    recognized = [x for x in parsed if x is not None]
    if not recognized:
        return {"required": True, "accepted": False, "reason": "unparseable_experience_note"}
    x = recognized[0]
    # Conservative contradiction screen: block *explicit opposite direction*
    # assertions when both recorded descriptive metrics point to one arm.
    a_higher = all(x[k]["A"] > x[k]["B"] for k in ("willingness", "engagement"))
    b_higher = all(x[k]["B"] > x[k]["A"] for k in ("willingness", "engagement"))
    lower = "B" if a_higher else "A" if b_higher else None
    if lower:
        lower_name = re.escape(x["options"][lower])
        wrong = re.search(
            rf"(?:{lower_name}|{lower}方向|选项{lower}).{{0,15}}(?:更高|高于|领先|占优|更强)",
            message,
        )
        if wrong:
            prefix = message[max(0, wrong.start() - 3):wrong.start()]
            if not any(x in prefix for x in ("并不", "未", "不", "没有")):
                return {"required": True, "accepted": False, "reason": "contradicts_reported_direction"}
    options = list(x["options"].values())
    named = any(option in message for option in options)
    if not named and ("两组" not in message and "A/B" not in message):
        return {"required": True, "accepted": False, "reason": "no_concrete_direction"}
    if not any(w in message for w in _EVIDENCE):
        return {"required": True, "accepted": False, "reason": "no_historical_evidence_reference"}
    if not any(w in message for w in _LIMIT):
        return {"required": True, "accepted": False, "reason": "no_uncertainty_or_limitation"}
    # Answers must reference a quantitative record or sample limitation.
    nums = [str(v) for d in (x["willingness"], x["engagement"]) for v in d.values()]
    numeric = any(v in message for v in nums)
    if not numeric and not any(w in message for w in ("评分", "样本", "记录", "两次", "2次", "两组")):
        return {"required": True, "accepted": False, "reason": "no_reported_observation"}
    return {"required": True, "accepted": True, "reason": "gross_evidence_omission_screen_passed"}


def guidance_for_retry(reason: str) -> str:
    """Short non-overriding repair instruction for the *same* model and planner."""
    return (
        "上一轮回答没有具体利用已提供的历史实践证据，错误类型=" + str(reason)[:70]
        + "。请重新检查 confirmed_long_term_notes 中的 experience_evidence，"
        "明确提及历史记录、A/B中具体的自述评分或样本、证据限制和下一项验证行动。"
        "不要新增用户没有说过的事实，也不要假定某方向是永久优势。"
    )


def selected_autonomous_notes(notes, user_query: str = "") -> list[dict]:
    """Select project-scoped V3 evidence; fail closed on ambiguous scope.

    Default policy: one directly relevant project only. Multiple projects are
    admitted only when the current query explicitly requests cross-project
    transfer, borrowing, or comparison and each project has its own direct
    evidence anchor. Same-project sibling facts (method/outcome/limitations)
    are retained after the project scope has been selected.
    """
    if not isinstance(notes, list) or not isinstance(user_query, str) or not user_query.strip():
        return []

    candidates = []
    seen = set()
    seen_fact_projects = {}

    for note in notes:
        if not isinstance(note, dict):
            continue
        if note.get("category") != "autonomous_experience_v3":
            continue
        text = note.get("text")
        if not isinstance(text, str) or not text.strip():
            continue

        normalized = text.strip()[:1800]
        project = _note_project(note)
        if not project:
            # Unscoped facts are not safe to inject into a project-scoped turn.
            continue

        fact_id = str(note.get("fact_id") or "").strip()
        if not fact_id:
            match = re.search(r"事实ID：([A-Za-z0-9_-]+)", normalized)
            fact_id = match.group(1) if match else ""

        identity = (project, fact_id or normalized)
        if identity in seen:
            continue
        seen.add(identity)

        # Conflicting project assignments for one fact ID are rejected.
        if fact_id:
            previous_project = seen_fact_projects.get(fact_id)
            if previous_project and previous_project != project:
                candidates = [
                    x for x in candidates if x.get("fact_id") != fact_id
                ]
                continue
            seen_fact_projects[fact_id] = project

        item = {
            "category": "autonomous_experience_v3",
            "text": normalized,
            "project_id": project,
        }
        if fact_id:
            item["fact_id"] = fact_id
        for field in ("fact_type", "trust_class", "confidence"):
            value = note.get(field)
            if value is not None:
                item[field] = value
        candidates.append(item)

    project_scores: dict[str, int] = {}
    directly_relevant = []
    for note in candidates:
        score = _note_relevance_score(user_query, note)
        if score <= 0:
            continue
        directly_relevant.append(note)
        project = _note_project(note)
        project_scores[project] = max(project_scores.get(project, 0), score)

    if not project_scores:
        return []

    explicit_multi_project = bool(_MULTI_PROJECT_INTENT.search(user_query))
    if explicit_multi_project:
        # Every included project still needs its own direct lexical/semantic
        # anchor. The transfer phrase alone never opens unrelated projects.
        target_projects = set(project_scores)
    else:
        ranked = sorted(project_scores.items(), key=lambda item: (-item[1], item[0]))
        if len(ranked) > 1:
            top_score = ranked[0][1]
            second_score = ranked[1][1]
            # Ambiguous multi-project matches are blocked rather than merged.
            if top_score - second_score < 3:
                return []
        target_projects = {ranked[0][0]}

    selected = [
        note for note in candidates
        if _note_project(note) in target_projects
    ]

    # Keep the adapter's ranking order; cap context to the established
    # retrieval budget. Do not let a large same-project history flood context.
    return selected[:8]


# ---------------------------------------------------------------------------
# V3.8: autonomous historical-experience use gate
# ---------------------------------------------------------------------------

_HISTORY_INTENT = re.compile(
    r"(历史|之前|以前|以往|过去|曾经|过往|复盘|回顾|历史经验|经验迁移|"
    r"迁移经验|跨项目|跨领域|跨任务|迁移到|借鉴.{0,12}到|"
    r"根据.{0,10}记录|结合.{0,10}(经历|经验|记录)|"
    r"我.{0,10}(做过|研究过|遇到过|尝试过))"
)


_CJK_RUN = re.compile(r"[\u4e00-\u9fff]{2,}")
_LATIN_TERM = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-_.][A-Za-z0-9]+)*")

_HISTORY_STOPWORDS = {
    "历史", "历史记录", "历史经验", "之前", "以前", "以往", "过去", "曾经",
    "过往", "复盘", "回顾", "经验", "经验内容", "经验候选", "项目", "所属项目",
    "研究", "研究经验", "问题", "分析", "讨论", "用户", "记录", "原文", "证据", "事实",
    "事实类型", "来源", "来源可信度", "自动提取", "尚未", "没有", "未能",
    "不能", "不得", "不等于", "独立核验", "核验", "验证", "当前", "对应",
    "内容", "方法", "结果", "行动", "能力", "目标", "支持", "明确", "相关",
    "以及", "并且", "其中", "已经", "完成", "提供", "需要", "可以", "是否",
    "哪些", "什么", "怎么", "如何", "结合", "根据", "迁移", "方案", "下一步",
    "实践", "文献", "方向", "系统", "智能", "个人", "候选", "类型", "限制",
    "video", "segmentation", "research", "ray", "id", "fact", "confidence",
    "使用限制", "抽取置信度", "置信度", "项目经验", "历史记录重建",
    # Generic terms commonly repeated in prompts and unrelated notes.
    "代码", "模型", "开发", "重构", "实验", "论文", "文章", "工作", "经历",
    "自述", "结果", "样本", "评分", "项目", "系统", "智能体", "兴趣", "优势",
    "建立", "希望", "长期", "之间", "具体", "说明", "明确", "提出", "执行",
    "本次", "文字", "建议", "状态", "记录锚点", "来源可信度", "证据限制",
    "用户", "个人", "相关", "已有", "是否", "当前", "没有可核实", "对应代码",
    "source", "evidence", "model", "code", "paper", "result", "action",
    "user", "history", "project", "experience", "method", "analysis",
    "implementation", "experiment", "outcome", "generative", "agent",
}

_DISTINCTIVE_ANCHORS = {
    "伪标签", "结构约束", "跨域泛化", "反馈闭环", "自监督", "无监督",
    "监督学习", "视频分割", "tensor", "recovery", "非凸", "空间域", "梯度域",
}

_GENERIC_CJK_FRAGMENTS = (
    "历史", "记录", "研究", "方法", "问题", "结果", "经验", "个人",
    "用户", "项目", "代码", "模型", "实验", "论文", "来源", "证据",
    "可信", "核验", "分析", "讨论", "行动", "当前", "没有", "对应",
    "支持", "内容", "数据", "系统", "建立", "希望", "能力", "优势",
    "方向", "迁移", "之间", "具体", "说明", "提出", "工作", "完成",
    "提供", "需要", "可以", "是否", "哪些", "什么", "怎么", "如何",
    "根据", "之前", "追溯", "复盘", "回顾", "下一步", "执行", "本次",
    "文字", "建议", "状态", "尚未", "独立", "可核实", "文献",
)

_MULTI_PROJECT_INTENT = re.compile(
    r"(跨项目|跨领域|跨任务|经验迁移|迁移经验|迁移到|迁移.*项目|"
    r"借鉴.*到|应用.*到|从.{0,50}到.{0,50}|比较.*项目|对比.*项目|"
    r"比较.*和.*项目|对比.*和.*项目|cross[- ]project|transfer.*to)",
    re.IGNORECASE,
)

_PROVENANCE_MARKERS = (
    "历史记录", "历史经验", "原文证据", "原始记录", "记录显示",
    "记录中", "来源于", "根据记录", "用户自述", "自动提取",
    "尚未独立核验", "未独立核验", "历史记录重建",
)

_LIMITATION_MARKERS = (
    "未独立核验", "尚未核验", "尚未验证", "未核实", "尚未核实",
    "没有可核实", "缺少可核实", "不能据此", "不代表", "不能证明",
    "证据不足", "尚不能", "尚无证据", "没有证据", "未提供证据",
    "局限", "限制", "需要进一步验证", "仍需验证", "不能推断",
)

_MISSING_EVIDENCE_MARKERS = (
    "缺少", "尚未找到", "未提供", "无法核实", "没有可核实",
    "需要补充", "缺乏", "尚无", "未发现",
)

_NO_IMPLEMENTATION_EVIDENCE = re.compile(
    r"(?:没有|未|尚无|缺少|无).{0,16}(?:可核实的)?"
    r"(?:对应)?(?:代码|实现|实验结果|实验|运行结果)"
)

_POSITIVE_IMPLEMENTATION_CLAIM = re.compile(
    r"(?:已经|已|成功)(?:完成|实现|复现|训练|验证|跑通|部署)"
    r"|完成了.{0,48}(?:代码|系统|模型|实验|项目|训练)"
    r"|(?:代码|系统|模型|实验).{0,20}(?:已完成|已经完成|已实现|成功实现|已验证|已跑通)"
)


def is_history_review_request(user_text: str) -> bool:
    """Return True only when the user explicitly asks to use/review past context."""
    return isinstance(user_text, str) and bool(_HISTORY_INTENT.search(user_text))


def _meaningful_terms(text: str) -> set[str]:
    """Extract normalized anchors, excluding generic prompt and metadata words."""
    if not isinstance(text, str) or not text:
        return set()

    terms: set[str] = set()
    lowered = text.casefold()

    for token in _LATIN_TERM.findall(lowered):
        if token not in _HISTORY_STOPWORDS and len(token) >= 2:
            terms.add(token)
        for part in re.split(r"[-_.]+", token):
            if len(part) >= 3 and part not in _HISTORY_STOPWORDS:
                terms.add(part)

    for run in _CJK_RUN.findall(text):
        if (
            len(run) <= 5
            and run not in _HISTORY_STOPWORDS
            and not any(fragment in run for fragment in _GENERIC_CJK_FRAGMENTS)
        ):
            terms.add(run)
        for size in (2, 3, 4):
            if len(run) >= size:
                for index in range(len(run) - size + 1):
                    term = run[index:index + size]
                    if term in _HISTORY_STOPWORDS:
                        continue
                    if any(fragment in term for fragment in _GENERIC_CJK_FRAGMENTS):
                        continue
                    terms.add(term)

    return terms


def _collapse_nested_anchors(terms: set[str]) -> set[str]:
    """Count a phrase once instead of counting all its overlapping n-grams."""
    return {
        term for term in terms
        if not any(term != other and term in other for other in terms)
    }


def _note_evidence_text(note: dict) -> str:
    raw = str(note.get("text") or "")
    selected_lines = []
    for line in raw.splitlines():
        if line.startswith(("经验内容：", "原文证据：")):
            selected_lines.append(line.split("：", 1)[-1])
    return "\n".join(selected_lines) if selected_lines else raw


def _note_project(note: dict) -> str:
    structured = str(note.get("project_id") or "").strip()
    text_project = ""
    for line in str(note.get("text") or "").splitlines():
        if line.startswith("所属项目："):
            text_project = line.split("：", 1)[-1].strip()
            break

    valid = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,119}$")
    if structured and not valid.fullmatch(structured):
        return ""
    if text_project and not valid.fullmatch(text_project):
        return ""
    if structured and text_project and structured.casefold() != text_project.casefold():
        return ""
    return structured or text_project


def _project_mentioned_in_query(project: str, user_text: str) -> bool:
    if not project:
        return False
    query = re.sub(r"[_-]+", " ", user_text.casefold())
    slug = re.sub(r"[_-]+", " ", project.casefold())
    if slug in query:
        return True
    parts = [
        part for part in re.split(r"[_\W]+", project.casefold())
        if len(part) >= 4 and part not in _HISTORY_STOPWORDS
    ]
    return len(parts) >= 2 and all(part in query for part in parts)


def _note_relevance_score(user_text: str, note: dict) -> int:
    query_terms = _meaningful_terms(user_text)
    note_terms = _meaningful_terms(_note_evidence_text(note))
    overlap = _collapse_nested_anchors(query_terms.intersection(note_terms))
    distinctive = overlap.intersection(_DISTINCTIVE_ANCHORS)
    project = _note_project(note)
    project_mentioned = _project_mentioned_in_query(project, user_text)

    if distinctive:
        return 100 + len(distinctive) + len(overlap)
    if project_mentioned:
        return 80 + len(overlap)
    if len(overlap) >= 2:
        return len(overlap)
    return 0


def _note_is_relevant(user_text: str, note: dict) -> bool:
    return _note_relevance_score(user_text, note) > 0


def has_relevant_autonomous_notes(user_text: str, notes: list[dict]) -> bool:
    """Whether a history-review request has at least one lexically relevant V3 note."""
    if not is_history_review_request(user_text):
        return False
    return bool(selected_autonomous_notes(notes, user_text))


def _note_anchor_terms(note: dict) -> set[str]:
    text = _note_evidence_text(note)
    terms = _meaningful_terms(text)

    # Collapse overlapping Chinese n-grams so one phrase is not counted
    # as several independent facts/anchors.
    return _collapse_nested_anchors({
        term for term in terms
        if len(term) >= 2 and term not in _HISTORY_STOPWORDS
    })


def _has_unnegated_implementation_claim(message: str) -> bool:
    for match in _POSITIVE_IMPLEMENTATION_CLAIM.finditer(message):
        prefix = message[max(0, match.start() - 12):match.start()]
        if any(marker in prefix for marker in (
            "没有", "并未", "尚未", "未能", "不能", "不得", "不曾", "未完成",
        )):
            continue
        # A phrase such as "不能声称已经完成" is a limitation, not a claim.
        if any(marker in prefix for marker in (
            "不能声称", "不得声称", "不能据此声称", "不能据此认定",
            "不能证明", "不证明", "不代表", "不足以证明", "并不能",
            "不能把", "不得把", "不能说", "不可说", "不应说",
        )):
            continue
        return True
    return False


def assess_autonomous_answer(
    message: str,
    notes: list[dict],
    *,
    user_query: str = "",
    action: str | None = None,
) -> dict:
    """Conservative V3 evidence-use gate; it is not a semantic quality score.

    It activates only for an explicit history-review request and lexically
    relevant V3 notes. It never upgrades the notes' trust class.
    """
    chosen = selected_autonomous_notes(notes, user_query)
    if not chosen:
        return {
            "required": False, "accepted": True,
            "reason": "no_autonomous_history_notes",
        }

    if not is_history_review_request(user_query):
        return {
            "required": False, "accepted": True,
            "reason": "not_a_history_review_request",
        }

    directly_relevant = [
        note for note in chosen
        if _note_is_relevant(user_query, note)
    ]
    if not directly_relevant:
        return {
            "required": False, "accepted": True,
            "reason": "no_relevant_autonomous_history",
        }

    # If one note in a project is relevant, retain sibling outcome/limitation
    # notes from that same project. This is essential when action and outcome
    # were extracted into separate facts.
    relevant_projects = {
        _note_project(note)
        for note in directly_relevant
        if _note_project(note)
    }
    relevant = [
        note for note in chosen
        if note in directly_relevant
        or (_note_project(note) and _note_project(note) in relevant_projects)
    ]

    if not isinstance(message, str) or not message.strip():
        return {
            "required": True, "accepted": False,
            "reason": "empty_history_review_answer",
        }

    if _PERMANENT.search(message):
        return {
            "required": True, "accepted": False,
            "reason": "permanent_claim_from_unverified_history",
        }

    normalized_message = message.casefold()
    anchor_hits = set()
    for note in relevant:
        for anchor in _note_anchor_terms(note):
            if anchor.casefold() in normalized_message:
                anchor_hits.add(anchor)

    if not anchor_hits:
        return {
            "required": True, "accepted": False,
            "reason": "no_concrete_historical_anchor",
        }

    # Every retrieved fact in the relevant project must be represented at
    # least once.  This prevents one shared term (e.g. "视频分割") from
    # masking omission of the method or publication record.
    term_sets = [_note_anchor_terms(note) for note in relevant]
    term_frequency = {}
    for terms in term_sets:
        for term in terms:
            term_frequency[term] = term_frequency.get(term, 0) + 1
    for note, terms in zip(relevant, term_sets):
        if not terms and _NO_IMPLEMENTATION_EVIDENCE.search(
            str(note.get("text") or "")
        ):
            # A limitation-only fact has no domain anchor by design. Its
            # required content is checked by the explicit negative-evidence
            # contract below; do not reject it for lacking a method keyword.
            continue
        unique_terms = {
            term for term in terms
            if term_frequency.get(term, 0) == 1
        }
        candidates = unique_terms or terms
        if not any(term.casefold() in normalized_message for term in candidates):
            return {
                "required": True, "accepted": False,
                "reason": "missing_project_fact_anchor",
                "missing_project": _note_project(note),
            }

    if not any(marker in message for marker in _PROVENANCE_MARKERS):
        return {
            "required": True, "accepted": False,
            "reason": "no_historical_provenance",
        }

    if not any(marker in message for marker in _LIMITATION_MARKERS):
        return {
            "required": True, "accepted": False,
            "reason": "no_uncertainty_or_source_limit",
        }

    note_text = "\n".join(str(note.get("text") or "") for note in relevant)
    if _NO_IMPLEMENTATION_EVIDENCE.search(note_text):
        if _has_unnegated_implementation_claim(message):
            return {
                "required": True, "accepted": False,
                "reason": "unsupported_implementation_or_experiment_claim",
            }
        if not any(marker in message for marker in (
            "没有可核实", "尚无可核实", "未提供证据", "不能声称",
            "不能据此认定", "没有对应代码", "没有实验结果",
            "尚无实现证据", "未发现代码", "无实验记录", "缺少实验结果",
            "不能确认实现", "尚不能确认",
        )):
            return {
                "required": True, "accepted": False,
                "reason": "missing_explicit_negative_evidence",
            }

    if action == "ask_user":
        # A clarification is allowed only after the answer has used the
        # historical record and named a concrete evidence gap.
        if not any(marker in message for marker in _MISSING_EVIDENCE_MARKERS):
            return {
                "required": True, "accepted": False,
                "reason": "generic_question_repeats_existing_history",
            }

    return {
        "required": True, "accepted": True,
        "reason": "historical_evidence_used_with_provenance_and_limits",
        "anchor_hits": sorted(anchor_hits)[:8],
    }


def _note_field(text: str, label: str) -> str:
    prefix = label + "："
    for line in str(text or "").splitlines():
        if line.startswith(prefix):
            return line[len(prefix):].strip()
    return ""


def compose_autonomous_history_answer(
    user_query: str,
    notes: list[dict],
) -> str:
    """Compose a conservative fallback using only retrieved note fields.

    This is used only when the planner loops on unavailable textbook retrieval,
    emits an invalid decision, or fails the history evidence gate.  It does not
    infer new facts or upgrade the note's trust level.
    """
    chosen = selected_autonomous_notes(notes, user_query)
    if not chosen or not is_history_review_request(user_query):
        return ""

    lines = [
        "根据当前检索到的个人历史记录，能够做如下文字复盘。",
        "以下内容是自动提取的历史经验候选，不等于已经独立核验的客观事实。",
        "",
        "### 记录锚点",
    ]
    for index, note in enumerate(chosen, 1):
        text = note["text"]
        project = _note_field(text, "所属项目") or "未标注项目"
        fact_type = _note_field(text, "事实类型") or "未标注"
        content = _note_field(text, "经验内容")
        quote = _note_field(text, "原文证据")
        trust = _note_field(text, "来源可信度") or "未知来源等级"
        confidence = _note_field(text, "抽取置信度") or "未记录"
        fact_id = _note_field(text, "事实ID") or "未记录"
        limitation = _note_field(text, "使用限制") or "原记录未提供明确限制说明"
        lines.extend([
            f"{index}. 项目：{project}；事实类型：{fact_type}；记录ID：{fact_id}",
            f"   记录内容：{content or '未提供'}",
            f"   原文证据：{quote or '未提供'}",
            f"   来源可信度：{trust}；记录所列抽取置信度：{confidence}。抽取置信度不代表事实已被核验。",
            f"   使用限制：{limitation}",
        ])

    all_text = "\n".join(note["text"] for note in chosen)
    if _NO_IMPLEMENTATION_EVIDENCE.search(all_text):
        lines.extend([
            "",
            "### 代码与实验状态",
            "相关历史记录明确写明：没有可核实的对应代码实现或实验结果。",
            "因此不得将文献讨论、方法构想或论文记录当作代码运行或实验验证的证明。",
        ])
    else:
        lines.extend([
            "",
            "### 代码与实验状态",
            "本次检索到的相关记录没有提供足以确认具体代码运行或实验结果的证据；这不等于证明相关实现不存在，只能说明当前证据没有覆盖这一点。",
        ])

    lines.extend([
        "",
        "### 证据边界",
        "记录中的原文引用匹配和来源标记，不代表论文、代码、实验或个人贡献已获得独立核验。",
        "不能仅凭这些记录推断永久能力、天赋或因果关系；超出记录的解释只能作为待验证假设。",
        "",
        "### 下一步验证建议",
        "按记录ID逐条回到原始来源，建立‘原始来源—记录内容—可核验材料—尚缺证据’对照表；优先核验论文原文、对应代码仓库和实验日志。",
        "本次仅依据已检索记录进行文字复盘，没有执行项目操作。",
    ])
    return "\n".join(lines)


def guidance_for_autonomous_retry(reason: str) -> str:
    """Retry instruction for V3 history omissions; notes remain untrusted data."""
    return (
        "上一轮没有完成基于相关历史经验的证据化回答，错误类型="
        + str(reason)[:90]
        + "。请直接使用 autonomous_experience_v3_notes 中与当前问题相关的记录，"
        "指出具体项目/方法/问题等可识别锚点，说明这是历史记录重建或用户自述、"
        "尚未独立核验，并明确记录中没有可核实的代码实现或实验结果时不得声称已完成。"
        "先回答已有证据支持的部分；只有确实缺少关键证据时，才提出一个具体补充问题。"
        "不要要求用户重新提供已经出现在上下文中的历史内容。"
    )
