"""Read existing adaptive mentor state from a disposable SQLite snapshot."""
import json

from app.desktop.data import SESSION_ID, read_session_snapshot


def validate_id(session_id: str) -> str:
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        raise ValueError("会话 ID 只允许字母、数字、下划线和连字符（最多80字符）")
    return session_id


def load_growth_session(session_id: str) -> dict:
    return read_session_snapshot(validate_id(session_id), growth=True)


def format_growth_view(result: dict) -> str:
    """Make provenance explicit; do not turn stored hypotheses into facts."""
    adaptive = result.get("adaptive") or {}
    practice = result.get("practice") or {}
    state = adaptive.get("state") or {}
    if not isinstance(state, dict):
        state = {}
    task = state.get("task") or {}
    if not isinstance(task, dict):
        task = {}
    history = state.get("history") or []
    notes = adaptive.get("notes") or []
    plans = practice.get("plans") or []
    if not isinstance(history, list):
        history = []
    lines = [
        "【GrowthMentor 个人成长数据｜原始存储，未重新推断】",
        f"会话：{result.get('session_id', '未知')}",
        f"原有导师会话：{adaptive.get('status', '未知')}",
        f"成长目标：{task.get('goal') or '尚无已保存的目标'}",
        f"成长对话：{len(history)} 轮记录",
        f"成长笔记：{len(notes)} 条",
        f"实践计划：{len(plans)} 项",
        "原有导师数据、用户自述与模型分析均不自动等同于已验证事实。",
    ]
    if adaptive.get("status") == "error":
        lines.append("导师数据读取错误：" + str(adaptive.get("error", "未知错误")))
    if practice.get("status") == "error":
        lines.append("实践数据读取错误：" + str(practice.get("error", "未知错误")))
    if notes:
        lines += ["\n【保存的成长笔记（最多50条）】", json.dumps(notes, ensure_ascii=False, indent=2)]
    if plans:
        lines += ["\n【保存的实践计划（最多30项）】", json.dumps(plans, ensure_ascii=False, indent=2)]
    return "\n".join(lines)
