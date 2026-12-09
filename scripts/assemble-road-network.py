#!/usr/bin/env python3
"""Join independently reviewed road sectors without moving their controls."""
from pathlib import Path
import hashlib
import json
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
SECTORS=['reconstructed-north-access.json','reconstructed-entrance-access.json','reconstructed-garden-access.json',
         'reconstructed-sports-access.json','reconstructed-two-halls-access.json']


def main():
    frame=json.loads((ROOT/'src/data/reconstructed-frame.json').read_text())
    transform=frame['transform']['rawToCampus'];features=[];objects=[];replaced=[];sources=[];unresolved=[]
    for name in SECTORS:
        path=ROOT/'src/data'/name
        if not path.exists():continue
        data=json.loads(path.read_text())
        if data['sourceTransform']!=transform:raise ValueError(f'Road sector uses a different campus frame: {name}')
        sources.append(dict(path=str(path.relative_to(ROOT)),sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
        features.extend({**f,'sourceData':f.get('sourceData',str(path.relative_to(ROOT)))}for f in data.get('features',[])if f.get('renderByDefault')is not False)
        objects.extend(data.get('objects',[]))
        replaced.extend(data.get('supersededGroundFeatureIds',[]))
        unresolved.extend(data.get('unresolved',[]))
    ids=[f['id']for f in features]
    if len(ids)!=len(set(ids)):raise ValueError('Road sector feature IDs must be unique')
    for f in features:
        p=f.get('polygon',f.get('polyline'))
        if not p or not np.isfinite(p).all():raise ValueError(f'Invalid road geometry {f["id"]}')
    resolved=[]
    if 'east-boundary-chaoyue-library-link'in ids:
        resolved=[{**u,'status':'resolved-by-user-and-two-halls-sector','resolvedByFeature':'east-boundary-chaoyue-library-link',
            'answerZh':'东巷沿超越东侧接图书馆北侧服务巷，止于图书馆，不绕科学馆后侧。'}
            for u in unresolved if u.get('id')=='boxue-east-lane-south-end']
        unresolved=[u for u in unresolved if u.get('id')!='boxue-east-lane-south-end']
    result=dict(schemaVersion=1,sourceTransform=transform,coordinateSystem=frame['axes'],features=features,objects=objects,
        supersededGroundFeatureIds=sorted(set(replaced)),sourceSectors=sources,unresolved=unresolved,resolvedSectorQuestions=resolved,
        userTopologyAnchors=['user:girls-boxue-corner-connection','user:sports-passage-south-of-stand','user:boxue-east-lane-ends-at-library'],
        limitationsZh=['可见路面、树挡短接和门禁通道分别说明；完整铺地不代表门始终开放。',
            '每条通路保留原片来源，约略路宽不作为校准尺寸；总尺度仍约±15%。',
            '未证实的后侧环路和远端连接不自动生成。'])
    (ROOT/'src/data/reconstructed-road-network.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(dict(features=len(features),objects=len(objects),sources=len(sources),superseded=replaced),ensure_ascii=False))


if __name__=='__main__':main()
