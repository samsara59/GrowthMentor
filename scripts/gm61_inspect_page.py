# -*- coding: utf-8 -*-
from __future__ import annotations
import argparse,json,pathlib,sys

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--root',required=True);ap.add_argument('--page');ap.add_argument('--list',action='store_true');a=ap.parse_args()
    root=pathlib.Path(a.root).resolve();sys.path.insert(0,str(root))
    from app.desktop.gm61_page_data import list_pages,load_page,coverage
    if a.list:
        for x in list_pages(root):print(x['page_id'],x['title'],x['snapshot_status'])
    elif a.page:
        page=load_page(root,a.page)
        print(json.dumps({'page_id':page['page_id'],'title':page['title'],'visualization_type':page['visualization_type'],
                          'snapshot_status':page['snapshot_status'],'canonical_provider_status':page['provider_status'],
                          'sections':{k:{'count':x['count'],'status':x['status']} for k,x in page['sections'].items()},
                          'live':{k:{'count':x['count'],'status':x['provider_status']} for k,x in page['live_authority'].items()},
                          'primary_view':page['primary_view'] if a.page=='growth.life_timeline' else '<available>'},ensure_ascii=False,indent=2))
    else:print(json.dumps(coverage(root),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
