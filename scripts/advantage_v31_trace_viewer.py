"""GrowthMentor V3.1: read-only diagnostic decision-trace viewer.

Reads existing V3 run JSON/JSONL/SQLite, makes an evidence-linked HTML report.
Does NOT call an LLM, infer private chain-of-thought, modify a source database,
or mark any unsupported claim as verified. Standard library only.
"""
import argparse
import collections
import datetime as dt
import sys
import html
import json
import pathlib

_PROJECT_ROOT = str(pathlib.Path(__file__).resolve().parents[1])
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from app.core.sqlite_utils import readonly_sqlite
from app.core.value_codec import sha256_file as digest_file

MAX_FILE = 30 * 1024 * 1024
MAX_ROWS = 10000
MAX_CELL = 16000
GENERATED = {'v31_reasoning_trace.html', 'v31_trace_summary.json'}
STATUS_KEYS = ('status', 'decision', 'result_status', 'final_status', 'outcome')
ID_KEYS = ('task_id', 'item_id', 'record_id', 'concept_id', 'event_id', 'evidence_id', 'id', 'concept', 'title', 'label', 'name')
TRACE_KEYS = {
    '证据输入': ('source', 'source_text', 'original_text', 'evidence', 'evidence_quote', 'quote', 'provenance'),
    '提炼与假设': ('extract', 'extractor', 'extraction', 'hypothesis', 'hypotheses', 'candidate', 'claims', 'method', 'principle'),
    '批判与反证': ('critic', 'critique', 'criticism', 'review', 'issues', 'counter_evidence', 'counterexample', 'contradiction'),
    '修订记录': ('revision', 'revise', 'revised', 'revisions', 'retry', 'attempts'),
    '裁决依据': ('reason', 'reasons', 'decision', 'status', 'rationale', 'failure_reason', 'rejection_reason'),
}

def decode(value):
    if isinstance(value, str) and value.lstrip().startswith(('{','[')) and len(value) < 4_000_000:
        try:
            return decode(json.loads(value))
        except (ValueError, TypeError, RecursionError):
            pass
    if isinstance(value, dict):
        return {str(k): decode(v) for k, v in value.items()}
    if isinstance(value, list):
        return [decode(v) for v in value]
    if isinstance(value, bytes):
        return '<BINARY DATA: %d BYTES>' % len(value)
    return value

def candidate_rows(value, location, depth=0):
    if depth > 12:
        return
    if isinstance(value, dict):
        # Include any complete record or node containing status, critic, evidence, etc.
        keys = {str(k).lower() for k in value}
        is_record = bool(keys.intersection(STATUS_KEYS)) or bool(keys.intersection(
            ('critic', 'critique', 'extract', 'candidate', 'evidence_quote', 'failure_reason', 'revision')))
        if is_record:
            yield location, value
        for k, v in value.items():
            if isinstance(v, (dict, list)):
                yield from candidate_rows(v, location + '/' + str(k), depth + 1)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            if isinstance(v, (dict, list)):
                yield from candidate_rows(v, location + '/' + str(i), depth + 1)

def extract_rows(run):
    rows = []
    inventory = []
    errors = []
    summary = None
    files = sorted(p for p in run.rglob('*') if p.is_file() and p.name not in GENERATED)
    for p in files:
        ext = p.suffix.lower()
        if ext not in ('.json', '.jsonl', '.sqlite', '.sqlite3', '.db'):
            continue
        rel = str(p.relative_to(run))
        if ext in ('.json', '.jsonl') and p.stat().st_size > MAX_FILE:
            errors.append(rel + ': skipped oversized file')
            continue
        try:
            file_hash = digest_file(p)
            inventory.append({'path': rel, 'sha256': file_hash, 'bytes': p.stat().st_size})
            if ext == '.json':
                obj = decode(json.loads(p.read_text(encoding='utf-8-sig')))
                if isinstance(obj, dict) and any(k in obj for k in ('status_counts','task_count','counts','source_v2_run')):
                    if summary is None or ('status_counts' in obj and 'status_counts' not in summary):
                        summary = obj
                for loc, entry in candidate_rows(obj, rel):
                    rows.append({'location': loc, 'record': entry})
            elif ext == '.jsonl':
                with p.open(encoding='utf-8-sig') as f:
                    for i, line in enumerate(f, 1):
                        if i > MAX_ROWS:
                            errors.append(rel + ': row cap reached')
                            break
                        if not line.strip():
                            continue
                        obj = decode(json.loads(line))
                        for loc, entry in candidate_rows(obj, f'{rel}:{i}'):
                            rows.append({'location': loc, 'record': entry})
            else:
                with readonly_sqlite(p, timeout=5, query_only=True) as con:
                    tables = [x[0] for x in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
                    for table in tables:
                        escaped = '"' + table.replace('"','""') + '"'
                        for i, sqlrow in enumerate(con.execute(f'SELECT * FROM {escaped} LIMIT {MAX_ROWS}'), 1):
                            obj = decode(dict(sqlrow))
                            for loc, entry in candidate_rows(obj, f'{rel}/{table}:{i}'):
                                rows.append({'location': loc, 'record': entry})
        except Exception as exc:
            errors.append(rel + ': ' + type(exc).__name__ + ': ' + str(exc)[:200])
    return rows, inventory, errors, summary

def first_value(obj, names):
    for k in names:
        v = obj.get(k)
        if v is not None and str(v).strip():
            if isinstance(v, (dict, list)):
                return json.dumps(v, ensure_ascii=False)
            return str(v)
    return ''

def fragments(obj, names, depth=0):
    if depth > 7:
        return []
    found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in names and v not in ('', None, [], {}):
                s = json.dumps(v, ensure_ascii=False, indent=2) if isinstance(v, (dict,list)) else str(v)
                found.append((str(k), s[:MAX_CELL]))
            if isinstance(v, (dict, list)):
                found.extend(fragments(v, names, depth+1))
    elif isinstance(obj, list):
        for v in obj[:100]:
            if isinstance(v, (dict, list)):
                found.extend(fragments(v, names, depth+1))
    return found[:15]

def h(s):
    return html.escape(str(s), quote=True)

def preview(s, n=150):
    return s[:n] + ('…' if len(s)>n else '')

def make_html(run, rows, inventory, errors, summary):
    canonical = []
    statuses = collections.Counter()
    for ent in rows:
        obj = ent['record']
        status = first_value(obj, STATUS_KEYS) or '状态字段缺失'
        item_id = first_value(obj, ID_KEYS) or ent['location']
        statuses[status] += 1
        detail = []
        absent = []
        for section, names in TRACE_KEYS.items():
            matched = fragments(obj, names)
            if matched:
                blocks = ''.join('<div class="kv"><span>'+h(k)+'</span><pre>'+h(v)+'</pre></div>' for k,v in matched)
                detail.append('<section><h4>'+h(section)+'</h4>'+blocks+'</section>')
            else:
                absent.append(section)
                detail.append('<section><h4>'+h(section)+'</h4><p class="missing">该记录未保存对应字段；不推断模型内部过程。</p></section>')
        raw = json.dumps(obj, ensure_ascii=False, indent=2, default=str)
        detail.append('<details><summary>原始持久化记录（完整字段）</summary><pre>'+h(raw[:100000])+'</pre></details>')
        canonical.append({'id':item_id,'status':status,'location':ent['location'],'html':''.join(detail),'missing':absent})
    status_count_html = ''.join(f'<li><code>{h(k)}</code>：{v} 条持久化记录</li>' for k,v in statuses.most_common())
    summary_html = '<pre>'+h(json.dumps(summary, ensure_ascii=False, indent=2))+'</pre>' if summary else '<p>未发现带任务统计的汇总 JSON；请以控制台日志为准。</p>'
    cards = []
    for i,r in enumerate(canonical,1):
        badge = h(r['status'])
        cards.append(f'<article class="task" data-search="{h((r["status"]+" "+r["id"]+" "+r["location"]).lower())}">'
                     f'<details><summary><strong>#{i} {h(preview(r["id"]))}</strong><em>{badge}</em>'
                     f'<small>{h(r["location"])}</small></summary>{r["html"]}</details></article>')
    files_html = ''.join('<tr><td>'+h(x['path'])+'</td><td>'+str(x['bytes'])+'</td><td><code>'+x['sha256']+'</code></td></tr>' for x in inventory)
    errors_html = ''.join('<li>'+h(e)+'</li>' for e in errors) or '<li>无文件读取错误</li>'
    template = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>GrowthMentor V3.1 可审计分析轨迹</title>
<style>body{font-family:system-ui,-apple-system,"Microsoft YaHei",sans-serif;max-width:1120px;margin:30px auto;padding:0 20px;background:#f7f8fa;color:#1e2631;line-height:1.55}h1{margin-bottom:5px}p.hint{color:#596779}article,.panel{background:white;border:1px solid #d8dfe6;border-radius:10px;padding:14px 18px;margin:12px 0;overflow-wrap:anywhere}details>summary{cursor:pointer}article summary{display:flex;gap:12px;flex-wrap:wrap;align-items:center}em{font-size:12px;font-style:normal;background:#eef2f6;padding:3px 8px;border-radius:6px}small{color:#687789}section{border-top:1px solid #ebedf0;margin-top:12px;padding-top:7px}h4{margin:7px 0}.kv{margin:6px 0}.kv span{font-weight:650;font-size:13px}pre{white-space:pre-wrap;word-break:break-word;background:#f3f5f7;border-radius:6px;padding:12px;font-size:12px;max-height:420px;overflow:auto}.missing{color:#9b553a}input{padding:12px;border-radius:8px;border:1px solid #b9c4cd;width:100%;box-sizing:border-box;margin:12px 0}table{border-collapse:collapse;width:100%;font-size:12px}td,th{border:1px solid #dbe0e6;padding:7px;word-break:break-all}code{word-break:break-all}</style></head><body>
<h1>GrowthMentor V3.1：可审计分析轨迹</h1><p class="hint">只读重建已有持久化记录。展示的是可核验证据与显式决策解释，不是模型隐藏的内部思维链；缺少的步骤不补写。</p>
<div class="panel"><strong>输入目录：</strong>@@RUN@@<p><strong>解析到的记录数量：</strong>@@N@@（可能存在嵌套或多文件重复，不等于任务数）</p><p><strong>记录中出现的状态：</strong></p><ul>@@STATUS@@</ul></div>
<div class="panel"><h2>原始运行汇总</h2>@@SUMMARY@@</div>
<h2>逐条分析记录</h2><input id="search" type="search" placeholder="筛选名称、状态、原始文件路径" oninput="filterRecords()"/><p id="shown"></p>@@CARDS@@
<div class="panel"><h2>读取错误与缺失</h2><ul>@@ERRORS@@</ul></div>
<div class="panel"><h2>输入文件 SHA-256（读取时）</h2><table><thead><tr><th>文件</th><th>字节</th><th>SHA-256</th></tr></thead><tbody>@@FILES@@</tbody></table></div>
<script>function filterRecords(){const q=document.getElementById('search').value.toLowerCase();const items=[...document.querySelectorAll('article.task')];let shown=0;for(const item of items){const ok=item.dataset.search.includes(q);item.hidden=!ok;if(ok)shown++;}document.getElementById('shown').textContent='当前展示 '+shown+' / '+items.length+' 条记录'}filterRecords()</script></body></html>'''
    return template.replace('@@RUN@@',h(run)).replace('@@N@@',str(len(canonical))).replace('@@STATUS@@',status_count_html).replace('@@SUMMARY@@',summary_html).replace('@@CARDS@@','\n'.join(cards)).replace('@@ERRORS@@',errors_html).replace('@@FILES@@',files_html)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run-dir',required=True)
    args=ap.parse_args()
    run=pathlib.Path(args.run_dir).resolve()
    if not run.is_dir():
        raise SystemExit('RUN DIRECTORY NOT FOUND: '+str(run))
    rows, inventory, errors, summary=extract_rows(run)
    if not inventory:
        raise SystemExit('NO JSON/JSONL/SQLITE FOUND: '+str(run))
    html_path=run/'v31_reasoning_trace.html'
    report_path=run/'v31_trace_summary.json'
    report={'version':'v31_read_only_trace','run_dir':str(run),'records_found':len(rows),'source_files':inventory,'source_read_errors':errors,'note':'Parsed records are not necessarily unique tasks. Evidence and critic validity require independent evaluation.','summary_from_source':summary,'timestamp_utc':dt.datetime.now(dt.timezone.utc).isoformat()}
    html_path.write_text(make_html(run,rows,inventory,errors,summary),encoding='utf-8')
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('V3.1 READ-ONLY REPORT: COMPLETE')
    print('SOURCE FILES READ:',len(inventory))
    print('PERSISTED RECORDS FOUND:',len(rows))
    print('READ ERRORS:',len(errors))
    print('HTML:',html_path)
    print('SUMMARY:',report_path)
    print('MODEL CALLS: 0; TRAINING: NO; EXISTING ARTIFACTS MODIFIED: NO')

if __name__ == '__main__':
    main()
