"""Conservative A/B orientation gate. Detects explicit reversal, not general semantic truth."""


def _field(plan, key):
    value = plan.get(key, "") if isinstance(plan, dict) else getattr(plan, key, "")
    return value.strip() if isinstance(value, str) else ""


def alignment_issue(plan):
    """Return a specific error only when the opposite option is explicitly named.

    This deliberately does not claim to verify whether an unlabeled activity is
    semantically suitable; such cases still require human review.
    """
    a, b = _field(plan, "option_a"), _field(plan, "option_b")
    task_a, task_b = _field(plan, "task_a"), _field(plan, "task_b")
    if not a or not b or a == b or a in b or b in a:
        return None
    problems = []
    if b in task_a and a not in task_a:
        problems.append("A 任务明确指向方向 B：" + b)
    if a in task_b and b not in task_b:
        problems.append("B 任务明确指向方向 A：" + a)
    return "；".join(problems) if problems else None


def require_alignment(plan):
    issue = alignment_issue(plan)
    if issue:
        raise ValueError("A/B 方向错位，禁止登记或执行：" + issue)
