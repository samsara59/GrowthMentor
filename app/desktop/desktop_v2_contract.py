"""Frozen desktop navigation and future-client interface contracts.

The four primary workspaces stay stable. Knowledge and Data are one asset
center; Evolution and Evaluation are one feedback/RSI center.
"""
from __future__ import annotations

MAIN_WORKSPACES = (
    {"id": "overview", "label": "个人总控", "description": "个人成长驾驶舱、目标概览与今日重点"},
    {"id": "growth", "label": "成长与经验", "description": "个人经历、时间线、优势探索、目标、错题与反思"},
    {"id": "projects", "label": "实践项目", "description": "项目、任务、里程碑与成果证据"},
    {"id": "work", "label": "自主工作", "description": "AI 员工、任务执行、授权与工作流"},
)

ASSET_NAVIGATION = (
    {"id": "knowledge_data", "label": "知识与数据", "description": "知识图书馆、数据中心、Joplin 与外部资料导入"},
    {"id": "skills", "label": "Skill 能力", "description": "Skill 工坊、版本、权限、测试与运行记录"},
    {"id": "evolution", "label": "进化与评测", "description": "统一 RSI、错题反馈、反思关联、数据集与进化历史"},
)

SYSTEM_NAVIGATION = (
    {"id": "settings", "label": "系统设置", "description": "模型与工具、多端设备、同步、隐私、运行审计"},
)

# Internal aliases are not separate navigation entries. They open a relevant
# tab inside one of the canonical work centers.
ROUTE_TO_PAGE = {
    "overview": 0,
    "growth": 1,
    "projects": 2,
    "work": 3,
    "knowledge_data": 4,
    "knowledge": 4,
    "joplin": 4,
    "data_center": 4,
    "books": 4,
    "historical": 4,
    "skills": 5,
    "evolution": 6,
    "rsi": 6,
    "evaluation": 6,
    "feedback": 6,
    "errorbook": 1,
    "ai_staff": 3,
    "audit": 7,
    "model_tools": 7,
    "settings": 7,
}

# Interface contracts are intentionally placeholders until each client is built.
FUTURE_CLIENT_INTERFACES = (
    {
        "id": "wechat_mini_program",
        "name": "微信小程序",
        "technology": "TypeScript / WXML / WXSS",
        "status": "接口预留",
        "scope": "语音、文字、图片采集；成长摘要；提醒与轻量任务",
    },
    {
        "id": "feishu_h5",
        "name": "飞书工作台",
        "technology": "Vue 3 / TypeScript / 飞书开放平台",
        "status": "接口预留",
        "scope": "项目协作、知识、任务、AI 工作台与报告",
    },
    {
        "id": "watchos",
        "name": "Apple Watch",
        "technology": "Swift / SwiftUI",
        "status": "设备待确认",
        "scope": "语音速记、事件、状态与提醒反馈",
    },
    {
        "id": "wear_os",
        "name": "Wear OS",
        "technology": "Kotlin / Jetpack Compose",
        "status": "设备待确认",
        "scope": "语音速记、事件、状态与提醒反馈",
    },
)

NAV_HIGHLIGHT = {
    "knowledge": "knowledge_data",
    "joplin": "knowledge_data",
    "data_center": "knowledge_data",
    "books": "knowledge_data",
    "historical": "knowledge_data",
    "rsi": "evolution",
    "evaluation": "evolution",
    "feedback": "evolution",
    "errorbook": "growth",
    "ai_staff": "work",
    "audit": "settings",
    "model_tools": "settings",
}


def all_navigation_ids() -> tuple[str, ...]:
    return tuple(
        item["id"]
        for group in (MAIN_WORKSPACES, ASSET_NAVIGATION, SYSTEM_NAVIGATION)
        for item in group
    )


def validate_navigation_contract() -> None:
    ids = all_navigation_ids()
    if len(ids) != len(set(ids)):
        raise ValueError("桌面导航 ID 重复")
    if len(MAIN_WORKSPACES) != 4:
        raise ValueError("桌面一级工作空间必须固定为四个")
    if [item["label"] for item in ASSET_NAVIGATION] != ["知识与数据", "Skill 能力", "进化与评测"]:
        raise ValueError("资产区必须使用两个合并中心和 Skill 能力入口")
    if [item["label"] for item in SYSTEM_NAVIGATION] != ["系统设置"]:
        raise ValueError("系统管理只保留系统设置入口")
    missing = set(ids) - set(ROUTE_TO_PAGE)
    if missing:
        raise ValueError(f"桌面导航缺少页面路由：{sorted(missing)}")
    if len(set(ROUTE_TO_PAGE.values())) != 8:
        raise ValueError("V2.2 桌面工作区必须有 8 个页面")
