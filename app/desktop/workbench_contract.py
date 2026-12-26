"""Pure-Python contract for the GrowthMentor P1 unified desktop workbench."""
from __future__ import annotations

NAVIGATION = (
    {"id": "overview", "label": "个人总控", "description": "目标、项目、待处理事项与系统状态"},
    {"id": "cognition", "label": "个人认知", "description": "成长导师、长期目标、实践与经验验证"},
    {"id": "historical_mentors", "label": "历史人物与史料", "description": "历史人物档案、原始著作、毛选专题、史料检索与可验证的方法分析"},
    {"id": "projects", "label": "实践项目", "description": "外部项目是个人认知的实践与验证来源"},
    {"id": "execution", "label": "自主执行", "description": "任务、授权、审计与独立核验"},
    {"id": "evolution", "label": "RSI 进化", "description": "策略、参数与架构的有界自主进化"},
    {"id": "system", "label": "系统状态", "description": "运行环境、模型、注册表与模块完整性"},
)

RSI_PHASES = (
    {"id": "P5", "name": "非参数 RSI", "status": "bounded_autonomous", "scope": "Prompt、RAG、Memory、Context、Skills 的自动反馈、A/B、盲评与低风险发布"},
    {"id": "P6", "name": "参数 RSI", "status": "sandbox_gated", "scope": "质量数据集、LoRA/SFT、独立模型评估；训练与权重部署分离"},
    {"id": "P7", "name": "架构 RSI", "status": "sandbox_gated", "scope": "Agent 职责、拓扑、工具与调度策略的候选沙箱评估；生产热切换阻断"},
)

RSI_LOOP = (
    "自动观察",
    "自动诊断",
    "生成候选",
    "沙箱实验",
    "独立评估",
    "策略门控发布",
    "监测与自动回滚",
)

REQUIRED_PANEL_BINDINGS = {
    "cognition": ("MentorChatPanel", "GoalPlannerPanel", "PracticePanel", "ExperiencePanel"),
    "historical_mentors": ("HistoricalMentorPanel", "MaoRSIPanel"),
    "projects": ("ProjectEventPanel", "ProjectSemanticPanel"),
    "execution": ("AutonomyPanel", "GovernancePanel", "ProfessionalPanel"),
    "evolution": ("AutonomousRSIPanel", "NonparametricRSIPanel", "ParameterRSIPanel", "ArchitectureRSIPanel"),
}


def navigation_ids() -> tuple[str, ...]:
    return tuple(item["id"] for item in NAVIGATION)


def project_summary(projects: list[dict]) -> dict[str, int]:
    """Summarize registry status without inferring project quality."""
    return {
        "total": len(projects),
        "available": sum(bool(item.get("exists")) for item in projects),
        "unavailable": sum(not bool(item.get("exists")) for item in projects),
    }
