"""Export persisted V3 diagnostic records to structured JSON and JSONL.
Requires the existing adjacent advantage_v31_trace_viewer.py; standard library only.
No LLM calls, source database writes, or hidden reasoning reconstruction.
"""
import argparse
import collections
import datetime
import hashlib
import importlib.util
import json
import pathlib
import sys

STAGES = {
    'evidence': ('source', 'source_text', 'original_text', 'evidence', 'evidence_quote', 'quote', 'provenance'),
    'hypothesis': ('extract', 'extractor', 'extraction', 'hypothesis', 'hypotheses', 'candidate', 'claims'),
    'critique': ('critic', 'critique', 'review', 'issues', 'counter_evidence', 'counterexample'),
    'revision': ('revision', 'revised', 'revisions', 'attempts', 'first_critic'),
    'decision_reason': ('reason', 'reasons', 'rationale', 'failure_reason', 'rejection_reason'),
    'real_feedback': ('feedback', 'gold_label', 'ground_truth', 'verified_outcome'),
}
IDS = ('task_id', 'record_id', 'item_id', 'concept_id', 'event_id', 'evidence_id', 'id')
STATUSES = ('status', 'final_status', 'result_status', 'outcome', 'decision')


def load_viewer():
    source = pathlib.Path(__file__).with_name('advantage_v31_trace_viewer.py')
    if not source.is_file():
        raise RuntimeError('Required existing viewer script not found: ' + str(source))
    spec = importlib.util.spec_from_file_location('growthmentor_v31_viewer', source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def first(obj, names):
    for key in names:
        value = obj.get(key)
        if isinstance(value, (int, str)) and str(value).strip():
            return str(value)
    return None


def collect(obj, names, path='', depth=0):
    if depth > 10:
        return []
    found = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            new_path = path + '.' + str(key) if path else str(key)
            if str(key).lower() in names and value not in (None, '', {}, []):
                found.append({'path': new_path, 'value': value})
            if isinstance(value, (dict, list)):
                found += collect(value, names, new_path, depth + 1)
    elif isinstance(obj, list):
        for index, value in enumerate(obj[:10000]):
            found += collect(value, names, path + '[' + str(index) + ']', depth + 1)
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-dir', required=True)
    args = ap.parse_args()
    run = pathlib.Path(args.run_dir).resolve()
    if not run.is_dir():
        raise RuntimeError('V3 run directory missing: ' + str(run))
    viewer = load_viewer()
    rows, inventory, errors, v3_summary = viewer.extract_rows(run)
    if not inventory:
        raise RuntimeError('No readable JSON/JSONL/SQLite source files')
    tasks = []
    for index, row in enumerate(rows, 1):
        source = row['record']
        loc = row['location']
        stages = {}
        for stage_name, fields in STAGES.items():
            entries = collect(source, fields)
            stages[stage_name] = {'availability': 'RECORDED' if entries else 'NOT_RECORDED', 'entries': entries}
        tid = first(source, IDS)
        if tid is None:
            tid = 'unidentified_' + hashlib.sha256(loc.encode('utf-8')).hexdigest()[:16]
        tasks.append({
            'schema_version': 'advantage_reasoning_trace_v1',
            'record_number': index,
            'task_id': tid,
            'display_name': first(source, ('concept', 'title', 'label', 'name')),
            'status': first(source, STATUSES) or 'NOT_RECORDED',
            'source_location': loc,
            'stages': stages,
            'raw_persisted_record': source,
            'gold_label_verified': False,
            'hidden_chain_of_thought_reconstructed': False,
        })
    # Keep raw persisted rows, but produce one structured trace per explicit task ID.
    grouped = {}
    unidentified = []
    for row in tasks:
        tid = row['task_id']
        if tid.startswith('unidentified_'):
            unidentified.append(row)
            continue
        if tid not in grouped:
            grouped[tid] = {
                'schema_version': 'advantage_reasoning_trace_v1',
                'task_id': tid, 'display_name': row['display_name'],
                'status': row['status'], 'source_locations': [],
                'stages': {name: {'availability': 'NOT_RECORDED', 'entries': []} for name in STAGES},
                'raw_persisted_records': [], 'gold_label_verified': False,
                'hidden_chain_of_thought_reconstructed': False,
            }
        target = grouped[tid]
        target['source_locations'].append(row['source_location'])
        target['raw_persisted_records'].append(row['raw_persisted_record'])
        if row['status'] != 'NOT_RECORDED':
            target['status'] = row['status']
        if not target['display_name'] and row['display_name']:
            target['display_name'] = row['display_name']
        for name in STAGES:
            if row['stages'][name]['entries']:
                target['stages'][name]['availability'] = 'RECORDED'
                for entry in row['stages'][name]['entries']:
                    if entry not in target['stages'][name]['entries']:
                        target['stages'][name]['entries'].append(entry)
    unique_tasks = list(grouped.values())
    now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out = run.parent.parent / 'advantage_trace_v31' / run.name / ('json_' + now)
    out.mkdir(parents=True, exist_ok=False)
    with (out / 'task_traces.jsonl').open('w', encoding='utf-8') as handle:
        for item in unique_tasks:
            handle.write(json.dumps(item, ensure_ascii=False, default=str) + '\n')
    with (out / 'unidentified_records.jsonl').open('w', encoding='utf-8') as handle:
        for item in unidentified:
            handle.write(json.dumps(item, ensure_ascii=False, default=str) + '\n')
    counts = dict(collections.Counter(t['status'] for t in unique_tasks))
    missing = {name: sum(t['stages'][name]['availability'] == 'NOT_RECORDED' for t in unique_tasks) for name in STAGES}
    expected = v3_summary.get('task_count') if isinstance(v3_summary, dict) else None
    known_ids = set(grouped)
    complete = bool(unique_tasks) and not errors and expected is not None and len(known_ids) == expected
    report = {
        'schema_version': 'advantage_reasoning_trace_v1',
        'reconstruction_status': 'COMPLETE' if complete else 'INCOMPLETE',
        'source_v3_run': str(run),
        'expected_tasks_from_v3_summary': expected,
        'persisted_records_found': len(tasks),
        'unidentified_records': len(unidentified),
        'structured_task_traces': len(unique_tasks),
        'distinct_explicit_task_ids': len(known_ids),
        'structured_task_status_counts': counts,
        'missing_stage_records': missing,
        'source_files_sha256': inventory,
        'read_errors': errors,
        'original_v3_summary': v3_summary,
        'semantic_accuracy': 'NOT_MEASURED',
        'model_calls': 0,
        'source_files_modified': False,
        'p5_rsi_modified': False,
        'warning': 'Only records with an explicit task ID are merged. Unidentified rows are separate; absent stages are NOT_RECORDED.'
    }
    (out / 'summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')
    (out / 'read_errors.json').write_text(json.dumps(errors, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('JSON_OUTPUT:', out)
    print('PERSISTED_RECORDS:', len(tasks), 'DISTINCT_EXPLICIT_IDS:', len(known_ids), 'UNIDENTIFIED:', len(unidentified))
    print('RECONSTRUCTION:', report['reconstruction_status'])
    print('SUMMARY:', out / 'summary.json')
    print('TASK_TRACES:', out / 'task_traces.jsonl')
    if not complete:
        print('WARNING: incomplete reconstruction; inspect summary.json')
        return 2
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        print('V3.1 JSON EXPORT FAILED:', type(exc).__name__, str(exc), file=sys.stderr)
        sys.exit(1)
