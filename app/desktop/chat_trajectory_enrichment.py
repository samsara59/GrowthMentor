# -*- coding: utf-8 -*-
"""Deterministic provenance-preserving interpretation of chat-source records.

This is a candidate classification, not confirmation of lived events, completed
work or personality traits. Designed for the existing GrowthMentor V1.4 panel.
"""
from __future__ import annotations
import hashlib
import re

VALUE_CN = {'HIGH': '高价值线索', 'MEDIUM': '一般价值', 'LOW': '低增量', 'UNCLASSIFIED': '待分类'}
CATALOG = {
    'architecture_decision': ('HIGH', '用户明确的架构或产品取舍，可用于重构决策史', '决策候选', '决策中心'),
    'data_rule_decision': ('HIGH', '涉及数据事实边界和持久化规则，应纳入系统约束', '数据规则候选', '知识与方法'),
    'data_design_request': ('HIGH', '涉及长期兼容性和跨来源数据接入要求', '数据需求候选', '数据导入工作台'),
    'skill_design_request': ('HIGH', '涉及技能组织与复用设计', '设计原则候选', 'Skill 工坊'),
    'observed_runtime_failure': ('HIGH', '包含运行失败线索，适合关联问题与回归证据', '问题证据候选', '项目错题本'),
    'engineering_diagnosis': ('HIGH', '包含故障诊断上下文，适合形成可检验的修正规则', '诊断候选', '项目错题本'),
    'design_feedback': ('HIGH', '明确指出设计与目标之间的差异', '反馈候选', '项目反思中心'),
    'quality_audit': ('HIGH', '涉及可审计的质量边界或缺陷', '质量证据候选', '项目错题本'),
    'observed_test_result': ('MEDIUM', '测试输出是重要证据，但仍需关联运行环境及原始日志', '测试证据候选', '项目资料与证据'),
    'observed_install_result': ('MEDIUM', '安装状态来自用户粘贴的日志，尚非独立确认', '安装证据候选', '项目资料与证据'),
    'observed_warning': ('MEDIUM', '运行警告可作为诊断线索，需确认影响范围', '告警候选', '项目错题本'),
    'observed_runtime_wait': ('MEDIUM', '运行等待情况需结合进程、退出码及后续结果确认', '运行线索候选', '项目资料与证据'),
    'design_request': ('MEDIUM', '表达期望功能；尚不能认定已经实现', '产品需求候选', '项目任务与里程碑'),
    'engineering_request': ('MEDIUM', '表达下一步工作要求，不代表已完成', '行动意图候选', '项目任务与里程碑'),
    'ingestion_issue': ('HIGH', '暴露历史数据导入的阻塞条件', '问题线索候选', '数据导入工作台'),
    'ingestion_request': ('MEDIUM', '明确数据接入范围，不代表已导入全量数据', '导入需求候选', '数据导入工作台'),
    'scope_question': ('MEDIUM', '涉及实施边界，尚需以权威文档确认', '范围问题候选', '项目详情'),
}
TOPICS = (
 ('界面一致性', ('html','界面','ui','页面','pyside6','截图','布局','视觉')),
 ('真实数据接入', ('数据','导出','导入','数据库','源','存储','聊天','时间线')),
 ('工程验证与恢复', ('报错','失败','回归','测试','崩溃','修复','超时','报错','警告','安装','测试')),
 ('AI员工与Skill', ('ai员工','skill','员工','组织树','agent','模型')),
 ('研究与时序算法', ('时序','算法','世界模型','分割','论文','rsi')),
 ('实践与认知飞轮', ('复盘','经验','反思','认知','成长','优势','实践')),
)

TOPIC_RULES = {
 '界面一致性': ('将 HTML 原型作为页面契约，逐页核对层级、主视觉、交互和真实数据，而不是以控件存在或测试通过替代验收。',
                '同一窗口尺寸对照 HTML 与 PySide6 截图；校验每个业务页的数据读取与点击结果。'),
 '真实数据接入': ('来源内容与推断结论必须分层保存；保留消息 ID、来源、真实事件时间、录入时间、证据与验证状态，避免把聊天变成虚构经历。',
                '同源幂等导入，缺失真实发生时间时不得强行写入人生事实时间线。'),
 '工程验证与恢复': ('区分安装日志、测试输出、真实 GUI 验收和长期有效性；先定位根因再更改代码，并保存回滚与反例。',
                '记录根因、补丁文件哈希、覆盖的回归用例和安装后的真实运行状态。'),
 'AI员工与Skill': ('AI 员工角色层级与 Skill 授权是不同关系；不能把同级工作角色随意绘制成上下级。',
                '对照真实 Agent Registry 和 Skill grant，检查实际层级、能力及授权。'),
 '研究与时序算法': ('研究与模型方法的修改应回到原始任务约束、实验日志和对照结果，不以文字承诺代替复现实验。',
                '比对模型原式、修改 diff、运行环境、真实指标和独立测试。'),
 '实践与认知飞轮': ('围绕真实实践、任务、协作、结果证据、复盘、认知更新和下一轮实践形成可追溯闭环。',
                '每条方法应链接至少一条实践事件、一项结果证据及适用边界，缺证据时标为候选。'),
}


def topics_of(record):
    text = (' '.join(str(record.get(k) or '') for k in ('title','evidence','project_label'))).lower()
    return [name for name,words in TOPICS if any(w in text for w in words)] or ['其他主题']

def classify(record):
    kind = str(record.get('category') or '').strip()
    role = str(record.get('source_role') or '').lower()
    source_kind = str(record.get('source_kind') or '')
    evidence = str(record.get('evidence') or '')
    title = str(record.get('title') or '').strip()
    if source_kind == 'exported_chat_message':
        if role != 'user':
            level, why, typ, page = ('LOW', 'AI 回复不能直接证明用户真实行为；保留原文供检索', '聊天资料', '聊天与实践轨迹')
        elif re.search(r'\b(Traceback|FAIL|ERROR|passed|exit_code)\b|报错|失败|异常|回归',evidence,re.I):
            level, why, typ, page = ('MEDIUM','用户消息含技术诊断线索，需和日志来源互证','诊断候选','项目错题本')
        elif re.search(r'决定|确定|要求|应该|不要|必须|采用|改成|重构|设计|目标',evidence):
            level, why, typ, page = ('MEDIUM','用户提出具体意图或设计要求；并非完成结果','需求或决策线索','项目决策中心')
        elif not evidence.strip() or len(evidence.strip()) < 8:
            level, why, typ, page = ('LOW','片段信息不足，暂不支持提炼','资料线索','聊天与实践轨迹')
        else:
            level, why, typ, page = ('UNCLASSIFIED','需结合上下文才能确定长期价值','未分类消息','聊天与实践轨迹')
    else:
        level, why, typ, page = CATALOG.get(kind, ('UNCLASSIFIED','当前分类未覆盖，不进行强行断言','待分析线索','聊天与实践轨迹'))
    if source_kind == 'prior_conversation_context_summary':
        why += '；仅有历史摘要，缺少逐字聊天来源'
    status = str(record.get('fact_status') or '')
    title = title or evidence[:100].replace('\n',' ')
    extracted = f'记录了“{title}”这一讨论线索。'
    if typ in ('问题证据候选','诊断候选','质量证据候选','问题线索候选'):
        extracted += ' 应寻找原始日志、对应版本和复测结果，才能形成错题闭环。'
    elif '决策' in typ or '需求' in typ or '原则' in typ:
        extracted += ' 只确定讨论或要求已提出，不代表落实。'
    elif '测试' in typ or '安装' in typ:
        extracted += ' 日志反映报告过的结果，仍需独立核验。'
    else:
        extracted += ' 需与其他事件及独立证据关联后再形成经验结论。'
    topics=topics_of(record)
    return dict(value_level=level, value_label=VALUE_CN[level], value_reason=why,
      distilled_statement=extracted, candidate_type=typ, target_page=page,
      topics=topics, suggested_principle=TOPIC_RULES.get(topics[0],(None,None))[0],
      verification_step=TOPIC_RULES.get(topics[0],(None,None))[1],
      review_status='PROPOSED', event_verified=False,
      evidence_class='user_message_excerpt' if source_kind == 'user_message_excerpt'
       else 'historical_context_summary' if source_kind == 'prior_conversation_context_summary'
       else 'chatgpt_export_message' if source_kind == 'exported_chat_message' else source_kind,
      time_interpretation=('historical_summary_date_not_verified_chat_timestamp' if source_kind == 'prior_conversation_context_summary' and str(record.get('time_precision')) == 'day' else 'message_timestamp_or_partial_excerpt'),
      limitation='只有真实发生时间与独立证据被证明时，才能写入现实人生事件和已完成成果',
      source_hash=hashlib.sha256((str(record.get('source_ref'))+'|'+evidence).encode('utf8')).hexdigest())


def enrich(record):
    copy=dict(record)
    if not isinstance(copy.get('analysis'),dict):
        copy['analysis']=classify(copy)
    return copy
