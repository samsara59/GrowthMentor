# -*- coding: utf-8 -*-
"""V2.12 page-specific native compositions for the 47 remaining GrowthMentor pages.

The original desktop shell, navigation, V2.10.3 Growth Map, V2.9 priority pages,
and V2.1 repeated-pattern page are deliberately left untouched.
No WebEngine, HTML runtime, database writes, or fabricated business records.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from PySide6.QtCore import Qt, Signal, QRectF, QPointF
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QBrush, QPainterPath, QPolygonF
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QHBoxLayout, QVBoxLayout, QGridLayout,
    QSplitter, QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QLineEdit, QComboBox, QSizePolicy, QTextEdit, QListWidget, QListWidgetItem
)

from app.desktop.gm61_native28_fidelity import FidelityPage28, PAGE_BLUEPRINTS


PAGE_SPECS_212: dict[str, dict[str, Any]] = {
    # Growth & experience — the accepted Growth Map and existing Pattern/Strength/CODE pages are excluded.
    "growth.profile": {
        "kind": "profile", "layout": "profile", "main": "我的动态认知画像",
        "note": "个人事实、经历来源与模型推断分层呈现；候选记录不自动升级为事实",
        "side": "档案来源与可信状态", "list": "个人档案 / 经历索引",
        "inspector": "个人事实检查器", "lower": "经历与证据索引",
        "metrics": True, "table": True, "labels": ["个人信息", "学习阶段", "研究实践", "长期目标"],
        "fields": ["档案 / 经历", "实体类型", "记录时间", "可信状态", "来源引用"]
    },
    "growth.life_timeline": {
        "kind": "multilane", "layout": "full_timeline", "main": "人生阶段与关键经历",
        "note": "按真实事件日期排列；聊天发生时间不替代现实事件时间",
        "side": "阶段与事件详情", "list": "人生事件 / 经历记录",
        "inspector": "事件来源检查器", "lower": "教育、工作、研究与项目多轨事件",
        "metrics": True, "table": True, "labels": ["求学", "工作", "研究", "项目", "成长"],
        "date_keys": ["occurred_at", "event_date", "start_date", "date"],
        "fields": ["事件 / 经历", "轨道", "事件日期", "可信状态", "来源"]
    },
    "growth.work_experience": {
        "kind": "career", "layout": "career", "main": "职业与研究发展路径",
        "note": "阶段、角色、职责和项目成果分开展示；日期缺失时不推断任职区间",
        "side": "职业经历检查器", "list": "工作 / 研究经历",
        "inspector": "角色、职责与成果", "lower": "岗位阶段与项目证据",
        "metrics": True, "table": True, "labels": ["教育基础", "研究训练", "项目实践", "职业方向"],
        "fields": ["经历 / 角色", "实体", "时间", "状态", "来源"]
    },
    "growth.experience_detail": {
        "kind": "evidence_chain", "layout": "evidence_detail", "main": "经历事实与证据链",
        "note": "情境 → 目标 → 行动 → 决策 → 结果；每个结论均需回到原始来源",
        "side": "经历选择与证据", "list": "经历 / 原始资料",
        "inspector": "证据锚点检查器", "lower": "经历拆解与证据定位",
        "metrics": False, "table": True, "labels": ["情境", "目标", "行动", "决策", "结果"],
        "fields": ["证据 / 记录", "类型", "时间", "状态", "来源"]
    },
    "growth.growth_experiment": {
        "kind": "experiment", "layout": "experiment", "main": "成长实验与反馈",
        "note": "假设、行动、观察和独立验证分开记录；计划不代表已经执行",
        "side": "实验目标与观察", "list": "成长目标 / 实验记录",
        "inspector": "实验验证检查器", "lower": "假设—行动—观察—验证",
        "metrics": True, "table": True, "labels": ["提出假设", "设计行动", "执行观察", "收集证据", "独立验证"],
        "fields": ["实验 / 目标", "类型", "时间", "状态", "来源"]
    },
    "growth.knowledge_methods": {
        "kind": "funnel", "layout": "funnel", "main": "方法金字塔与迁移",
        "note": "从来源事实提炼方法，保留适用情境、反例和再次验证记录",
        "side": "方法资产检查器", "list": "方法 / 经验候选",
        "inspector": "方法来源与边界", "lower": "来源、方法与迁移记录",
        "metrics": False, "table": True, "labels": ["来源事实", "问题结构", "解决方案", "可复用方法"],
        "fields": ["方法 / 经验", "类型", "时间", "状态", "来源"]
    },
    "growth.personal_errors": {
        "kind": "error_heatmap", "layout": "heatmap", "main": "个人问题分布与修复闭环",
        "note": "问题记录、根因、修正规则、回归结果和复发情况分别呈现",
        "side": "错题与根因检查器", "list": "个人问题 / 复发记录",
        "inspector": "问题证据与回归", "lower": "问题记录与修正规则",
        "metrics": True, "table": True, "labels": ["症状", "证据", "根因", "修复", "回归"],
        "fields": ["问题 / 症状", "类型", "时间", "状态", "来源"]
    },
    "growth.personal_reflections": {
        "kind": "reflection_trend", "layout": "trend", "main": "个人反思与改进轨迹",
        "note": "事实、判断、行动和后续验证分层；不将模型推断写成个人结论",
        "side": "反思记录检查器", "list": "反思 / 行动记录",
        "inspector": "反思来源与后续验证", "lower": "反思记录与改进行动",
        "metrics": False, "table": True, "labels": ["事实", "判断", "行动", "反馈", "再验证"],
        "fields": ["反思 / 行动", "类型", "时间", "状态", "来源"]
    },

    # Projects — project timeline, risk matrix, and deliverable gallery are preserved from V2.10/V2.9.
    "projects.project_overview": {
        "kind": "portfolio", "layout": "project_dashboard", "main": "项目组合与阶段状态",
        "note": "项目名称、状态与阶段以真实项目登记为准；没有项目数据时保留空状态",
        "side": "项目组合检查器", "list": "项目目录",
        "inspector": "项目目标与来源", "lower": "项目组合清单与资源",
        "metrics": True, "table": True, "labels": ["进行中", "规划中", "待验证", "已交付"],
        "fields": ["项目", "项目类型", "更新时间", "状态", "来源"]
    },
    "projects.project_charter": {
        "kind": "vertical_steps", "layout": "intake", "main": "项目问题定义与立项",
        "note": "从现实问题、价值假设、可行性和边界形成立项依据；流程示意不代表已批准",
        "side": "立项信息与约束", "list": "立项候选 / 需求来源",
        "inspector": "问题定义与证据", "lower": "立项审查路径",
        "metrics": False, "table": True, "labels": ["问题识别", "价值假设", "范围边界", "可行性", "立项评估"],
        "fields": ["立项记录", "类型", "时间", "状态", "来源"]
    },
    "projects.project_command": {
        "kind": "command", "layout": "command", "main": "单项目指挥中心",
        "note": "围绕一个项目汇总目标、范围、任务、决策、风险和交付；跨项目内容不混入",
        "side": "项目上下文与负责人", "list": "项目关联记录",
        "inspector": "项目详情检查器", "lower": "任务、决策、风险与成果",
        "metrics": True, "table": True, "labels": ["目标与范围", "任务里程碑", "决策风险", "成果证据"],
        "fields": ["项目记录", "类型", "时间", "状态", "来源"]
    },
    "projects.project_tasks": {
        "kind": "gantt", "layout": "gantt", "main": "任务依赖与里程碑计划",
        "note": "只有真实起止日期和依赖关系才绘制甘特条；未确认日期保持空白",
        "side": "任务与里程碑", "list": "任务 / 里程碑记录",
        "inspector": "负责人、依赖与验收", "lower": "任务计划与验收标准",
        "metrics": True, "table": True, "labels": ["待安排", "执行中", "待验收", "已完成"],
        "fields": ["任务 / 里程碑", "类型", "起止日期", "状态", "来源"]
    },
    "projects.project_decisions": {
        "kind": "decision_log", "layout": "decision_detail", "main": "项目决策与方案权衡",
        "note": "候选方案、证据、风险、取舍和复核条件并列展示",
        "side": "决策详情与证据", "list": "决策记录",
        "inspector": "方案依据与复核条件", "lower": "备选方案与决策记录",
        "metrics": False, "table": True, "labels": ["问题", "备选方案", "证据", "取舍", "复核"],
        "fields": ["决策 / 方案", "类型", "时间", "状态", "来源"]
    },
    "projects.project_evidence": {
        "kind": "evidence_reader", "layout": "reader", "main": "项目资料与证据库",
        "note": "目录、文件记录和原始证据定位分开；不复制知识库的原始内容",
        "side": "项目来源与文件", "list": "项目资料 / 实验记录",
        "inspector": "原始证据与版本", "lower": "来源文件与证据锚点",
        "metrics": False, "table": True, "labels": ["项目文档", "实验记录", "会议记录", "交付证据"],
        "fields": ["资料 / 证据", "类型", "时间", "状态", "来源"]
    },
    "projects.project_errors": {
        "kind": "error_loop", "layout": "errorbook", "main": "项目问题与回归闭环",
        "note": "聚焦项目中的失败实例、根因、修正规则、回归与复发",
        "side": "问题记录与根因", "list": "项目错题 / 缺陷",
        "inspector": "修复与回归证据", "lower": "问题、根因、修复与测试",
        "metrics": True, "table": True, "labels": ["发现", "定位", "修复", "回归", "防复发"],
        "fields": ["问题 / 缺陷", "类型", "时间", "状态", "来源"]
    },
    "projects.project_reflections": {
        "kind": "retrospective", "layout": "reflection", "main": "项目阶段复盘与经验",
        "note": "目标、实际结果、关键决策和后续调整对应具体项目及来源",
        "side": "项目复盘记录", "list": "阶段反思 / 复盘",
        "inspector": "经验与证据检查器", "lower": "复盘结论与后续行动",
        "metrics": False, "table": True, "labels": ["目标回顾", "结果差异", "关键决策", "改进行动"],
        "date_keys": ["reflection_date", "reviewed_at", "occurred_at", "created_at", "timestamp"],
        "fields": ["复盘记录", "类型", "时间", "状态", "来源"]
    },
    "projects.cross_project_experience": {
        "kind": "cross_network", "layout": "network", "main": "跨项目经验迁移网络",
        "note": "只有明确来源和适用情境的经验才建立迁移关系；未经验证的项目不连线",
        "side": "跨项目经验检查器", "list": "项目与经验来源",
        "inspector": "迁移条件与反例", "lower": "跨项目经验候选",
        "metrics": False, "table": True, "labels": ["项目来源", "共性问题", "方法候选", "适用边界"],
        "fields": ["经验 / 项目", "类型", "时间", "状态", "来源"]
    },

    # Autonomous work — AI employees remains the approved V2.10.3 custom page.
    "autonomous.task_center": {
        "kind": "task_queue", "layout": "taskcenter", "main": "任务调度队列",
        "note": "按权威任务状态分组；未接入的任务队列显示为空，不生成演示任务",
        "side": "任务详情与来源", "list": "任务 / 触发记录",
        "inspector": "任务负责人、截止时间与状态", "lower": "任务队列与执行来源",
        "metrics": False, "table": True, "labels": ["用户任务", "定时任务", "事件任务", "知识整理"],
        "fields": ["任务", "类型", "时间", "状态", "来源"]
    },
    "autonomous.workflow_designer": {
        "kind": "workflow_dag", "layout": "workflow", "main": "工作流节点与依赖设计",
        "note": "节点、条件分支和失败恢复属于流程设计；未运行时不显示执行成功",
        "side": "节点配置与约束", "list": "已登记工作流",
        "inspector": "输入、输出与权限", "lower": "流程定义与运行记录",
        "metrics": False, "table": True, "labels": ["输入", "规划", "分支", "执行", "验证", "交付"],
        "fields": ["工作流 / 节点", "类型", "时间", "状态", "来源"]
    },
    "autonomous.live_execution": {
        "kind": "execution_console", "layout": "live", "main": "实时执行与阻塞监控",
        "note": "只显示真实 run_id、节点状态和执行日志；没有运行记录时不生成在线状态",
        "side": "当前运行与阻塞", "list": "执行实例 / run_id",
        "inspector": "执行上下文与错误", "lower": "运行事件与恢复记录",
        "metrics": True, "table": True, "labels": ["任务输入", "计划拆解", "角色调度", "执行观察", "质量检查", "结果交付"],
        "fields": ["运行 / 节点", "类型", "时间", "状态", "运行标识 / 来源"]
    },
    "autonomous.execution_trace": {
        "kind": "waterfall", "layout": "waterfall", "main": "工具调用与执行时间瀑布",
        "note": "按真实开始时间、结束时间和工具事件排序；聊天文本不冒充工具调用",
        "side": "调用详情与参数", "list": "工具调用 / 事件",
        "inspector": "输入输出与耗时", "lower": "执行轨迹与原始日志",
        "metrics": False, "table": True, "labels": ["调度", "工具调用", "返回", "校验", "交付"],
        "fields": ["调用 / 事件", "工具", "时间", "状态", "来源"]
    },
    "autonomous.quality_recovery": {
        "kind": "recovery", "layout": "recovery", "main": "质量检查与异常恢复",
        "note": "故障、隔离、根因、修复、回归和恢复证据分开呈现",
        "side": "异常与恢复证据", "list": "失败实例 / 恢复记录",
        "inspector": "错误、重试与回滚", "lower": "质量门与恢复流程",
        "metrics": True, "table": True, "labels": ["输入错误", "工具错误", "模型错误", "质量失败", "环境故障"],
        "fields": ["异常 / 恢复", "类型", "时间", "状态", "来源"]
    },
    "autonomous.delivery_center": {
        "kind": "deliverable_gallery", "layout": "gallery", "main": "工作成果与交付中心",
        "note": "区分生成中、待审核和已验收；不存在的文件不生成预览缩略图",
        "side": "交付检查器", "list": "文档 / 分析 / 文件",
        "inspector": "版本、验收与来源", "lower": "交付清单与验收证据",
        "metrics": True, "table": True, "labels": ["文档", "数据分析", "可视化", "代码 / 工程"],
        "fields": ["成果 / 文件", "类型", "时间", "状态", "来源"]
    },

    # Knowledge & data — library remains the approved V2.10.3 custom page.
    "knowledge_data.knowledge_overview": {
        "kind": "knowledge_map", "layout": "knowledge", "main": "知识资产分类与关系",
        "note": "知识、来源、证据和方法分层；没有来源依据的知识关系不连线",
        "side": "知识资产检查器", "list": "知识 / 来源目录",
        "inspector": "来源、版本与可信状态", "lower": "知识资产与来源清单",
        "metrics": True, "table": True, "labels": ["来源", "知识", "方法", "证据", "项目"],
        "fields": ["知识 / 资产", "类型", "时间", "状态", "来源"]
    },
    "knowledge_data.data_source_catalog": {
        "kind": "source_catalog", "layout": "source_catalog", "main": "数据来源注册与目录",
        "note": "来源文件、授权范围、解析状态和版本分别记录",
        "side": "来源详情与权限", "list": "来源注册表",
        "inspector": "文件指纹、版本与授权", "lower": "来源清单与解析状态",
        "metrics": True, "table": True, "labels": ["文件", "数据库", "聊天导出", "外部连接"],
        "fields": ["来源", "类型", "更新时间", "状态", "来源标识"]
    },
    "knowledge_data.ingestion_workbench": {
        "kind": "ingestion", "layout": "ingestion", "main": "多格式数据导入工作台",
        "note": "来源登记、解析、抽取、质量检查和入库是独立阶段；没有运行日志不显示完成",
        "side": "导入任务与质量门", "list": "导入批次 / 来源",
        "inspector": "解析配置与错误", "lower": "导入流水线与结果",
        "metrics": True, "table": True, "labels": ["来源注册", "格式识别", "内容解析", "结构抽取", "质量检查", "入库登记"],
        "fields": ["导入 / 文件", "格式", "时间", "状态", "来源"]
    },
    "knowledge_data.theory_history": {
        "kind": "theory_matrix", "layout": "theory", "main": "理论、人物与历史研究对照",
        "note": "观点、原始文献、时代背景和反例并列；摘要不能替代原文",
        "side": "理论与人物检查器", "list": "理论 / 文献记录",
        "inspector": "原文锚点与观点", "lower": "理论对照与来源索引",
        "metrics": False, "table": True, "labels": ["理论", "作者 / 人物", "原始观点", "历史背景", "反例"],
        "fields": ["理论 / 观点", "作者", "时间", "状态", "来源"]
    },
    "knowledge_data.evidence_center": {
        "kind": "evidence_chain", "layout": "evidence", "main": "统一证据中心",
        "note": "主张、原文摘录、文件位置、哈希和验证状态必须保持可追溯",
        "side": "证据锚点检查器", "list": "主张 / 证据卡",
        "inspector": "原文位置、哈希与状态", "lower": "证据链与来源文件",
        "metrics": True, "table": True, "labels": ["主张", "证据片段", "原文位置", "来源文件"],
        "fields": ["主张 / 证据", "类型", "时间", "状态", "来源"]
    },
    "knowledge_data.lineage_quality": {
        "kind": "lineage", "layout": "lineage", "main": "数据质量与来源血缘",
        "note": "只绘制具有明确 source_id / parent_id 的血缘关系；未知关系保持独立",
        "side": "质量与血缘检查器", "list": "来源 / 解析记录",
        "inspector": "文件指纹与质量问题", "lower": "解析质量与数据来源",
        "metrics": True, "table": True, "labels": ["原始来源", "解析结果", "结构化数据", "质量报告"],
        "fields": ["数据资产", "类型", "时间", "质量状态", "来源"]
    },

    # Skill capabilities — Skill registry remains the approved V2.9 custom page.
    "skills.skill_overview": {
        "kind": "skill_map", "layout": "skill_overview", "main": "Skill 能力分类与复用关系",
        "note": "仅展示真实注册的 Skill、授权员工和项目关联；空注册表不生成假节点",
        "side": "能力覆盖与授权", "list": "Skill / 能力目录",
        "inspector": "依赖、适用范围与来源", "lower": "能力分类与项目映射",
        "metrics": True, "table": True, "labels": ["发现", "研究", "设计", "执行", "验证", "交付"],
        "fields": ["Skill / 能力", "领域", "版本", "状态", "来源"]
    },
    "skills.skill_workshop": {
        "kind": "skill_builder", "layout": "workshop", "main": "Skill 需求与构建工作台",
        "note": "按需求、复用检索、规格设计、沙箱测试和版本评审组织构建；不把员工组织树误作 Skill 构建流程",
        "side": "Skill 规格与依赖", "list": "已登记 Skill / 构建需求",
        "inspector": "输入输出与权限边界", "lower": "构建路径与历史记录",
        "metrics": False, "table": True, "labels": ["需求定义", "复用检索", "规格设计", "沙箱测试", "版本评审"],
        "fields": ["Skill / 需求", "类型", "时间", "状态", "来源"]
    },
    "skills.skill_sandbox": {
        "kind": "sandbox_matrix", "layout": "sandbox", "main": "Skill 沙箱与权限测试",
        "note": "测试未执行时保持 NOT_RUN；不从界面示意推断 PASS 或授权成功",
        "side": "测试环境与权限", "list": "测试用例 / 执行记录",
        "inspector": "输入、输出与失败原因", "lower": "测试矩阵与回归结果",
        "metrics": True, "table": True, "labels": ["导入", "权限", "输入校验", "执行隔离", "输出检查"],
        "fields": ["测试 / 用例", "环境", "时间", "结果", "来源"]
    },
    "skills.skill_quality": {
        "kind": "quality_waterfall", "layout": "quality", "main": "Skill 执行质量与调用表现",
        "note": "时延、成功率和输出质量只从真实 run_id 与独立评测读取",
        "side": "运行质量检查器", "list": "Skill 运行 / 评测",
        "inspector": "调用轨迹与指标来源", "lower": "运行记录与质量指标",
        "metrics": True, "table": True, "labels": ["调用", "执行", "输出", "评测", "反馈"],
        "fields": ["Skill 运行", "类型", "时间", "状态", "运行标识"]
    },
    "skills.skill_errors": {
        "kind": "error_loop", "layout": "skill_error", "main": "Skill 失败样本与修复闭环",
        "note": "保留失败 run_id、错误症状、根因假设、修正规则和复测结果",
        "side": "失败样本与根因", "list": "Skill 错误 / 回归记录",
        "inspector": "失败证据与复测", "lower": "错误分类与修复历史",
        "metrics": True, "table": True, "labels": ["失败", "定位", "修复", "复测", "防复发"],
        "fields": ["错误 / 失败样本", "类型", "时间", "状态", "运行标识 / 来源"]
    },
    "skills.skill_reflections": {
        "kind": "retrospective", "layout": "skill_reflection", "main": "Skill 经验反思与迁移",
        "note": "将实际运行问题、原因假设、改进和复测证据关联到具体 Skill 版本",
        "side": "反思与来源", "list": "Skill 反思 / 反馈",
        "inspector": "适用边界与后续验证", "lower": "反思记录与改进轨迹",
        "metrics": False, "table": True, "labels": ["运行事实", "问题分析", "改进方案", "复测验证"],
        "date_keys": ["reflection_date", "reviewed_at", "occurred_at", "created_at", "timestamp"],
        "fields": ["反思 / 反馈", "类型", "时间", "状态", "来源"]
    },
    "skills.skill_versions": {
        "kind": "version_graph", "layout": "version", "main": "Skill 版本、发布与回滚",
        "note": "版本节点必须来自真实 Registry；未登记版本不生成分支和发布状态",
        "side": "版本与发布检查器", "list": "Skill 版本 / 评测",
        "inspector": "版本差异、评测与回滚", "lower": "版本记录与质量门",
        "metrics": True, "table": True, "labels": ["候选", "测试", "评测", "发布", "回滚"],
        "fields": ["版本 / 发布", "类型", "时间", "状态", "来源"]
    },

    # RSI
    "rsi.rsi_overview": {
        "kind": "rsi_loop", "layout": "rsi", "main": "RSI 观察—诊断—实验—评测闭环",
        "note": "观察、根因、候选、独立评测和发布必须有运行证据；闭环示意不代表已完成",
        "side": "RSI 当前周期", "list": "循环 / 评测记录",
        "inspector": "周期证据与状态", "lower": "RSI 周期与发布记录",
        "metrics": True, "table": True, "labels": ["观察", "诊断", "候选", "独立评测", "发布决策", "监测与回滚"],
        "fields": ["RSI 周期", "域", "时间", "状态", "来源"]
    },
    "rsi.cross_domain_feedback": {
        "kind": "feedback_matrix", "layout": "feedback", "main": "跨域反馈与经验回流",
        "note": "按个人成长、实践项目和 Skill 能力分轨呈现真实反馈；反馈不等于模型能力已经提升",
        "side": "跨域反馈检查器", "list": "反馈 / 错题 / 反思",
        "inspector": "反馈来源与验证状态", "lower": "跨域反馈时间流与引用",
        "metrics": True, "table": True, "labels": ["个人成长", "实践项目", "Skill 能力"],
        "date_keys": ["feedback_at", "submitted_at", "occurred_at", "created_at", "timestamp"],
        "fields": ["反馈 / 问题", "业务域", "时间", "状态", "来源"]
    },
    "rsi.root_cause": {
        "kind": "fishbone", "layout": "root", "main": "根因树与证据关系",
        "note": "因果边必须由证据支持；相关性、时间先后和模型猜测不能直接标为根因",
        "side": "根因与反证检查器", "list": "症状 / 根因候选",
        "inspector": "支持证据、反证与置信边界", "lower": "根因候选与验证记录",
        "metrics": False, "table": True, "labels": ["现象", "直接原因", "系统原因", "证据", "反证"],
        "fields": ["根因 / 症状", "类型", "时间", "状态", "来源"]
    },
    "rsi.evolution_tracks": {
        "kind": "track_gantt", "layout": "tracks", "main": "多轨持续改进与版本演化",
        "note": "数据、模型、Skill、Prompt 等轨道区分候选、接受、回滚和未验证",
        "side": "候选状态与轨道", "list": "进化 / 变更记录",
        "inspector": "候选依据与独立评测", "lower": "多轨变更时间线",
        "metrics": True, "table": True, "labels": ["数据", "模型", "Skill", "Prompt", "工作流"],
        "fields": ["候选 / 变更", "轨道", "时间", "状态", "来源"]
    },
    "rsi.independent_eval": {
        "kind": "evaluation_matrix", "layout": "evaluation", "main": "独立评测与冻结基准",
        "note": "冻结数据、样本量、指标和可复现版本分开记录；开发集指标不能替代 Holdout",
        "side": "评测协议与结果", "list": "评测批次 / 结果",
        "inspector": "数据集、代码与模型版本", "lower": "评测指标与回归明细",
        "metrics": True, "table": True, "labels": ["TRAIN", "VALIDATION", "HOLDOUT"],
        "fields": ["评测 / 批次", "数据集", "时间", "结果", "来源"]
    },
    "rsi.release_rollback": {
        "kind": "release_timeline", "layout": "release", "main": "发布观察与回滚轨迹",
        "note": "只有发布事件、质量门和恢复证据齐全时才标记发布或回滚成功",
        "side": "发布与回滚检查器", "list": "发布 / 回滚事件",
        "inspector": "版本、质量门与恢复证据", "lower": "版本发布与观察记录",
        "metrics": True, "table": True, "labels": ["候选", "评测", "发布", "观察", "回滚"],
        "date_keys": ["released_at", "rolled_back_at", "observed_at", "occurred_at", "created_at", "timestamp"],
        "fields": ["发布 / 版本", "类型", "时间", "状态", "来源"]
    },

    # System settings
    "settings.system_status": {
        "kind": "system_topology", "layout": "system", "main": "本地运行服务与资源状态",
        "note": "服务在线状态必须来自实时探测；未探测的服务显示未知而非在线",
        "side": "服务状态检查器", "list": "服务 / 资源清单",
        "inspector": "版本、端口与健康检查", "lower": "服务状态与诊断记录",
        "metrics": True, "table": True, "labels": ["桌面应用", "本地模型", "数据服务", "任务执行", "备份"],
        "fields": ["服务 / 资源", "类型", "探测时间", "状态", "来源"]
    },
    "settings.model_gateway": {
        "kind": "model_routing", "layout": "model", "main": "本地与云端模型路由",
        "note": "模型路由定义与实际 API 授权、连通性、调用状态分开显示",
        "side": "模型路由与连接检查", "list": "模型 / 路由配置",
        "inspector": "模型版本、端点与权限", "lower": "模型路由与调用记录",
        "metrics": False, "table": True, "labels": ["本地 GPU", "本地 CPU", "云端 API", "备用路由"],
        "fields": ["模型 / 路由", "通道", "时间", "状态", "来源"]
    },
    "settings.tool_connectors": {
        "kind": "connector_topology", "layout": "connectors", "main": "MCP 与工具连接器拓扑",
        "note": "工具注册、连接状态、授权范围和可执行权限分别核验",
        "side": "连接器与权限检查", "list": "工具 / 连接器目录",
        "inspector": "工具 Schema 与授权", "lower": "连接器登记与调用记录",
        "metrics": False, "table": True, "labels": ["本地工具", "MCP 服务", "外部连接", "权限检查"],
        "fields": ["工具 / 连接器", "类型", "时间", "状态", "来源"]
    },
    "settings.device_sync": {
        "kind": "device_sync", "layout": "device", "main": "多端设备与同步状态",
        "note": "设备在线与同步成功必须由连接记录确认；未连接终端不绘制为在线",
        "side": "设备与同步检查器", "list": "设备 / 同步事件",
        "inspector": "设备身份、时间与状态", "lower": "同步记录与冲突处理",
        "metrics": True, "table": True, "labels": ["桌面端", "移动端", "消息入口", "云端同步"],
        "fields": ["设备 / 同步", "类型", "时间", "状态", "来源"]
    },
    "settings.system_logs": {
        "kind": "log_waterfall", "layout": "logs", "main": "系统事件与诊断日志",
        "note": "按原始事件时间排序；错误、警告和恢复状态均保留来源引用",
        "side": "日志详情与诊断", "list": "系统日志 / 错误事件",
        "inspector": "错误堆栈与来源", "lower": "系统事件与回归记录",
        "metrics": False, "table": True, "labels": ["信息", "警告", "错误", "恢复"],
        "fields": ["日志 / 事件", "级别", "时间", "状态", "来源"]
    },
}


PALETTE = {
    "green": "#168653", "forest": "#123F31", "mint": "#EAF6EE",
    "line": "#E4ECE6", "ink": "#19372B", "muted": "#718279",
    "blue": "#4D9BB6", "purple": "#8A75C9", "amber": "#D99A3E",
    "rose": "#D97791", "teal": "#55A7A0", "soft": "#F8FBF8",
}
# V2.13: every remaining route is bound to an explicit HTML composition family.
# The visual contract is used for layout semantics only; record values still come from the local read-only data contract.
PAGE_HTML_LAYOUTS_213: dict[str, str] = {
    page_id: spec["layout"] for page_id, spec in PAGE_SPECS_212.items()
}


PAGE_STYLE_212 = r"""
QWidget[gm212Page="true"] { background:#F7F8F3; color:#19372B; }
QFrame#gm212Panel { background:#FFFFFF; border:1px solid #E4ECE6; border-radius:12px; }
QFrame#gm212PanelHeader { background:#F7F8F3; border:0; }
QLabel#gm212Title { color:#1D4D37; font-size:12px; font-weight:750; }
QLabel#gm212Note { color:#829188; font-size:9px; }
QLabel#gm212MetricLabel { color:#7C8D82; font-size:9px; }
QLabel#gm212MetricValue { color:#176B49; font-size:19px; font-weight:800; }
QLabel#gm212MetricNote { color:#96A39A; font-size:8px; }
QFrame#gm212Metric { background:#FFFFFF; border:1px solid #E4ECE6; border-radius:9px; }
QLineEdit#gm212Search, QComboBox#gm212Filter {
 background:#FFFFFF; border:1px solid #DFE9E1; border-radius:8px;
 padding:7px 9px; color:#315344; font-size:10px;
}
QTableWidget#gm212Table {
 background:#FFFFFF; alternate-background-color:#F7FAF7;
 border:1px solid #E5EDE7; border-radius:8px; gridline-color:#EDF2EE;
 color:#315344; font-size:10px;
}
QHeaderView::section { background:#EEF6F0; color:#4C6C59; border:0; padding:7px; font-size:9px; font-weight:700; }
QTextEdit#gm212Reader { background:#FBFDFB; border:1px solid #E4ECE6; border-radius:8px; color:#365A46; font-size:10px; }
QPushButton#gm212Chip { background:#F0F7F2; border:1px solid #DFECE2; border-radius:12px; color:#527563; padding:5px 9px; font-size:9px; }
QPushButton#gm212Chip:checked { background:#DFF1E5; border-color:#B9DCC5; color:#087B50; font-weight:700; }
"""


def _panel212(title: str, note: str = "") -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("gm212Panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(12, 10, 12, 10)
    layout.setSpacing(7)
    heading = QLabel(title)
    heading.setObjectName("gm212Title")
    layout.addWidget(heading)
    if note:
        caption = QLabel(note)
        caption.setObjectName("gm212Note")
        caption.setWordWrap(True)
        layout.addWidget(caption)
    return frame, layout


def _date_value(row: dict, keys=None) -> str:
    ordered = tuple(keys) if keys else ("occurred_at", "start_date", "date", "created_at", "timestamp", "time", "updated_at")
    for key in ordered:
        value = row.get(key)
        if value:
            return str(value)
    return ""


def _has_date(row: dict) -> bool:
    return bool(_date_value(row))


def _parse_datetime(value: object):
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
        return parsed
    except ValueError:
        for pattern in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m", "%Y/%m"):
            try:
                return datetime.strptime(text[:10], pattern)
            except ValueError:
                continue
    return None


class PageDiagram212(QWidget):
    """Native QPainter visual primitives. Diagram labels describe structure, not fabricated state."""
    selected = Signal(int)

    def __init__(self, kind: str, labels: list[str], note: str = "", parent=None, date_keys=None):
        super().__init__(parent)
        self.kind = kind
        self.labels = list(labels)
        self.note = note
        self.date_keys = tuple(date_keys) if date_keys else None
        self.records: list[dict] = []
        self.hit_regions: list[tuple[QRectF, int]] = []
        self.setMinimumHeight(245)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def set_records(self, records: list[dict]):
        self.records = list(records or [])
        self.update()

    def _pen(self, color: str, width: float = 1.0, style=Qt.PenStyle.SolidLine):
        return QPen(QColor(color), width, style)

    def _box(self, p: QPainter, rect: QRectF, text: str, fill="#F0F7F2", edge="#D8E9DD", color="#315B43", size=9):
        p.setPen(self._pen(edge, 1))
        p.setBrush(QColor(fill))
        p.drawRoundedRect(rect, 8, 8)
        p.setPen(QColor(color))
        font = QFont("Microsoft YaHei", size)
        font.setBold(True)
        p.setFont(font)
        p.drawText(rect.adjusted(5, 4, -5, -4), Qt.AlignmentFlag.AlignCenter, text)

    def _line(self, p: QPainter, a: QPointF, b: QPointF, color="#A9CDB5", width=1.5, dashed=False):
        p.setPen(self._pen(color, width, Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine))
        p.drawLine(a, b)

    def _text(self, p: QPainter, x: float, y: float, text: str, color="#718279", size=8, align=Qt.AlignmentFlag.AlignLeft):
        p.setPen(QColor(color))
        p.setFont(QFont("Microsoft YaHei", size))
        p.drawText(QRectF(x, y, max(80, self.width() - x - 8), 18), align, text)

    def _empty(self, p: QPainter, message="等待可核验的真实记录"):
        p.setPen(QColor("#9AA79F"))
        p.setFont(QFont("Microsoft YaHei", 10))
        p.drawText(self.rect().adjusted(18, 18, -18, -18), Qt.AlignmentFlag.AlignCenter, message)

    def _pipeline(self, p, w, h):
        n = max(1, len(self.labels))
        gap = 12
        left, right = 22, w - 22
        bw = max(75, (right - left - gap * (n - 1)) / n)
        y = h * .34
        for i, name in enumerate(self.labels):
            x = left + i * (bw + gap)
            if i:
                self._line(p, QPointF(x - gap + 1, y + 28), QPointF(x - 3, y + 28), "#9BC7A8", 1.6)
            fill = ("#EAF6EE", "#F0F5F8", "#FCF6EA")[i % 3]
            edge = ("#D5E9DC", "#DCE8ED", "#F0E5D2")[i % 3]
            self._box(p, QRectF(x, y, bw, 58), f"{i+1:02d}  {name}", fill, edge, size=8)
            self._text(p, x, y + 65, "流程定义 / 非执行状态", "#92A198", 7)

    def _timeline(self, p, w, h):
        lanes = self.labels[:6] or ["事件"]
        lane_names = lanes + ["未分类"]
        top, left, right = 28, 118, w - 28
        row_h = max(30, (h - 66) / len(lane_names))
        dated = []
        for idx, row in enumerate(self.records):
            dt = _parse_datetime(_date_value(row, self.date_keys))
            if dt is not None:
                dated.append((idx, row, dt))
        dated.sort(key=lambda item: item[2])
        for i, lane in enumerate(lane_names):
            y = top + i * row_h
            p.setPen(QColor("#E6EEE8"))
            p.drawLine(100, int(y + 17), int(right), int(y + 17))
            self._text(p, 12, y + 8, lane, "#527563", 8)
        if not dated:
            policy_note = "暂无符合本页日期规则的真实记录"
            self._empty(p, policy_note)
            return

        def lane_terms(label: str):
            value = label.casefold().replace(" ", "")
            if "个人成长" in value or value in {"成长", "个人"}:
                return ("成长", "个人", "反思", "经验", "目标", "学习")
            if "实践项目" in value or "项目" in value:
                return ("项目", "实践", "工程", "交付", "开发", "project")
            if "skill" in value or "能力" in value:
                return ("skill", "技能", "能力", "工具", "调用")
            if "求学" in value or "教育" in value:
                return ("教育", "求学", "学校", "本科", "硕士", "博士", "学习阶段")
            if "工作" in value or "职业" in value:
                return ("工作", "岗位", "任职", "职业", "雇佣")
            if "研究" in value or "科研" in value:
                return ("研究", "科研", "论文", "实验", "学术")
            return (label.casefold(),)

        for j, (idx, row, dt) in enumerate(dated[:64]):
            text = " ".join(str(row.get(k, "")) for k in (
                "_entity_type", "event_type", "category", "experience_type", "workspace",
                "domain", "business_domain", "_workspace", "_domain", "title", "name"
            )).casefold().replace(" ", "")
            lane_idx = len(lanes)
            for candidate, label in enumerate(lanes):
                if any(term.replace(" ", "") in text for term in lane_terms(label)):
                    lane_idx = candidate
                    break
            y = top + lane_idx * row_h + 17
            if len(dated) == 1 or dated[-1][2] == dated[0][2]:
                x = (left + right) / 2
            else:
                span = (dated[-1][2] - dated[0][2]).total_seconds()
                x = left + ((dt - dated[0][2]).total_seconds() / span) * (right - left)
            # Same-time events remain on the same time coordinate and are vertically separated.
            y += (j % 3 - 1) * 5
            color = [PALETTE["blue"], PALETTE["green"], PALETTE["purple"], PALETTE["amber"], PALETTE["teal"], PALETTE["rose"]][lane_idx % 6]
            p.setPen(self._pen("#FFFFFF", 1.5)); p.setBrush(QColor(color))
            p.drawEllipse(QPointF(x, y), 5.5, 5.5)
            self.hit_regions.append((QRectF(x-9, y-9, 18, 18), idx))
            if j % 2 == 0:
                title = str(row.get("title") or row.get("name") or "事件")[:10]
                self._text(p, x - 35, y + 7, title, "#73877A", 7, Qt.AlignmentFlag.AlignHCenter)

        first, last = dated[0][2], dated[-1][2]
        self._text(p, left, h - 20, first.strftime("%Y-%m-%d"), "#92A198", 7)
        self._text(p, right - 86, h - 20, last.strftime("%Y-%m-%d"), "#92A198", 7, Qt.AlignmentFlag.AlignRight)
        self._text(p, left + (right-left)*.40, h - 20, "按真实时间映射；未归类事件进入独立轨道", "#92A198", 7)

    def _career(self, p, w, h):
        left, right = 48, w - 48
        y0, y1 = h * .68, h * .30
        path = QPainterPath(QPointF(left, y0))
        path.cubicTo(w*.25, h*.55, w*.30, h*.80, w*.48, h*.50)
        path.cubicTo(w*.65, h*.22, w*.78, h*.55, right, y1)
        p.setPen(self._pen("#65B78A", 3)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawPath(path)
        for i, label in enumerate(self.labels[:5]):
            t = i / max(1, min(5, len(self.labels)) - 1)
            x = left + t * (right - left)
            y = y0 - (y0-y1) * t - (28 if i % 2 else 0)
            p.setPen(self._pen("#FFFFFF", 2)); p.setBrush(QColor([PALETTE["blue"], PALETTE["green"], PALETTE["purple"], PALETTE["amber"]][i%4]))
            p.drawEllipse(QPointF(x, y), 7, 7)
            self._text(p, x - 45, y + 13, label, "#527563", 8, Qt.AlignmentFlag.AlignHCenter)
        self._text(p, 18, h-20, "阶段位置为发展路径结构示意；实际经历以日期和来源记录为准", "#92A198", 7)

    def _funnel(self, p, w, h):
        widths = [w*.72, w*.60, w*.47, w*.34]
        colors = ["#DDF0E3", "#BFE3CC", "#8BCBA4", "#26945F"]
        for i, (label, width, color) in enumerate(zip(self.labels[:4], widths, colors)):
            y = 24 + i * (h - 68) / 4
            x = (w - width) / 2
            poly = QPolygonF([
                QPointF(x, y), QPointF(x+width, y),
                QPointF(x+width-width*.10, y+42), QPointF(x+width*.10, y+42)
            ])
            p.setPen(self._pen("#FFFFFF", 1)); p.setBrush(QColor(color)); p.drawPolygon(poly)
            p.setPen(QColor("#24563B" if i < 3 else "#FFFFFF"))
            p.setFont(QFont("Microsoft YaHei", 9))
            p.drawText(QRectF(x, y+8, width, 26), Qt.AlignmentFlag.AlignCenter, label)
        self._text(p, 20, h-18, "从原始来源逐层提炼；层级不代表自动验证通过", "#92A198", 7)

    def _matrix(self, p, w, h):
        rows = self.labels[:6] or ["记录"]
        cols = ["来源", "证据", "状态", "复核"]
        left, top = 110, 42
        cell_w = (w-left-24)/len(cols)
        cell_h = max(28, (h-top-28)/len(rows))
        for j, col in enumerate(cols):
            self._text(p, left+j*cell_w, 18, col, "#527563", 8, Qt.AlignmentFlag.AlignHCenter)
        for i, row in enumerate(rows):
            y = top+i*cell_h
            self._text(p, 14, y+7, row, "#527563", 8)
            for j in range(len(cols)):
                rect = QRectF(left+j*cell_w+3, y, cell_w-6, cell_h-4)
                p.setPen(self._pen("#E2EBE4", 1)); p.setBrush(QColor("#F8FBF8"))
                p.drawRoundedRect(rect, 4, 4)
                p.setPen(QColor("#A1ADA4")); p.setFont(QFont("Microsoft YaHei", 7))
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "待核验")

    def _network(self, p, w, h):
        labels = self.labels[:8] or ["来源", "证据", "方法", "应用"]
        cx, cy = w * .50, h * .50
        rx, ry = min(w * .32, 420), min(h * .30, 150)
        colors = [PALETTE["blue"], PALETTE["green"], PALETTE["amber"], PALETTE["purple"], PALETTE["teal"], PALETTE["rose"], PALETTE["forest"], PALETTE["soft"]]
        hub_titles = {
            "cross_network": "经验迁移", "knowledge_map": "知识资产",
            "skill_map": "Skill 能力", "lineage": "数据血缘", "network": "关系索引",
        }
        self._box(p, QRectF(cx-62, cy-23, 124, 46), hub_titles.get(self.kind, "关系索引"), "#E2F3E7", "#B9DCC5", size=9)
        matched_total = 0
        for i, label in enumerate(labels):
            angle = -1.57079632679 + (6.28318530718 * i / max(1, len(labels)))
            x, y = cx + rx * __import__("math").cos(angle), cy + ry * __import__("math").sin(angle)
            color = colors[i % len(colors)]
            p.setPen(self._pen(color, 1)); p.setBrush(QColor(color)); p.setOpacity(.10)
            p.drawEllipse(QPointF(x, y), 66, 34); p.setOpacity(1)
            p.setPen(QColor(color)); p.setFont(QFont("Microsoft YaHei", 8, QFont.Weight.Bold))
            p.drawText(QRectF(x-58, y-12, 116, 24), Qt.AlignmentFlag.AlignCenter, label[:18])
            terms = label.casefold().replace(" ", "")
            matches = []
            for idx, row in enumerate(self.records):
                haystack = " ".join(str(row.get(k, "")) for k in (
                    "category", "domain", "workspace", "_entity_type", "entity_type",
                    "kind", "type", "title", "name", "label"
                )).casefold().replace(" ", "")
                if terms and terms in haystack:
                    matches.append((idx, row))
            matched_total += len(matches)
            for j, (idx, row) in enumerate(matches[:4]):
                dx = ((j % 2) * 14) - 7
                dy = 20 + (j // 2) * 12
                p.setPen(self._pen("#FFFFFF", 1)); p.setBrush(QColor(color))
                p.drawEllipse(QPointF(x + dx, y + dy), 3.5, 3.5)
                self.hit_regions.append((QRectF(x+dx-8, y+dy-8, 16, 16), idx))
        if not self.records:
            self._empty(p, "暂无可核验记录；不生成推测关系线")
        elif matched_total == 0:
            self._text(p, 18, h-18, "已有记录尚未匹配到本页分类；关系边保持空白", "#92A198", 7)
        else:
            self._text(p, 18, h-18, f"分类匹配记录：{matched_total} 条；未提供来源关系时不绘制连线", "#92A198", 7)

    def _loop(self, p, w, h):
        import math
        cx, cy = w/2, h/2
        r = min(w,h)*.31
        n = max(3, len(self.labels))
        points=[]
        for i, name in enumerate(self.labels):
            angle = -math.pi/2 + 2*math.pi*i/n
            points.append((cx+r*math.cos(angle),cy+r*math.sin(angle)))
        for i,(x,y) in enumerate(points):
            x2,y2=points[(i+1)%len(points)]
            dx,dy=x2-x,y2-y
            length=max(1.0,math.hypot(dx,dy))
            ux,uy=dx/length,dy/length
            start=QPointF(x+ux*54,y+uy*22);end=QPointF(x2-ux*54,y2-uy*22)
            self._line(p,start,end,"#A9D2B5",1.8)
            # Small arrowhead indicates the cycle direction.
            tip=end; back=QPointF(tip.x()-ux*9,tip.y()-uy*9)
            perp=QPointF(-uy*4,ux*4)
            arrow=QPolygonF([tip,QPointF(back.x()+perp.x(),back.y()+perp.y()),QPointF(back.x()-perp.x(),back.y()-perp.y())])
            p.setPen(self._pen("#A9D2B5",1));p.setBrush(QColor("#A9D2B5"));p.drawPolygon(arrow)
        for i,name in enumerate(self.labels):
            x,y=points[i]
            self._box(p,QRectF(x-52,y-18,104,36),name,"#EAF6EE","#D9E9DE",size=8)
        self._box(p,QRectF(cx-60,cy-25,120,50),"统一 RSI","#168653","#168653","#FFFFFF",10)

    def _workflow_dag(self, p, w, h):
        # Branching workflow diagram matching the HTML's input -> planning -> parallel branches -> merge -> output.
        node_w = max(86, min(142, (w-120)/6))
        node_h = 42
        y_mid = h * .50
        x_input = 18 + node_w/2
        x_plan = w * .25
        x_branch = w * .49
        x_merge = w * .75
        x_output = w - node_w/2 - 18
        branch_ys = [h*.22, h*.50, h*.78]
        self._line(p, QPointF(x_input+node_w/2,y_mid), QPointF(x_plan-node_w/2,y_mid), "#9BC7A8", 1.8)
        self._box(p, QRectF(x_input-node_w/2,y_mid-node_h/2,node_w,node_h), self.labels[0] if self.labels else "输入", "#EAF6EE", "#D5E9DC", size=8)
        self._box(p, QRectF(x_plan-node_w/2,y_mid-node_h/2,node_w,node_h), self.labels[1] if len(self.labels)>1 else "规划", "#EAF6EE", "#D5E9DC", size=8)
        for i, yy in enumerate(branch_ys):
            self._line(p, QPointF(x_plan+node_w/2,y_mid), QPointF(x_branch-node_w/2,yy), "#9BC7A8", 1.5)
            name = (self.labels[2+i] if len(self.labels)>2+i else ("研究分支","工具执行","质量验证")[i])
            self._box(p, QRectF(x_branch-node_w/2,yy-node_h/2,node_w,node_h), name, ("#EAF6EE","#EDF4F8","#F8F2E7")[i], "#DCE9DF", size=8)
            self._line(p, QPointF(x_branch+node_w/2,yy), QPointF(x_merge-node_w/2,y_mid), "#9BC7A8", 1.5)
        self._box(p, QRectF(x_merge-node_w/2,y_mid-node_h/2,node_w,node_h), "汇总 / 验证", "#F8F2E7", "#EDE1C9", size=8)
        self._line(p, QPointF(x_merge+node_w/2,y_mid), QPointF(x_output-node_w/2,y_mid), "#9BC7A8", 1.8)
        self._box(p, QRectF(x_output-node_w/2,y_mid-node_h/2,node_w,node_h), self.labels[-1] if len(self.labels)>5 else "交付", "#EAF6EE", "#D5E9DC", size=8)
        self._text(p, 18, h-16, "分支与连线表示工作流定义；没有真实运行记录时不显示执行成功", "#92A198", 7)

    def _skill_flow(self, p, w, h):
        # Work-type taxonomy on the left; only explicit Registry relations create connectors.
        categories = self.labels[:7] or ["发现","研究","决策","设计","执行","验证","交付"]
        left_x, left_w = 16, max(120, w*.24)
        right_x, right_w = w*.64, w*.32
        top, row_h = 28, max(32, (h-64)/max(1,len(categories)))
        skill_rows = [(i,r) for i,r in enumerate(self.records)
                      if "skill" in str(r.get("_entity_type","")).casefold()
                      or "capability" in str(r.get("_entity_type","")).casefold()]
        shown_skills = skill_rows[:max(1,min(12,len(categories)*2))]
        for i, category in enumerate(categories):
            y = top + i*row_h
            rect = QRectF(left_x,y,left_w,row_h-6)
            self._box(p,rect,f"{i+1:02d}  {category}","#EEF7F0" if i%2==0 else "#F1F4FA","#DCE9DF",size=8)
        if shown_skills:
            skill_h = max(26, (h-48)/len(shown_skills))
            for j,(idx,row) in enumerate(shown_skills):
                y = 24+j*skill_h
                title = str(row.get("title") or row.get("name") or row.get("skill_id") or "未命名 Skill")[:26]
                rect = QRectF(right_x,y,right_w,skill_h-5)
                self._box(p,rect,title,"#FFFFFF","#DCE9DF",size=7)
                self.hit_regions.append((rect,idx))
                work = str(row.get("work_type") or row.get("category") or row.get("domain") or "").casefold()
                for i, category in enumerate(categories):
                    if work and work in category.casefold():
                        y_left = top+i*row_h+(row_h-6)/2
                        self._line(p,QPointF(left_x+left_w,y_left),QPointF(right_x,y+(skill_h-5)/2),"#9BC7A8",1.2)
                        break
        else:
            self._box(p,QRectF(right_x,h*.34,right_w,h*.28),"等待真实 Skill Registry 记录","#FAFCFA","#E3ECE5",size=8)
        self._text(p,18,h-16,"分类来自工作类型；只有明确 work_type / category 关系才绘制连接线", "#92A198",7)

    def _feedback_matrix(self, p, w, h):
        cols = ["观察", "错误", "反思", "候选", "已验证"]
        domains = self.labels[:3] or ["成长与经验","实践项目","Skill 能力"]
        left, top = 142, 38
        cw = (w-left-20)/len(cols)
        rh = (h-top-26)/max(1,len(domains))
        for j, title in enumerate(cols):
            self._text(p,left+j*cw,14,title,"#527563",8,Qt.AlignmentFlag.AlignHCenter)
        stage_terms = {
            "观察": ("observe", "observed", "monitor", "观察"),
            "错误": ("error", "failure", "issue", "错误", "错题"),
            "反思": ("reflection", "review", "反思", "复盘"),
            "候选": ("candidate", "proposal", "候选", "提案"),
            "已验证": ("verified", "validated", "accepted", "已验证", "通过"),
        }
        for i, domain in enumerate(domains):
            y = top+i*rh
            self._text(p,10,y+7,domain,"#527563",8)
            for j, stage in enumerate(cols):
                matches=[]
                for idx,row in enumerate(self.records):
                    row_domain = str(row.get("domain") or row.get("workspace") or row.get("business_domain") or row.get("_workspace") or "")
                    row_stage = str(row.get("feedback_stage") or row.get("stage") or row.get("feedback_type") or row.get("status") or "")
                    domain_match = domain.casefold() in row_domain.casefold()
                    stage_match = any(term.casefold() in row_stage.casefold() for term in stage_terms[stage])
                    if domain_match and stage_match:
                        matches.append((idx,row))
                if matches:
                    fill = ("#DCEFE1", "#BFE2C9", "#94D0A5", "#69B982")[min(3,len(matches)-1)]
                    text = f"{len(matches)} 条"
                else:
                    fill = "#F5F9F6" if j%2==0 else "#F8FAF8"
                    text = "待接入" if j<2 else "—"
                rect = QRectF(left+j*cw+3,y,cw-6,rh-4)
                p.setPen(self._pen("#E2EBE4",1));p.setBrush(QColor(fill));p.drawRoundedRect(rect,5,5)
                p.setPen(QColor("#6F8B78"));p.setFont(QFont("Microsoft YaHei",7))
                p.drawText(rect,Qt.AlignmentFlag.AlignCenter,text)
                if matches:self.hit_regions.append((rect,matches[0][0]))
        self._text(p,18,h-16,"颜色与数量只来自当前已连接记录；无记录时显示待接入，不生成演示计数", "#92A198",7)

    def _org(self, p, w, h):
        root_rect = QRectF(w*.38, 20, w*.24, 42)
        self._box(p, root_rect, "总控调度", "#DFF1E5", "#B9DCC5", size=9)
        n = max(4, min(6, len(self.labels)))
        gap = (w-40)/n
        for i, name in enumerate(self.labels[:n]):
            x = 20+i*gap
            y = h*.48
            self._line(p, QPointF(w/2, 62), QPointF(x+gap/2-5,y), "#9BC7A8", 1.2)
            self._box(p, QRectF(x,y,gap-10,48), name, "#F0F6F2", "#DCE9DF", size=8)
            self._text(p, x, y+52, "候选角色 / 未授权", "#98A69D", 7, Qt.AlignmentFlag.AlignHCenter)
        self._text(p, 20, h-16, "员工角色为组织结构定义；真实注册与授权需读取权威 Registry", "#92A198", 7)

    def _gantt(self, p, w, h):
        left, top = 145, 38
        dated = []
        for idx, row in enumerate(self.records):
            start = _parse_datetime(row.get("start_date") or row.get("planned_start"))
            end = _parse_datetime(row.get("end_date") or row.get("planned_end"))
            if start is not None and end is not None and end >= start:
                dated.append((idx, row, start, end))
        if not dated:
            for i, label in enumerate(self.labels[:7]):
                y = top+i*35
                self._text(p, 12, y+7, label, "#527563", 8)
                p.setPen(self._pen("#E7EEE8", 1))
                p.drawLine(145, int(y+16), int(w-16), int(y+16))
            self._empty(p, "缺少可核验的任务起止日期，暂不绘制甘特条")
            return

        min_date = min(item[2] for item in dated)
        max_date = max(item[3] for item in dated)
        span = max(1.0, (max_date-min_date).total_seconds())
        axis_right = w-24
        for j in range(6):
            fraction = j/5
            tick_date = min_date + (max_date-min_date)*fraction
            x = left + fraction*(axis_right-left)
            self._text(p, x-28, 12, tick_date.strftime("%m-%d"), "#718279", 7, Qt.AlignmentFlag.AlignHCenter)
            p.setPen(self._pen("#EEF3EF", 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(x, top-4), QPointF(x, h-28))

        for i,(idx,row,start,end) in enumerate(dated[:10]):
            y=top+i*32
            title=str(row.get("title") or row.get("name") or "任务")[:18]
            self._text(p,10,y+5,title,"#527563",7)
            x0=left+(start-min_date).total_seconds()/span*(axis_right-left)
            x1=left+(end-min_date).total_seconds()/span*(axis_right-left)
            width=max(8,x1-x0)
            p.setPen(self._pen("#B8DCC4",1));p.setBrush(QColor("#BFE4CB"))
            rect=QRectF(x0,y+3,width,18)
            p.drawRoundedRect(rect,4,4)
            self.hit_regions.append((rect,idx))
        self._text(p,left,h-18,"横轴日期来自真实起止时间；缺失日期的任务不生成时间条","#92A198",7)

    def _topology(self, p, w, h):
        cx,cy=w/2,h/2
        hub = {
            "system_topology": "本地系统", "model_routing": "模型路由",
            "connector_topology": "工具连接器", "device_sync": "多端同步",
        }.get(self.kind, "系统节点")
        self._box(p,QRectF(cx-65,cy-26,130,52),hub, "#DFF1E5","#B9DCC5",size=10)
        n=max(4,min(6,len(self.labels)))
        for i,name in enumerate(self.labels[:n]):
            import math
            a=-math.pi/2+2*math.pi*i/n
            x=cx+min(w,h)*.33*math.cos(a)
            y=cy+min(w,h)*.33*math.sin(a)
            self._line(p,QPointF(cx,cy),QPointF(x,y),"#B9D9C2",1.2,True)
            self._box(p,QRectF(x-54,y-18,108,36),name,"#F2F8F3","#DCE9DF",size=8)
        self._text(p, 16, h-16, "拓扑仅描述系统组成；在线状态必须由实时探测确认", "#92A198", 7)

    def _heatmap(self, p, w, h):
        cols = ["出现频次","影响范围","复发情况","验证程度"]
        rows = self.labels[:6]
        left, top = 128, 42
        cw = (w-left-20)/len(cols)
        rh = (h-top-20)/max(1,len(rows))
        for j, name in enumerate(cols):
            self._text(p,left+j*cw,14,name,"#718279",7,Qt.AlignmentFlag.AlignHCenter)
        for i, name in enumerate(rows):
            y=top+i*rh
            self._text(p,10,y+5,name,"#527563",8)
            for j in range(len(cols)):
                rect=QRectF(left+j*cw+3,y,cw-6,rh-4)
                p.setPen(self._pen("#E4ECE6",1));p.setBrush(QColor("#F8FBF8"))
                p.drawRoundedRect(rect,4,4)
                p.setPen(QColor("#9AA79F"));p.setFont(QFont("Microsoft YaHei",7))
                p.drawText(rect,Qt.AlignmentFlag.AlignCenter,"待补证据")

    def _waterfall(self, p, w, h):
        rows = []
        for idx, row in enumerate(self.records):
            dt = _parse_datetime(_date_value(row, self.date_keys))
            if dt is not None:
                rows.append((idx,row,dt))
        rows.sort(key=lambda item:item[2])
        if not rows:
            self._empty(p,"暂无带有可解析真实时间戳的调用或日志事件")
            return
        left, top = 150, 24
        row_h = max(22,(h-42)/min(18,len(rows)))
        p.setPen(self._pen("#D8E8DC",1.5))
        p.drawLine(QPointF(left,top),QPointF(left,h-20))
        durations=[]
        for _,row,_ in rows:
            value=row.get("duration_ms") or row.get("elapsed_ms") or row.get("duration")
            try:
                durations.append(float(value))
            except (TypeError,ValueError):
                pass
        max_duration=max(durations) if durations else 0
        for i,(record_index,row,dt) in enumerate(rows[:18]):
            y=top+i*row_h
            title=str(row.get("title") or row.get("name") or row.get("event_type") or "事件")[:22]
            self._text(p,10,y+3,title,"#527563",7)
            p.setPen(self._pen("#FFFFFF",1));p.setBrush(QColor("#4D9BB6"))
            p.drawEllipse(QPointF(left,y+8),4.5,4.5)
            duration=row.get("duration_ms") or row.get("elapsed_ms") or row.get("duration")
            try:
                duration_value=float(duration)
            except (TypeError,ValueError):
                duration_value=None
            if duration_value is not None and max_duration>0:
                width=max(8,(w-left-170)*duration_value/max_duration)
                p.setPen(self._pen("#D7E8DC",1));p.setBrush(QColor("#B8DEC4"))
                rect=QRectF(left+9,y+2,width,12)
                p.drawRoundedRect(rect,4,4)
                self.hit_regions.append((QRectF(left-4,y-2,width+18,22),record_index))
            else:
                self.hit_regions.append((QRectF(left-8,y-3,18,22),record_index))
            self._text(p,w-160,y+1,dt.strftime("%Y-%m-%d %H:%M"),"#8A9A90",7)
        if not durations:
            self._text(p,18,h-16,"未提供耗时字段：仅展示事件先后，不推断持续时间","#92A198",7)

    def _quadrants(self, p, w, h):
        labels = self.labels[:4] or ["目标与范围", "任务里程碑", "决策风险", "成果证据"]
        descriptions = {
            "目标与范围": "目标、范围边界与验收条件",
            "任务里程碑": "任务、依赖关系与里程碑",
            "决策风险": "关键决策、风险与阻塞",
            "成果证据": "交付物、验收状态与来源",
        }
        for i, title in enumerate(labels):
            x = 16 + (i % 2) * (w / 2)
            y = 14 + (i // 2) * (h / 2)
            rect = QRectF(x, y, w / 2 - 24, h / 2 - 22)
            self._box(p, rect, title, "#EEF6F0" if i % 2 == 0 else "#F4F3FA", "#DCE9DF", size=9)
            desc = descriptions.get(title, self.note or "选择记录查看来源、状态与验收条件")
            self._text(p, x + 8, y + rect.height() * .58, desc, "#718279", 7, Qt.AlignmentFlag.AlignHCenter)

    def _gallery(self, p, w, h):
        groups = [
            ("论文 / 技术报告", ("paper", "pdf", "document", "report", "article")),
            ("项目分析摘要", ("analysis", "summary", "report", "metric")),
            ("研究图表", ("figure", "plot", "chart", "image", "visual")),
            ("工作流配置", ("workflow", "pipeline", "config", "yaml", "json")),
            ("知识整理成果", ("knowledge", "note", "book", "source", "evidence")),
            ("任务交付清单", ("deliver", "task", "checklist", "acceptance", "artifact")),
        ]
        gap=8;left=14;bw=(w-2*left-(len(groups)-1)*gap)/len(groups)
        for i,(title,keywords) in enumerate(groups):
            x=left+i*(bw+gap)
            rect=QRectF(x,18,bw,h-48)
            p.setPen(self._pen("#E3ECE5",1));p.setBrush(QColor("#F9FCFA"));p.drawRoundedRect(rect,8,8)
            self._text(p,x+3,25,title,"#527563",7,Qt.AlignmentFlag.AlignHCenter)
            matches=[]
            for idx,row in enumerate(self.records):
                value=" ".join(str(row.get(k,"")) for k in ("_entity_type","entity_type","mime_type","file_type","category","kind","type","title","name","path")).casefold()
                if any(key in value for key in keywords):matches.append((idx,row))
            if not matches:
                self._text(p,x+4,rect.center().y(),"暂无真实成果记录","#98A69D",7,Qt.AlignmentFlag.AlignHCenter)
            else:
                for j,(idx,row) in enumerate(matches[:4]):
                    yy=54+j*34
                    item=QRectF(x+6,yy,bw-12,28)
                    p.setPen(self._pen("#DCE9DF",1));p.setBrush(QColor("#FFFFFF"));p.drawRoundedRect(item,5,5)
                    label=str(row.get("title") or row.get("name") or row.get("id") or "未命名成果")[:16]
                    p.setPen(QColor("#527563"));p.setFont(QFont("Microsoft YaHei",7))
                    p.drawText(item.adjusted(4,2,-4,-2),Qt.AlignmentFlag.AlignVCenter,label)
                    self.hit_regions.append((item,idx))

    def _evidence(self, p, w, h):
        titles = ["主张 / 问题", "证据片段", "原文锚点", "来源文件"]
        gap=14; bw=(w-36-3*gap)/4
        for i,title in enumerate(titles):
            x=18+i*(bw+gap)
            rect=QRectF(x,h*.30,bw,70)
            self._box(p,rect,title,"#EEF6F0" if i%2==0 else "#F3F6F8","#DFEAE2",size=8)
            self._text(p,x,h*.30+82,"等待可追溯来源","#9AA79F",7,Qt.AlignmentFlag.AlignHCenter)
        self._text(p,20,h-20,"证据关系必须由 source_id、原文位置和引用关系支持，不凭页面布局推断", "#92A198",7)

    def _trend(self, p, w, h):
        left, top, right, bottom = 40, 24, w-24, h-42
        p.setPen(self._pen("#E5ECE6",1))
        p.drawLine(QPointF(left,bottom),QPointF(right,bottom))
        p.drawLine(QPointF(left,top),QPointF(left,bottom))
        for i in range(1,4):
            y=top+i*(bottom-top)/4
            p.setPen(self._pen("#EDF2EE",1,Qt.PenStyle.DashLine))
            p.drawLine(QPointF(left,y),QPointF(right,y))
        values=[]
        for idx,row in enumerate(self.records):
            value=None
            for key in ("progress","score","value","rating","metric_value","quality_score","completion"):
                try:
                    candidate=float(row.get(key))
                except (TypeError,ValueError):
                    continue
                if 0.0 <= candidate <= 100.0:
                    value=candidate
                    break
            if value is not None:
                values.append((idx,row,value))
        if len(values)<2:
            self._empty(p,"暂无可核验的连续数值指标；不绘制虚构趋势线")
            return
        values.sort(key=lambda item:_parse_datetime(_date_value(item[1])) or datetime.min)
        low=min(v for _,_,v in values);high=max(v for _,_,v in values)
        span=max(1e-9,high-low)
        path=QPainterPath()
        points=[]
        for i,(idx,row,value) in enumerate(values[:20]):
            x=left+i*(right-left)/max(1,min(20,len(values))-1)
            y=bottom-(value-low)/span*(bottom-top)*.72-(bottom-top)*.12
            points.append((x,y,idx))
            if i==0:path.moveTo(QPointF(x,y))
            else:path.lineTo(QPointF(x,y))
        p.setPen(self._pen("#168653",2.2));p.setBrush(Qt.BrushStyle.NoBrush);p.drawPath(path)
        for x,y,idx in points:
            p.setPen(self._pen("#FFFFFF",1.5));p.setBrush(QColor("#168653"))
            p.drawEllipse(QPointF(x,y),4.5,4.5)
            self.hit_regions.append((QRectF(x-8,y-8,16,16),idx))
        self._text(p,left,bottom+8,"数值来自记录字段；未提供指标时保持空图","#92A198",7)

    def _reader(self, p, w, h):
        widths=[w*.22,w*.34,w*.36]
        x=14
        for title,width in zip(["来源目录","记录索引","原文阅读"],widths):
            rect=QRectF(x,18,width-10,h-38)
            p.setPen(self._pen("#E4ECE6",1));p.setBrush(QColor("#FAFCFA"));p.drawRoundedRect(rect,7,7)
            self._text(p,x+6,30,title,"#527563",8)
            self._text(p,x+6,rect.center().y(),"等待选择真实记录","#9AA79F",7)
            x+=width

    def _task_queue(self, p, w, h):
        rows = [(idx, row) for idx, row in enumerate(self.records)
                if any(token in str(row.get("_entity_type", "")).casefold()
                       for token in ("task", "work_item", "workflow_run"))]
        headers = ["任务", "状态", "优先级", "触发依据", "治理"]
        left, top = 10, 34
        fractions = [0.30, 0.15, 0.12, 0.23, 0.16]
        total_w = w-left-18
        x_positions=[left]
        for fraction in fractions[:-1]: x_positions.append(x_positions[-1]+total_w*fraction)
        header_h=27
        row_h=min(39,max(27,(h-top-header_h-18)/max(1,min(5,len(rows)))))
        p.setPen(self._pen("#DCE9DF",1));p.setBrush(QColor("#F0F7F2"))
        p.drawRoundedRect(QRectF(left,top,total_w,header_h),5,5)
        for i,title in enumerate(headers): self._text(p,x_positions[i]+5,top+6,title,"#527563",7)
        if not rows:
            self._empty(p,"没有已连接的权威任务记录；不生成示例任务或优先级")
            return
        for row_index,(record_index,row) in enumerate(rows[:5]):
            y=top+header_h+7+row_index*row_h
            rect=QRectF(left,y,total_w,row_h-4)
            p.setPen(self._pen("#E2EBE4",1));p.setBrush(QColor("#FFFFFF" if row_index%2==0 else "#FAFCFA"))
            p.drawRoundedRect(rect,4,4)
            values=[
                str(row.get("title") or row.get("name") or row.get("task_id") or "未命名任务"),
                str(row.get("status") or "—"),
                str(row.get("priority") or "—"),
                str(row.get("trigger") or row.get("trigger_type") or row.get("source_ref") or "—"),
                str(row.get("governance_status") or row.get("permission_status") or "—"),
            ]
            for i,value in enumerate(values):
                self._text(p,x_positions[i]+5,y+5,value[:24],"#527563" if i==0 else "#718279",7)
            self.hit_regions.append((rect,record_index))
        self._text(p,18,h-14,"状态、优先级、触发依据和治理字段均来自真实任务记录；缺失字段显示 —", "#92A198",7)

    def _live_flow(self, p, w, h):
        stages=self.labels[:6] or ["任务输入","计划拆解","角色调度","执行观察","质量检查","结果交付"]
        count=len(stages);gap=10;left=14;right=w-14
        node_w=(right-left-gap*(count-1))/max(1,count)
        y=h*.40;node_h=54
        for i,name in enumerate(stages):
            x=left+i*(node_w+gap)
            rect=QRectF(x,y-node_h/2,node_w,node_h)
            self._box(p,rect,name,"#EAF6EE" if i%2==0 else "#F2F7F3","#D9E9DE",size=8)
            self._text(p,x+2,y+node_h/2+10,"待开始 / 未连接","#98A69D",7,Qt.AlignmentFlag.AlignHCenter)
            if i<count-1: self._line(p,QPointF(x+node_w,y),QPointF(x+node_w+gap,y),"#9BC7A8",1.5,True)
        self._text(p,18,h-16,"执行阶段只描述运行结构；没有 run_id 和节点事件时均为待开始", "#92A198",7)

    def _recovery_tree(self, p, w, h):
        root_rect=QRectF(w*.36,18,w*.28,48)
        self._box(p,root_rect,"执行失败 / 质量阻塞","#FFF3DF","#EBD8B8",size=9)
        labels=self.labels[:5] or ["输入错误","工具错误","模型错误","质量失败","环境故障"]
        n=len(labels);gap=8;left=14;node_w=(w-2*left-gap*(n-1))/max(1,n)
        y=h*.62;node_h=54
        for i,name in enumerate(labels):
            x=left+i*(node_w+gap)
            self._line(p,QPointF(w*.50,66),QPointF(x+node_w/2,y-node_h/2),"#B6D6BE",1.4,True)
            self._box(p,QRectF(x,y-node_h/2,node_w,node_h),name,"#F7FAF7" if i%2 else "#F4F7F2","#DCE9DF",size=8)
        self._text(p,18,h-16,"诊断分支是检查方向，不是根因结论；重试和回滚必须由运行证据与权限门决定", "#92A198",7)

    def _kanban(self, p, w, h):
        columns = self.labels[:4] or ["待安排", "排队中", "执行中", "待验收"]
        gap = 8
        bw = (w - 36 - (len(columns)-1)*gap) / max(1,len(columns))
        task_rows = [(idx, r) for idx, r in enumerate(self.records)
                     if r.get("_entity_type") in {"work_item","workflow_run","task"}]
        for i, label in enumerate(columns):
            x = 18 + i*(bw+gap)
            rect = QRectF(x, 18, bw, h-36)
            p.setPen(self._pen("#E1ECE4",1)); p.setBrush(QColor("#F7FAF7"))
            p.drawRoundedRect(rect,7,7)
            self._text(p,x+5,25,label,"#527563",8,Qt.AlignmentFlag.AlignHCenter)
            matches=[]
            for record_index, row in task_rows:
                status=str(row.get("status","")).casefold()
                if i==0 and any(k in status for k in ("todo","pending","待安排","待处理")): matches.append((record_index,row))
                elif i==1 and any(k in status for k in ("queue","排队","scheduled")): matches.append((record_index,row))
                elif i==2 and any(k in status for k in ("running","执行中","进行中","active")): matches.append((record_index,row))
                elif i==3 and any(k in status for k in ("review","验收","completed","done","完成")): matches.append((record_index,row))
            y=54
            if not matches:
                self._text(p,x+4,h*.52,"无已确认任务","#9AA79F",7,Qt.AlignmentFlag.AlignHCenter)
            for j,(record_index,row) in enumerate(matches[:5]):
                card=QRectF(x+7,y+j*38,bw-14,31)
                title=str(row.get("title") or row.get("name") or row.get("id") or "未命名任务")[:22]
                p.setPen(self._pen("#DCE9DF",1));p.setBrush(QColor("#FFFFFF"));p.drawRoundedRect(card,5,5)
                p.setPen(QColor("#527563"));p.setFont(QFont("Microsoft YaHei",7))
                p.drawText(card.adjusted(5,2,-5,-2),Qt.AlignmentFlag.AlignVCenter,title)
                self.hit_regions.append((card,record_index))

    def _version_graph(self, p, w, h):
        version_rows = []
        for idx, row in enumerate(self.records):
            version = next((str(row.get(k)).strip() for k in ("version", "semver", "version_id", "tag", "release") if row.get(k)), "")
            if version:
                version_rows.append((idx, row, version, _parse_datetime(_date_value(row, self.date_keys))))
        if not version_rows:
            self._empty(p, "尚无权威 Skill 版本记录；不生成版本分支")
            return
        version_rows.sort(key=lambda item: item[3] or datetime.min)
        visible = version_rows[:8]
        left, right, y = 44, w - 44, h * .48
        positions = {}
        for i, (idx, row, version, dt) in enumerate(visible):
            x = left + (right-left) * (i / max(1, len(visible)-1))
            positions[version] = (x, y)
        # Draw only explicit parent/previous-version links; otherwise show independent nodes.
        for idx, row, version, dt in visible:
            parent = next((str(row.get(k)).strip() for k in ("parent_version", "previous_version", "based_on", "source_version") if row.get(k)), "")
            if parent and parent in positions:
                x0, y0 = positions[parent]
                x1, y1 = positions[version]
                self._line(p, QPointF(x0+42, y0), QPointF(x1-42, y1), "#9BC7A8", 1.8)
        for idx, row, version, dt in visible:
            x, yy = positions[version]
            status = str(row.get("status") or "状态待核验")[:12]
            rect = QRectF(x-43, yy-24, 86, 48)
            self._box(p, rect, version[:16], "#EAF6EE", "#CFE4D5", size=8)
            self._text(p, x-48, yy+29, status, "#829188", 7, Qt.AlignmentFlag.AlignHCenter)
            self.hit_regions.append((rect.adjusted(-5,-5,5,5), idx))
        if not any(row.get(k) for _, row, _, _ in visible for k in ("parent_version", "previous_version", "based_on", "source_version")):
            self._text(p, 18, h-18, "版本按记录时间排列；未提供父版本关系时不推断分支", "#92A198", 7)

    def _portfolio(self, p, w, h):
        rows=[(i,r) for i,r in enumerate(self.records) if r.get("_entity_type")=="project"]
        if not rows:
            self._empty(p,"暂无已连接的权威项目登记；项目快照需逐条核验")
            return
        n=min(4,len(rows))
        gap=10; bw=(w-36-(n-1)*gap)/n
        for i,(idx,row) in enumerate(rows[:n]):
            x=18+i*(bw+gap)
            rect=QRectF(x,22,bw,h-44)
            p.setPen(self._pen("#DCE9DF",1));p.setBrush(QColor("#F5FAF6" if i%2==0 else "#FFFFFF"))
            p.drawRoundedRect(rect,8,8)
            title=str(row.get("title") or row.get("name") or row.get("id") or "未命名项目")[:26]
            status=str(row.get("status") or "NOT_VERIFIED")[:18]
            p.setPen(QColor("#315B43"));p.setFont(QFont("Microsoft YaHei",9,QFont.Weight.Bold))
            p.drawText(rect.adjusted(8,10,-8,-rect.height()+44),Qt.AlignmentFlag.AlignLeft,title)
            p.setPen(QColor("#829188"));p.setFont(QFont("Microsoft YaHei",8))
            p.drawText(rect.adjusted(8,42,-8,-8),Qt.AlignmentFlag.AlignLeft,status)
            self.hit_regions.append((rect,idx))

    def _console(self, p, w, h):
        rows=[r for r in self.records if r.get("_entity_type")=="workflow_run"]
        statuses=[("等待",("queued","pending","waiting")),("运行",("running","active")),("阻塞",("blocked","failed","error")),("完成",("completed","done","success"))]
        gap=10; bw=(w-36-3*gap)/4
        for i,(title,keys) in enumerate(statuses):
            x=18+i*(bw+gap)
            rect=QRectF(x,24,bw,h-48)
            p.setPen(self._pen("#E1ECE4",1));p.setBrush(QColor("#F7FAF7"))
            p.drawRoundedRect(rect,8,8)
            count=sum(1 for row in rows if any(k in str(row.get("status","")).casefold() for k in keys))
            self._text(p,x+4,rect.y()+18,title,"#527563",8,Qt.AlignmentFlag.AlignHCenter)
            value=str(count) if rows else "未连接"
            p.setPen(QColor("#176B49"));p.setFont(QFont("Microsoft YaHei",16,QFont.Weight.Bold))
            p.drawText(QRectF(x+4,rect.y()+55,bw-8,35),Qt.AlignmentFlag.AlignCenter,value)
            self._text(p,x+4,rect.y()+rect.height()-36,"run_id 证据","#92A198",7,Qt.AlignmentFlag.AlignHCenter)
        if not rows:
            self._text(p,18,h-18,"尚无权威 workflow_run 记录；不显示虚构在线状态","#92A198",7)

    def _vertical_steps(self, p, w, h):
        count=len(self.labels)
        left=w*.18
        top=18
        step_h=min(52,(h-34)/max(1,count))
        x=left
        p.setPen(self._pen("#A9D2B5",2))
        p.drawLine(QPointF(x+13,top+20),QPointF(x+13,top+(count-1)*step_h+20))
        for i,label in enumerate(self.labels):
            y=top+i*step_h
            p.setPen(self._pen("#FFFFFF",1));p.setBrush(QColor("#168653"))
            p.drawEllipse(QPointF(x+13,y+18),10,10)
            self._box(p,QRectF(x+34,y,w*.62,38),label,"#F7FBF8" if i else "#E5F4E9","#D9E9DE",size=8)
            self._text(p,x+34+w*.64,y+10,"阶段定义 / 待立项确认","#92A198",7)

    def _decision_log(self,p,w,h):
        rows=self.records[:8]
        if not rows:
            self._empty(p,"暂无已登记的决策记录")
            return
        row_h=max(32,(h-34)/min(8,len(rows)))
        for i,row in enumerate(rows):
            y=18+i*row_h
            rect=QRectF(18,y,w-36,row_h-5)
            p.setPen(self._pen("#DDEAE0",1));p.setBrush(QColor("#F9FCFA" if i%2==0 else "#FFFFFF"))
            p.drawRoundedRect(rect,6,6)
            p.setPen(QColor("#168653"));p.setFont(QFont("Microsoft YaHei",8,QFont.Weight.Bold))
            p.drawText(QRectF(rect.x()+10,rect.y()+4,24,rect.height()-8),Qt.AlignmentFlag.AlignVCenter,str(i+1).zfill(2))
            title=str(row.get("title") or row.get("name") or row.get("id") or "未命名决策")[:32]
            status=str(row.get("status") or "NOT_VERIFIED")
            p.setPen(QColor("#315B43"));p.setFont(QFont("Microsoft YaHei",8))
            p.drawText(QRectF(rect.x()+42,rect.y()+4,rect.width()*.55,rect.height()-8),Qt.AlignmentFlag.AlignVCenter,title)
            p.setPen(QColor("#8A9A90"));p.setFont(QFont("Microsoft YaHei",7))
            p.drawText(QRectF(rect.right()-150,rect.y()+4,140,rect.height()-8),Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignRight,status)
            self.hit_regions.append((rect,i))

    def _track_gantt(self,p,w,h):
        lanes=self.labels[:6]
        left=135;top=32
        col_w=(w-left-22)/6
        for j,label in enumerate(["观察","诊断","候选","评测","发布","复核"]):
            self._text(p,left+j*col_w,12,label,"#718279",7,Qt.AlignmentFlag.AlignHCenter)
        for i,lane in enumerate(lanes):
            y=top+i*34
            self._text(p,10,y+6,lane,"#527563",8)
            p.setPen(self._pen("#E6EEE8",1));p.drawLine(left,int(y+16),int(w-16),int(y+16))
            # These bars show the five-lane model structure, not completion status.
            start=left+col_w*(i%2)
            width=col_w*(2.0+(i%3)*.45)
            p.setPen(self._pen("#BBDCC6",1));p.setBrush(QColor("#D7EEDF" if i%2==0 else "#E4F0E8"))
            p.drawRoundedRect(QRectF(start,y+5,min(width,w-start-18),18),4,4)
        self._text(p,18,h-16,"轨道条为结构示意；候选状态、日期与评测结果以右侧记录为准","#92A198",7)

    def _fishbone(self,p,w,h):
        cx=w*.72;cy=h*.52
        p.setPen(self._pen("#8CBF9B",2))
        p.drawLine(QPointF(30,cy),QPointF(cx,cy))
        self._box(p,QRectF(cx,cy-22,125,44),"待验证根因","#DFF1E5","#B9DCC5",size=9)
        labels=self.labels[:6]
        for i,label in enumerate(labels):
            upper=i<3
            x=70+i*(w*.14)
            y=cy-72 if upper else cy+72
            anchor=QPointF(x+55,y+(36 if upper else 0))
            self._line(p,anchor,QPointF(x+55,cy),"#9BC7A8",1.4,True)
            self._box(p,QRectF(x,y,110,36),label,"#F1F7F2" if i%2==0 else "#F5F3FA","#DCE9DF",size=7)
        self._text(p,18,h-16,"鱼骨分类用于提出检查方向；每条因果边仍需独立证据验证","#92A198",7)

    def paintEvent(self, event):
        self.hit_regions=[]
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing,True)
        p.fillRect(self.rect(),QColor("#FFFFFF"))
        w,h=self.width(),self.height()
        kind=self.kind
        if kind in {"pipeline","experiment","intake","ingestion","skill_builder","error_loop"}: self._pipeline(p,w,h)
        elif kind=="workflow_dag": self._workflow_dag(p,w,h)
        elif kind=="feedback_matrix": self._feedback_matrix(p,w,h)
        elif kind=="task_queue": self._task_queue(p,w,h)
        elif kind=="execution_console": self._live_flow(p,w,h)
        elif kind=="recovery": self._recovery_tree(p,w,h)
        elif kind=="vertical_steps": self._vertical_steps(p,w,h)
        elif kind=="decision_log": self._decision_log(p,w,h)
        elif kind=="track_gantt": self._track_gantt(p,w,h)
        elif kind=="fishbone": self._fishbone(p,w,h)
        elif kind in {"multilane","timeline","release_timeline","retrospective","evolution_tracks"}: self._timeline(p,w,h)
        elif kind=="career": self._career(p,w,h)
        elif kind=="funnel": self._funnel(p,w,h)
        elif kind == "error_heatmap": self._heatmap(p,w,h)
        elif kind in {"matrix","decision_matrix","theory_matrix","sandbox_matrix","evaluation_matrix","feedback_matrix"}: self._matrix(p,w,h)
        elif kind == "lineage": self._pipeline(p,w,h)
        elif kind in {"network","cross_network","knowledge_map"}: self._network(p,w,h)
        elif kind=="skill_map": self._skill_flow(p,w,h)
        elif kind in {"loop","rsi_loop"}: self._loop(p,w,h)
        elif kind=="org": self._org(p,w,h)
        elif kind in {"gantt"}: self._gantt(p,w,h)
        elif kind in {"topology","system_topology","model_routing","connector_topology","device_sync"}: self._topology(p,w,h)
        elif kind in {"waterfall","quality_waterfall","log_waterfall"}: self._waterfall(p,w,h)
        elif kind=="quadrants": self._quadrants(p,w,h)
        elif kind in {"gallery","deliverable_gallery"}: self._gallery(p,w,h)
        elif kind in {"evidence","evidence_chain","evidence_reader"}: self._evidence(p,w,h)
        elif kind in {"trend","reflection_trend"}: self._trend(p,w,h)
        elif kind in {"reader","source_catalog"}: self._reader(p,w,h)
        elif kind=="profile":
            cx, cy = w * .50, h * .50
            radius_x, radius_y = min(w * .29, 340), min(h * .29, 145)
            self._box(p, QRectF(cx-78, cy-28, 156, 56), "个人认知画像", "#DFF2E5", "#B8DCC4", size=10)
            for i, name in enumerate(self.labels[:6]):
                import math
                angle = -math.pi/2 + 2*math.pi*i/max(1,min(6,len(self.labels)))
                x, y = cx + radius_x*math.cos(angle), cy + radius_y*math.sin(angle)
                self._line(p, QPointF(cx,cy), QPointF(x,y), "#B9D9C2", 1.3, True)
                self._box(p, QRectF(x-70,y-19,140,38), name, "#F3F9F4", "#DCEBE0", size=8)
            self._text(p, 18, h-18, "个人事实、经历来源与模型推断分层；关系结构不代表已验证能力", "#92A198", 7)
        elif kind=="portfolio":
            self._portfolio(p,w,h)
        elif kind=="command":
            self._quadrants(p,w,h)
        elif kind=="kanban":
            self._kanban(p,w,h)
        elif kind=="console":
            self._console(p,w,h)
        elif kind=="version_graph": self._version_graph(p,w,h)
        elif kind=="retrospective":
            self._timeline(p,w,h)
        elif kind=="error_loop":
            self._pipeline(p,w,h)
        else:
            self._empty(p)
        p.end()

    def mousePressEvent(self, event):
        pos=event.position()
        for rect,index in self.hit_regions:
            if rect.contains(pos):
                self.selected.emit(index)
                break
        super().mousePressEvent(event)


class EditorialPage212(FidelityPage28):
    """Page-specific native Qt layout for routes not yet individually ported."""
    expected_route = ""

    def _build_base(self):
        super()._build_base()
        for child in self.findChildren(QLabel, "gm20_kicker"):
            child.setText("GROWTHMENTOR / PERSONAL WORKSPACE")
        # HTML reference keeps the page title/actions compact; the native page
        # retains status for errors but does not repeat a large refresh banner.
        self.refresh_btn.hide()
        self.data_status.hide()
        self.setStyleSheet(self.styleSheet() + "\n" + PAGE_STYLE_212)

    def _rebuild_body(self):
        self._clear()
        self.table_widget = None
        self.diagram = None
        self._secondary_diagrams = []
        spec = PAGE_SPECS_212[self.page_id]
        self.spec = spec
        # Preserve the V2.8 FidelityPage28 metadata contract for all 47 new pages.
        # The V2.12 layout spec is intentionally more specific, while gm28Layout
        # remains the canonical HTML/legacy contract value.
        self.setProperty("gm28Layout", self.blueprint["layout"])
        self.setProperty("gm28SourceVerified", False)
        self.setProperty("gm212Page", True)
        self.setProperty("gm212Route", self.page_id)
        # The HTML reference uses a compact page header, not a second refresh
        # button plus a full-width status banner on every business page. Keep
        # the status widget mounted for read failures, but hide it on READY.
        self.data_status.setVisible(
            self.page_id == "growth.profile"
            or self.property("gm20LoadStatus") == "ERROR"
        )
        self.setProperty("gm213HtmlAlignment", True)
        self.setProperty("gm213HtmlLayout", PAGE_HTML_LAYOUTS_213[self.page_id])

        if spec.get("metrics"):
            self._metric_strip()

        # Only pages whose HTML reference has a local filter row show one.
        # The hidden controls remain available to the shared filter contract.
        self._build_filter_row()

        # The page-specific diagram is the primary visual, not a universal graph.
        self.diagram = PageDiagram212(spec["kind"], spec.get("labels", []), spec.get("note", ""), date_keys=spec.get("date_keys"))
        self.diagram.selected.connect(self._selected)
        # FidelityPage28 / NativePage consumers use `graph` as the canonical
        # primary-visual handle. Keep the new diagram as the same object rather
        # than introducing a second graph or falling back to the legacy graph.
        self.graph = self.diagram

        self._secondary_diagrams = []
        builders = {
            "profile": self._build_profile_layout,
            "full_timeline": self._build_full_timeline_layout,
            "evidence_detail": self._build_evidence_detail_layout,
            "decision_detail": self._build_decision_detail_layout,
            "waterfall": self._build_waterfall_layout,
            "career": self._build_career_layout,
            "detail": self._build_standard_split_table,
            "experiment": self._build_experiment_layout,
            "funnel": self._build_standard_split_table,
            "heatmap": self._build_standard_split_table,
            "trend": self._build_standard_split_table,
            "project_dashboard": self._build_project_dashboard_layout,
            "intake": self._build_intake_layout,
            "command": self._build_command_layout,
            "gantt": self._build_gantt_layout,
            "decisions": self._build_decisions_layout,
            "reader": self._build_reader_layout,
            "errorbook": self._build_errorbook_layout,
            "reflection": self._build_reflection_layout,
            "network": self._build_standard_split_table,
            "taskcenter": self._build_taskcenter_layout,
            "workflow": self._build_workflow_layout,
            "live": self._build_live_layout,
            "recovery": self._build_recovery_layout,
            "gallery": self._build_gallery_layout,
            "knowledge": self._build_knowledge_layout,
            "source_catalog": self._build_source_catalog_layout,
            "ingestion": self._build_ingestion_layout,
            "theory": self._build_theory_layout,
            "evidence": self._build_evidence_layout,
            "lineage": self._build_lineage_layout,
            "skill_overview": self._build_skill_overview_layout,
            "workshop": self._build_workshop_layout,
            "sandbox": self._build_sandbox_layout,
            "quality": self._build_table_side_layout,
            "skill_error": self._build_errorbook_layout,
            "skill_reflection": self._build_standard_split_table,
            "version": self._build_standard_split_table,
            "rsi": self._build_rsi_layout,
            "feedback": self._build_feedback_layout,
            "root": self._build_standard_split_table,
            "tracks": self._build_tracks_layout,
            "evaluation": self._build_standard_split_table,
            "release": self._build_release_layout,
            "system": self._build_topology_layout,
            "model": self._build_topology_layout,
            "connectors": self._build_topology_layout,
            "device": self._build_topology_layout,
            "logs": self._build_table_side_layout,
        }
        builder = builders.get(spec["layout"])
        if builder is None:
            raise ValueError("GM212_UNKNOWN_PAGE_LAYOUT: " + str(spec["layout"]))
        builder()

        self._filter()

    def _metric_strip(self):
        historical = sum(
            len(section.get("rows") or [])
            for section in (self.page_data.get("sections") or {}).values()
        )
        live = len(self.rows) - historical
        ready = sum(
            1 for dep in (self.page_data.get("dependencies") or [])
            if dep.get("canonical_provider_status") == "READY"
        )
        total = len(self.page_data.get("dependencies") or [])
        connection_value = f"{ready}/{total}" if total else "未配置"
        values = [
            ("历史候选", str(historical), "来源快照 / 尚未核验"),
            ("本机记录", str(live), "含自述，需核验"),
            ("来源连接", connection_value, "未连接不等于零"),
        ]
        strip = QWidget()
        row = QHBoxLayout(strip)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for title, value, note in values:
            card = QFrame()
            card.setObjectName("gm212Metric")
            col = QVBoxLayout(card)
            col.setContentsMargins(11, 7, 11, 7)
            col.setSpacing(2)
            cap = QLabel(title); cap.setObjectName("gm212MetricLabel")
            val = QLabel(value); val.setObjectName("gm212MetricValue")
            sub = QLabel(note); sub.setObjectName("gm212MetricNote")
            col.addWidget(cap); col.addWidget(val); col.addWidget(sub)
            row.addWidget(card, 1)
        self._body_layout.addWidget(strip)

    def _side_panel(self):
        spec = self.spec
        side = QWidget()
        side_col = QVBoxLayout(side)
        side_col.setContentsMargins(0, 0, 0, 0)
        side_col.setSpacing(8)
        list_panel, list_layout = _panel212(spec.get("list", "来源记录"))
        self.records_list = self._list(spec.get("list", "来源记录"))
        list_layout.addWidget(self.records_list, 1)
        side_col.addWidget(list_panel, 2)
        inspect_panel, inspect_layout = _panel212(spec.get("inspector", "来源与证据"))
        self.inspector = self._inspector(spec.get("inspector", "来源与证据"))
        inspect_layout.addWidget(self.inspector, 1)
        side_col.addWidget(inspect_panel, 3)
        return side

    def _diagram_panel(self):
        panel, layout = _panel212(self.spec["main"], self.spec.get("note", ""))
        self.diagram.setMinimumHeight(280)
        layout.addWidget(self.diagram, 1)
        return panel

    def _table_panel(self, title=None):
        panel, layout = _panel212(title or self.spec.get("lower", "记录与来源"))
        table = QTableWidget(0, 5)
        table.setObjectName("gm212Table")
        table.setHorizontalHeaderLabels(self.spec.get("fields", ["记录", "类型", "时间", "状态", "来源"]))
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, 5):
            table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        table.itemSelectionChanged.connect(self._table_selected)
        self.table_widget = table
        layout.addWidget(table, 1)
        return panel

    def _build_filter_row(self):
        host = QWidget()
        host.setObjectName("gm213PageFilterRow")
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.filter_edit = QLineEdit()
        self.filter_edit.setObjectName("gm212Search")
        self.filter_edit.setPlaceholderText("搜索当前页面记录、来源 ID 或状态")
        self.filter_edit.textChanged.connect(self._filter)
        row.addWidget(self.filter_edit, 1)
        self.origin_combo = QComboBox()
        self.origin_combo.setObjectName("gm212Filter")
        self.origin_combo.addItem("全部来源", "all")
        self.origin_combo.addItem("本机记录", "live")
        self.origin_combo.addItem("历史候选", "history")
        self.origin_combo.currentIndexChanged.connect(self._filter)
        row.addWidget(self.origin_combo)
        host.setVisible(bool(self.spec.get("filters", False)))
        self.filter_row_widget = host
        self._body_layout.addWidget(host)


    def _secondary_diagram_panel(self, kind: str, title: str, note: str = ""):
        panel, layout = _panel212(title, note)
        diagram = PageDiagram212(kind, self.spec.get("labels", []), note)
        diagram.setMinimumHeight(150)
        diagram.selected.connect(self._selected)
        self._secondary_diagrams.append(diagram)
        layout.addWidget(diagram, 1)
        return panel

    def _text_panel(self, title: str, text: str):
        panel, layout = _panel212(title)
        editor = QTextEdit()
        editor.setObjectName("gm212Reader")
        editor.setReadOnly(True)
        editor.setPlainText(text)
        layout.addWidget(editor, 1)
        return panel

    def _note_cards(self, titles: list[str], note: str = "根据真实来源记录更新；未连接时保持待核验"):
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for title in titles:
            card, layout = _panel212(title, note)
            layout.addStretch(1)
            row.addWidget(card, 1)
        return host

    def _add_diagram_row(self, sizes=(900, 380), *, collapsible=False, stretch=None):
        """Keep the primary visual and its record inspector together."""
        row = QSplitter(Qt.Orientation.Horizontal)
        row.setChildrenCollapsible(collapsible)
        row.addWidget(self._diagram_panel())
        row.addWidget(self._side_panel())
        if stretch:
            for index, factor in enumerate(stretch):
                row.setStretchFactor(index, factor)
        row.setSizes(list(sizes))
        self._body_layout.addWidget(row, 3)

    def _diagram_records(self, title=None, *, sizes=(900, 380), notes=None, collapsible=False):
        self._add_diagram_row(sizes, collapsible=collapsible)
        if notes:
            self._body_layout.addWidget(self._note_cards(*notes), 1)
        self._body_layout.addWidget(self._table_panel(title), 2)

    def _diagram_above_records(self, title, *, height, sizes, weights=(3, 2), collapsible=True):
        """Give timelines the full page width and place the inspector beside the table."""
        panel = self._diagram_panel()
        self.diagram.setMinimumHeight(height)
        self._body_layout.addWidget(panel, weights[0])
        row = QSplitter(Qt.Orientation.Horizontal)
        row.setChildrenCollapsible(collapsible)
        row.addWidget(self._table_panel(title))
        row.addWidget(self._side_panel())
        row.setSizes(list(sizes))
        self._body_layout.addWidget(row, weights[1])

    def _build_profile_layout(self):
        self._body_layout.addWidget(self._note_cards(
            ["个人事实与身份来源", "学习、工作与研究经历", "长期目标与约束"],
            "只呈现已有记录及其可信状态；未登记的个人资料不以示例内容补齐。"
        ), 1)
        self._diagram_records("个人档案与经历证据索引")

    def _build_full_timeline_layout(self):
        self._diagram_above_records(None, height=390, sizes=(820, 390), collapsible=False)

    def _build_career_layout(self):
        self._diagram_above_records(None, height=350, sizes=(760, 420))

    def _build_experiment_layout(self):
        self._diagram_above_records("实验执行与反馈记录", height=185, sizes=(760, 420), weights=(2, 3))

    def _build_standard_split_table(self):
        self._add_diagram_row((960, 350), stretch=(3, 1))
        self._body_layout.addWidget(self._table_panel(), 2)

    def _build_project_dashboard_layout(self):
        top = QSplitter(Qt.Orientation.Horizontal)
        top.setChildrenCollapsible(False)
        top.addWidget(self._diagram_panel())
        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.setSpacing(8)
        side_layout.addWidget(self._secondary_diagram_panel("trend", "项目组合进展", "只有连续且可核验的数值指标才绘制趋势"))
        side_layout.addWidget(self._side_panel(), 2)
        top.addWidget(side)
        top.setSizes([850, 440])
        self._body_layout.addWidget(top, 3)
        self._body_layout.addWidget(self._table_panel("项目组合清单"), 2)

    def _build_intake_layout(self):
        panel = self._diagram_panel()
        self.diagram.setMinimumHeight(250)
        self._body_layout.addWidget(panel, 2)
        form, form_layout = _panel212("项目立项草案", "当前页面只展示结构；正式保存需连接项目立项服务")
        name = QLineEdit()
        name.setPlaceholderText("项目名称 / 待填写")
        name.setReadOnly(True)
        form_layout.addWidget(name)
        scope = QTextEdit()
        scope.setObjectName("gm212Reader")
        scope.setReadOnly(True)
        scope.setPlaceholderText("问题、目标、范围、资源与约束")
        form_layout.addWidget(scope, 1)
        # Keep the intake structure beside its evidence inspector rather than
        # omitting the inspector required by the V2.8 page contract.
        lower = QSplitter(Qt.Orientation.Horizontal)
        lower.setChildrenCollapsible(False)
        lower.addWidget(form)
        lower.addWidget(self._side_panel())
        lower.setSizes([760, 430])
        self._body_layout.addWidget(lower, 2)
        self._body_layout.addWidget(self._table_panel("立项来源与历史记录"), 1)

    def _build_command_layout(self):
        self._diagram_records("项目关联记录", sizes=(850, 420), collapsible=True, notes=(
            ["目标与范围", "任务与里程碑", "决策、风险与成果"],
            "按当前选定项目读取，不跨项目拼接",
        ))

    def _build_gantt_layout(self):
        self._diagram_above_records("任务与里程碑", height=330, sizes=(800, 390))

    def _build_decisions_layout(self):
        self._diagram_above_records("项目决策记录", height=240, sizes=(800, 390), weights=(2, 3))

    def _build_reader_layout(self):
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        directory, directory_layout = _panel212("项目目录 / 来源分类")
        source_tree = QListWidget()
        for label_text in self.spec.get("labels", []):
            source_tree.addItem(QListWidgetItem(label_text))
        directory_layout.addWidget(source_tree, 1)
        split.addWidget(directory)
        index_panel, index_layout = _panel212(self.spec.get("list", "记录索引"))
        self.records_list = self._list(self.spec.get("list", "记录索引"))
        index_layout.addWidget(self.records_list, 1)
        split.addWidget(index_panel)
        inspect_panel, inspect_layout = _panel212(self.spec.get("inspector", "原文阅读与证据"))
        self.inspector = self._inspector(self.spec.get("inspector", "原文阅读与证据"))
        inspect_layout.addWidget(self.inspector, 1)
        split.addWidget(inspect_panel)
        split.setSizes([250, 420, 430])
        self._body_layout.addWidget(split, 1)
        self._body_layout.addWidget(self._table_panel(), 1)

    def _build_errorbook_layout(self):
        top = QSplitter(Qt.Orientation.Horizontal)
        top.addWidget(self._table_panel("问题与失败样本"))
        top.addWidget(self._side_panel())
        top.setSizes([820, 390])
        self._body_layout.addWidget(top, 3)
        self._body_layout.addWidget(self._diagram_panel(), 2)

    def _build_reflection_layout(self):
        top = QSplitter(Qt.Orientation.Horizontal)
        top.setChildrenCollapsible(False)
        timeline = self._diagram_panel()
        self.diagram.setMinimumHeight(250)
        top.addWidget(timeline)
        top.addWidget(self._side_panel())
        top.setSizes([850, 390])
        self._body_layout.addWidget(top, 3)
        self._body_layout.addWidget(self._table_panel("复盘记录与后续行动"), 2)

    def _task_priority_summary(self):
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for title, note in (("高优先级", "需真实优先级字段"), ("等待外部条件", "需触发与依赖状态"), ("需检查权限", "需授权与策略记录")):
            card, layout = _panel212(title, note)
            value = QLabel("—")
            value.setObjectName("gm212MetricValue")
            layout.insertWidget(1, value)
            row.addWidget(card, 1)
        return host

    def _build_taskcenter_layout(self):
        # HTML: scheduler queue first, then priority/waiting summary and task inspector.
        queue_panel = self._diagram_panel()
        self.diagram.setMinimumHeight(220)
        self._body_layout.addWidget(queue_panel, 3)
        lower = QSplitter(Qt.Orientation.Horizontal)
        lower.setChildrenCollapsible(False)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(8)
        left_layout.addWidget(self._task_priority_summary(), 1)
        left_layout.addWidget(self._table_panel("任务执行与来源记录"), 3)
        lower.addWidget(left)
        lower.addWidget(self._side_panel())
        lower.setSizes([850, 390])
        self._body_layout.addWidget(lower, 2)

    def _build_live_layout(self):
        self._diagram_above_records("真实运行实例 / run_id", height=180, sizes=(800, 390), weights=(2, 3))

    def _build_knowledge_layout(self):
        self._diagram_records("知识资产与来源索引", sizes=(850, 390), collapsible=True, notes=(
            ["数据来源入口", "数据治理流程", "知识使用约束"],
            "知识、来源、证据和方法保持分层；关系必须可追溯",
        ))

    def _build_source_catalog_layout(self):
        split = QSplitter(Qt.Orientation.Horizontal)
        categories, cat_layout = _panel212("来源分类")
        category_list = QListWidget()
        for label_text in self.spec.get("labels", []):
            category_list.addItem(QListWidgetItem(label_text))
        cat_layout.addWidget(category_list, 1)
        split.addWidget(categories)
        split.addWidget(self._table_panel("来源文件清单"))
        inspect, inspect_layout = _panel212("来源详情")
        self.inspector = self._inspector(self.spec.get("inspector", "来源详情"))
        inspect_layout.addWidget(self.inspector, 1)
        split.addWidget(inspect)
        split.setSizes([230, 760, 340])
        self._body_layout.addWidget(split, 1)

    def _build_ingestion_layout(self):
        panel = self._diagram_panel()
        self.diagram.setMinimumHeight(175)
        self._body_layout.addWidget(panel, 2)
        console = self._text_panel(
            "阶段状态",
            "[安全边界] 数据源只读\n[当前状态] NOT_STARTED\n[结果] 等待真实导入批次与日志"
        )
        lower = QSplitter(Qt.Orientation.Horizontal)
        lower.addWidget(console)
        records = QWidget()
        records_layout = QVBoxLayout(records)
        records_layout.setContentsMargins(0,0,0,0)
        records_layout.setSpacing(7)
        records_layout.addWidget(self._table_panel("失败隔离与处理"), 2)
        records_layout.addWidget(self._side_panel(), 3)
        lower.addWidget(records)
        lower.setSizes([500, 720])
        self._body_layout.addWidget(lower, 3)

    def _build_theory_layout(self):
        self._diagram_records("理论与历史文献对照", sizes=(850, 390))

    def _build_evidence_layout(self):
        split = QSplitter(Qt.Orientation.Horizontal)
        directory, directory_layout = _panel212("来源与分类")
        category_list = QListWidget()
        for label_text in self.spec.get("labels", []):
            category_list.addItem(QListWidgetItem(label_text))
        directory_layout.addWidget(category_list, 1)
        directory_layout.addWidget(self.diagram, 2)
        split.addWidget(directory)
        records_panel, records_layout = _panel212("证据记录")
        self.records_list = self._list(self.spec.get("list", "证据记录"))
        records_layout.addWidget(self.records_list, 1)
        split.addWidget(records_panel)
        inspector_panel, inspector_layout = _panel212("证据锚点与原文")
        self.inspector = self._inspector(self.spec.get("inspector", "证据锚点"))
        inspector_layout.addWidget(self.inspector, 1)
        split.addWidget(inspector_panel)
        split.setSizes([250, 430, 430])
        self._body_layout.addWidget(split, 1)
        self._body_layout.addWidget(self._table_panel("主张、证据与来源"), 1)

    def _build_workshop_layout(self):
        panel = self._diagram_panel()
        self.diagram.setMinimumHeight(200)
        self._body_layout.addWidget(panel, 2)
        lower = QSplitter(Qt.Orientation.Horizontal)
        lower.addWidget(self._text_panel(
            "Skill 需求输入 / 构建说明",
            "需求描述、输入输出、适用范围、权限边界和验收条件待登记。此视图不执行构建。"
        ))
        lower.addWidget(self._side_panel())
        lower.setSizes([700, 500])
        self._body_layout.addWidget(lower, 3)
        self._body_layout.addWidget(self._table_panel("Skill 注册与历史构建"), 1)

    def _build_sandbox_layout(self):
        top = QSplitter(Qt.Orientation.Horizontal)
        top.setChildrenCollapsible(False)
        top.addWidget(self._diagram_panel())
        top.addWidget(self._side_panel())
        top.setSizes([850, 390])
        self._body_layout.addWidget(top, 3)
        lower = QSplitter(Qt.Orientation.Horizontal)
        lower.addWidget(self._text_panel(
            "输入与执行参数",
            "选择已注册 Skill 后，展示输入 Schema、权限和沙箱约束。当前未执行任何测试。"
        ))
        lower.addWidget(self._text_panel(
            "沙箱输出",
            "[沙箱状态] NOT_RUN\n[策略] 只读 / 隔离\n[结果] 尚无测试运行结果"
        ))
        lower.setSizes([600, 600])
        self._body_layout.addWidget(lower, 2)
        self._body_layout.addWidget(self._table_panel("测试矩阵与回归结果"), 2)

    def _build_table_side_layout(self):
        self._diagram_records(sizes=(850, 390))

    def _build_evidence_detail_layout(self):
        self._add_diagram_row()
        lower = QSplitter(Qt.Orientation.Horizontal)
        lower.setChildrenCollapsible(False)
        lower.addWidget(self._table_panel("经历事实与原始证据"))
        lower.addWidget(self._text_panel(
            "经历拆解与证据定位",
            "情境 → 目标 → 行动 → 决策 → 结果。每一项结论都需要关联原始来源、时间位置和验证状态；缺失内容保持空白。"
        ))
        lower.setSizes([850, 390])
        self._body_layout.addWidget(lower, 2)

    def _build_decision_detail_layout(self):
        self._diagram_records("决策、备选方案与复核条件", sizes=(850, 390))

    def _build_workflow_layout(self):
        self._diagram_records("工作流节点、输入输出与依赖")

    def _build_waterfall_layout(self):
        self._diagram_records("工具调用与执行事件")

    def _build_recovery_layout(self):
        self._diagram_records("异常、重试、回滚与恢复记录", notes=(
            ["故障与影响隔离", "根因与修复尝试", "回归与恢复证据"],
            "只展示已记录的故障、恢复步骤和验证结果；流程节点本身不代表执行成功。",
        ))

    def _build_gallery_layout(self):
        self._diagram_records("成果文件、版本与验收来源")

    def _build_skill_overview_layout(self):
        self._diagram_records("Skill 能力目录与项目映射", notes=(
            ["能力分类", "项目与员工复用", "依赖、权限与评测"],
            "Skill 关系只根据注册表、项目引用和授权记录建立；未连接的能力保持空状态。",
        ))

    def _build_rsi_layout(self):
        self._diagram_records("RSI 周期、候选与发布记录", notes=(
            ["观察与诊断", "候选与独立评测", "发布、监测与回滚"],
            "没有真实 Coordinator 和独立评测记录时，闭环图只表示方法结构，不代表周期已运行。",
        ))

    def _build_feedback_layout(self):
        self._diagram_records("跨域反馈、错题与反思引用", notes=(
            ["业务域原始记录", "RSI 不可变引用", "诊断与独立验证"],
            "跨域只汇总来源 ID；错误正文仍归属个人成长、实践项目或 Skill 域，不复制为第二份事实。",
        ))

    def _build_tracks_layout(self):
        self._diagram_records("数据、模型、Skill、Prompt 与工作流变更")

    def _build_release_layout(self):
        self._diagram_records("发布、观察、拒绝与回滚事件")

    def _build_topology_layout(self):
        self._diagram_records("节点、依赖、权限与状态来源")

    def _build_lineage_layout(self):
        self._diagram_records("数据来源、处理版本与血缘记录")

    def _fill_table(self):
        table = getattr(self, "table_widget", None)
        if table is None:
            return
        table.blockSignals(True)
        table.setRowCount(len(self.filtered))
        for row_index, row in enumerate(self.filtered):
            start_date = row.get("start_date") or row.get("planned_start")
            end_date = row.get("end_date") or row.get("planned_end")
            time_value = f"{start_date} — {end_date}" if start_date and end_date else (_date_value(row, self.spec.get("date_keys")) or "时间待核验")
            source_header = self.spec.get("fields", ["", "", "", "", "来源"])[4]
            if "运行标识" in source_header:
                run_id = row.get("run_id") or row.get("execution_id")
                source_value = f"{run_id} / {row.get('source_ref') or '—'}" if "来源" in source_header else (run_id or "运行标识待核验")
            elif "来源标识" in source_header:
                source_value = row.get("source_id") or row.get("id") or "来源标识待核验"
            else:
                source_value = row.get("source_ref") or row.get("source_id") or "—"
            values = [
                str(row.get("title") or row.get("name") or row.get("label") or row.get("id") or "未命名记录"),
                str(row.get("_entity_type") or ""),
                str(time_value),
                str(row.get("status") or "NOT_VERIFIED"),
                str(source_value),
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value[:180])
                table.setItem(row_index, col, item)
        table.blockSignals(False)

    def _filter(self, *args):
        # NativePage._filter updates self.graph. Since graph aliases the primary
        # PageDiagram212, do not set the same records twice.
        super()._filter(*args)
        if getattr(self, "diagram", None) is not None and self.graph is not self.diagram:
            self.diagram.set_records(self.filtered)
        for diagram in getattr(self, "_secondary_diagrams", []):
            diagram.set_records(self.filtered)

    def _table_selected(self):
        if self.inspector is None or self.table_widget is None:
            return
        row = self.table_widget.currentRow()
        if 0 <= row < len(self.filtered):
            self.inspector.show_record(self.filtered[row])


PAGE_CLASSES_212 = {
    page_id: type(
        "Editorial212_" + page_id.replace(".", "_"),
        (EditorialPage212,),
        {"expected_route": page_id},
    )
    for page_id in PAGE_SPECS_212
}

assert len(PAGE_SPECS_212) == 47, f"GM212_EXPECTED_47_PAGE_SPECS_GOT_{len(PAGE_SPECS_212)}"
assert len(PAGE_CLASSES_212) == 47
assert len(set(PAGE_CLASSES_212.values())) == 47
assert set(PAGE_CLASSES_212).isdisjoint({
    "growth.growth_map", "growth.patterns", "growth.strengths", "growth.code",
    "projects.project_timeline", "projects.project_risks", "projects.project_deliverables",
    "autonomous.ai_employees", "knowledge_data.library", "skills.skill_registry",
    "rsi.candidate_lab", "settings.privacy", "settings.storage_backup",
})

__all__ = ["PAGE_SPECS_212", "PAGE_HTML_LAYOUTS_213", "PAGE_CLASSES_212", "EditorialPage212", "PageDiagram212", "PAGE_STYLE_212"]
