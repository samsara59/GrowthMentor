# -*- coding: utf-8 -*-
"""Find an actual official ChatGPT export and import via GrowthMentor V1.3.

No scraping of ChatGPT account. Never claims complete archive without
conversations.json, and leaves existing domain databases untouched.
"""
from __future__ import annotations
import argparse, hashlib, json, pathlib, shutil, subprocess, sys, zipfile

def archive_has_conversations(path):
    try:
        if path.suffix.lower()=='.json':
            with path.open('rb') as f: header=f.read(150000)
            return b'mapping' in header or b'conversations' in header
        if path.suffix.lower()!='.zip': return False
        with zipfile.ZipFile(path) as z:
            return sum(pathlib.PurePosixPath(n).name.lower()=='conversations.json' for n in z.namelist())==1
    except (OSError,zipfile.BadZipFile,ValueError):
        return False

def run(root,export=None):
    root=pathlib.Path(root)
    watcher=root/'scripts/watch_data_inbox.py'
    if not watcher.is_file():raise RuntimeError('V1_3_INBOX_IMPORTER_MISSING: install official GrowthMentor DataInbox V1.3 first')
    if export:
        src=pathlib.Path(export)
        if not src.is_file():raise FileNotFoundError(str(src))
        if not archive_has_conversations(src):raise ValueError('NOT_OFFICIAL_CHATGPT_CONVERSATIONS_EXPORT')
    else:
        downloads=pathlib.Path.home()/'Downloads'
        possibilities=sorted((p for p in downloads.glob('*.zip') if archive_has_conversations(p)),key=lambda p:p.stat().st_mtime,reverse=True)
        if not possibilities:
            print(json.dumps({'status':'FULL_EXPORT_NOT_FOUND','source_coverage':'PARTIAL_CONTEXT_ONLY',
             'note':'Cannot recover all account chats without a complete ChatGPT conversations.json export'},ensure_ascii=False));return 3
        src=possibilities[0]
    dst=root/'data/inbox'/src.name
    dst.parent.mkdir(parents=True,exist_ok=True)
    shash=hashlib.sha256(src.read_bytes()).hexdigest()
    if dst.is_file():
        if hashlib.sha256(dst.read_bytes()).hexdigest()!=shash:raise RuntimeError('INBOX_FILENAME_COLLISION')
        print('ALREADY_IN_INBOX_SHA256_MATCH:',dst)
    else:
        temp=dst.with_suffix(dst.suffix+'.tmp')
        shutil.copy2(src,temp)
        if hashlib.sha256(temp.read_bytes()).hexdigest()!=shash:raise RuntimeError('COPY_SHA256_MISMATCH')
        temp.replace(dst)
        print('COPIED_TO_EXISTING_V13_INBOX:',dst)
    cmd=[sys.executable,str(watcher),'--root',str(root),'--once','--stable-seconds','0']
    proc=subprocess.run(cmd,cwd=str(root),capture_output=True,text=True,encoding='utf8',errors='replace')
    print(proc.stdout)
    if proc.returncode:
        print(proc.stderr,file=sys.stderr);raise RuntimeError('V13_IMPORT_FAILED_EXIT_'+str(proc.returncode))
    refresh=root/'scripts/refresh_gm_chat_views_v15.py'
    if refresh.is_file():
        subprocess.run([sys.executable,str(refresh),'--root',str(root)],cwd=str(root),check=True)
    print('IMPORT_REQUEST_EXECUTED; open 成长与经验 -> 人生时间线 -> 聊天与实践轨迹 -> 刷新轨迹')
    print('NOTE: V1.3 source manifests record import coverage; do not infer all missing/deleted chats from export')
    return 0

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--root',default=str(pathlib.Path(__file__).resolve().parents[1]));a.add_argument('--export',default=None)
    args=a.parse_args()
    try:sys.exit(run(args.root,args.export))
    except Exception as e:
        print(type(e).__name__+': '+str(e),file=sys.stderr);sys.exit(2)
