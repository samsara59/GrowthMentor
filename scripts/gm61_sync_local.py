# -*- coding: utf-8 -*-
"""Read known GrowthMentor repositories in SQLite read-only mode; never DDL.

Only registered, known source paths are examined, not a drive-wide crawl.
Writes a derived JSON snapshot under data/gm61/live only. Old snapshot is backed up.
This does not claim to connect every canonical entity or confirm business truth.
"""
from __future__ import annotations
import argparse
import json
import pathlib
import sys

if not __package__:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.desktop.workspace_sources import scan, scan_sqlite, TABLES

__all__ = ["TABLES", "scan", "scan_sqlite", "main"]


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--max-rows-per-table',type=int,default=2500);p.add_argument('--dry-run',action='store_true');args=p.parse_args()
    root=pathlib.Path(args.root).resolve(); dest=root/'data'/'gm61'/'live'/'canonical_snapshot.json'
    if not (root/'data'/'gm61'/'page_index.json').is_file():raise SystemExit('GM61_NOT_INSTALLED')
    snap=scan(root,max(1,min(args.max_rows_per_table,10000)))
    summary={'sources':{k:v['provider_status'] for k,v in snap['sources'].items()},'entities':{k:len(v['rows']) for k,v in snap['entities'].items()}}
    if args.dry_run:print(json.dumps(summary,ensure_ascii=False,indent=2));return
    dest.parent.mkdir(exist_ok=True,parents=True)
    if dest.exists():
        backup=dest.with_name(dest.name+'.backup');backup.write_bytes(dest.read_bytes())
    temp=dest.with_name(dest.name+'.tmp');temp.write_text(json.dumps(snap,ensure_ascii=False,indent=2),encoding='utf8');temp.replace(dest)
    print('GM61_LOCAL_SOURCE_SYNC: PASS (READ_ONLY_SOURCE)')
    print(json.dumps(summary,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
