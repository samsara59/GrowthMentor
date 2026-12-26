# -*- coding: utf-8 -*-
"""Regenerate read-only page projections from GrowthMentor existing timeline sources.

Does not touch authoritative project, experience, feedback, or central databases.
"""
from __future__ import annotations
import argparse, collections, json, os, pathlib, sys, tempfile


def atomic_json(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=path.parent,delete=False,prefix='.gm_v15_',suffix='.tmp') as out:
        json.dump(obj,out,ensure_ascii=False,indent=2);out.write('\n');temp=pathlib.Path(out.name)
    os.replace(temp,path)


def atomic_jsonl(path,rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=path.parent,delete=False,prefix='.gm_v15_',suffix='.tmp') as out:
        for item in rows:
            out.write(json.dumps(item,ensure_ascii=False,sort_keys=True)+'\n')
        temp=pathlib.Path(out.name)
    os.replace(temp,path)


def build(root):
    root=pathlib.Path(root)
    sys.path.insert(0,str(root))
    from app.desktop.chat_trajectory_repository import load_trajectory
    from app.desktop.chat_trajectory_enrichment import enrich, TOPIC_RULES
    raw,stats=load_trajectory(root,max_events=200000)
    records=[enrich(r) for r in raw]
    themes=collections.defaultdict(list)
    for r in records:
        if r.get('source_role')=='assistant':
            continue
        for topic in r['analysis']['topics']:
            themes[(r.get('project_id') or 'unknown',topic)].append(r)
    patterns=[]
    for (project,topic),items in sorted(themes.items(),key=lambda x:(-len(x[1]),x[0])):
        if len(items)<2:continue
        patterns.append(dict(id=f'pattern:{project}:{topic}', project_id=project, title=f'{topic}的重复讨论线索',
          evidence_refs=[r.get('source_ref') for r in items[:40]],evidence_count=len(items),
          hypothesis=f'在 {project} 的可读取聊天记录中多次涉及“{topic}”；这仅反映讨论频率，不证明行为习惯或能力。',
          review_status='HYPOTHESIS', confirmed_experience=False))
    derived=root/'data/storage/chat_history/derived'
    bypage=collections.defaultdict(list)
    for r in records:
        a=r['analysis']
        obj={k:r.get(k) for k in ('event_id','chat_recorded_at','time_precision','occurred_at','project_id','project_label','title','category','source_kind','source_ref','fact_status')}
        obj.update(value_level=a['value_level'],value_reason=a['value_reason'],distilled_statement=a['distilled_statement'],
                   candidate_type=a['candidate_type'],topics=a['topics'],evidence_excerpt=str(r.get('evidence') or '')[:600],
                   target_page=a['target_page'],verification_status='PROPOSED_NOT_VERIFIED')
        bypage[a['target_page']].append(obj)
    coverage={'contract_version':'GrowthMentor_DataContract_V1.0.0','data_kind':'read_only_view_projection',
      'account_export_complete':False,'full_history_coverage':'UNDETERMINED',
      'source_coverage':stats.get('source_coverage'),'record_count':len(records),
      'chatgpt_exported_messages_read':stats.get('exported_messages',0),
      'value_counts':dict(collections.Counter(r['analysis']['value_level'] for r in records)),
      'event_time_notice':'chat_recorded_at is recorded source time; historical summary dates may NOT equal original ChatGPT message time; occurred_at is null without evidence',
      'business_write_count':0,'source_errors':stats.get('errors',[]),
      'time_min':min((r['chat_recorded_at'] for r in records if r.get('chat_recorded_at')),default=None),
      'time_max':max((r['chat_recorded_at'] for r in records if r.get('chat_recorded_at')),default=None),
      'truncated':bool(stats.get('truncated'))}
    atomic_json(derived/'page_view_models.json',dict(schema='GrowthMentor.ReadOnlyPageProjection.v1',coverage=coverage,pages=dict(bypage)))
    atomic_json(derived/'pattern_hypotheses.json',dict(schema='GrowthMentor.PatternHypotheses.v1',patterns=patterns))
    methods=[]
    for name, (rule, verification) in TOPIC_RULES.items():
        hits=[p for p in patterns if p['title']==name+'的重复讨论线索']
        if not hits: continue
        refs=[]
        for hit in hits:
            for r in hit['evidence_refs']:
                if r not in refs:refs.append(r)
        methods.append(dict(id='candidate-method:'+name,title=name+'的经验规则候选',
            method_statement=rule,verification_step=verification,source_refs=refs[:100],
            related_pattern_ids=[p['id'] for p in hits],review_status='HYPOTHESIS',
            evidence_scope='chat discussion only; not independently validated personal experience'))
    atomic_json(derived/'method_candidates.json',dict(schema='GrowthMentor.MethodCandidates.v1',methods=methods))
    atomic_json(derived/'coverage_report.json',coverage)
    atomic_jsonl(derived/'insights.jsonl',(
        dict(event_id=r.get('event_id'),source_ref=r.get('source_ref'),project_id=r.get('project_id'),
             chat_recorded_at=r.get('chat_recorded_at'),occurred_at=r.get('occurred_at'),
             title=r.get('title'),analysis=r['analysis']) for r in records))
    print(json.dumps({'status':'READ_ONLY_VIEW_PROJECTION_GENERATED','record_count':len(records),'pattern_hypotheses':len(patterns),
      'projection_path':str(derived/'page_view_models.json'),'coverage':coverage},ensure_ascii=False,indent=2))
    return coverage

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--root',default=str(pathlib.Path(__file__).resolve().parents[1]));args=ap.parse_args()
    build(args.root)
