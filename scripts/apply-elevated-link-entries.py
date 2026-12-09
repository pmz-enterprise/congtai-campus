#!/usr/bin/env python3
"""Remove superseded bridge-entry recesses; connections stay outside buildings."""
from pathlib import Path
import copy
import json

ROOT=Path(__file__).resolve().parents[1]
FRAME=ROOT/'src/data/reconstructed-frame.json'
OUT=ROOT/'artifacts/straight-exterior-links-review'
OWN={'lizhi-shiben-elevated-link','boxue-chaoyue-elevated-link'}

def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    text=json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
    if not path.exists()or path.read_text()!=text:path.write_text(text)

def main():
    frame=json.loads(FRAME.read_text());before=copy.deepcopy(frame)
    archive=OUT/'before-remove-entry-frame.json'
    if not archive.exists():save(archive,frame)
    removed=[]
    for obj in frame['objects']:
        for part in obj.get('parts',[]):
            old=part.get('entranceRecesses',[])
            ours=[entry for entry in old if entry.get('bridgeId')in OWN]
            if not ours:continue
            kept=[entry for entry in old if entry.get('bridgeId')not in OWN]
            if kept:part['entranceRecesses']=kept
            else:part.pop('entranceRecesses',None)
            removed.extend(entry['id']for entry in ours)
    marker=frame.get('elevatedLinkEntryRefinements')
    if marker:
        kept=[r for r in marker.get('records',[])if r.get('entry',{}).get('bridgeId')not in OWN]
        if kept:marker['records']=kept
        else:frame.pop('elevatedLinkEntryRefinements',None)
    def nonowned(document):
        data=copy.deepcopy(document);data.pop('elevatedLinkEntryRefinements',None)
        for obj in data['objects']:
            for part in obj.get('parts',[]):
                if 'entranceRecesses'in part:
                    remaining=[r for r in part['entranceRecesses']if r.get('bridgeId')not in OWN]
                    if remaining:part['entranceRecesses']=remaining
                    else:part.pop('entranceRecesses',None)
        return data
    if nonowned(before)!=nonowned(frame):raise ValueError('Removal changed unrelated source fields')
    save(FRAME,frame)
    report=dict(status='passed',removedOldRecessIds=removed,newBuildingCuts=0,unrelatedSourceFieldsUnchanged=True,
        policyZh='按用户更正，连接位于楼外端台；旧北长墙凹槽撤销，不再生成新孔。')
    save(OUT/'removed-entries.json',report)
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
