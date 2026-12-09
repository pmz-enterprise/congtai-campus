#!/usr/bin/env python3
"""Observed teaching-wing portals and inner-yard paving, with estimated sizes."""
from pathlib import Path
import json
import numpy as np

ROOT=Path(__file__).resolve().parents[1]


def main():
    frame=json.loads((ROOT/'src/data/reconstructed-frame.json').read_text())
    features=[];changes=[]
    for entity,part_id,pano in [('boxue','boxue-west-cross-wing','2183f449afbb737d'),('lizhi','lizhi-east-cross-wing','48fdd1c6f6be0134')]:
        obj=next(o for o in frame['objects'] if o['id']==entity)
        part=next(p for p in obj['parts'] if p['id']==part_id)
        quad=np.asarray(part['polygon']);axis=1;q=np.roll(quad,-axis,axis=0)
        length=float(np.linalg.norm(q[1]-q[0]));width=2.8
        fractions=[.5-width/(2*length),.5+width/(2*length)]
        opening=dict(id=f'{entity}-main-gated-passage',axisEdgeIndex=axis,fractionRange=fractions,
            clearHeight=3.0,widthEstimate=width,access='gate-controlled',evidence=[f'pano:{pano}',f'immersive:{410 if entity=="boxue" else 580}'],
            placementBasis='Observed through-doorway in a named teaching wing; centre follows the existing approximate forecourt midpoint; width 2.8 m and height 3.0 m are photo-informed estimates, not survey',
            notesZh='原片/全景可见从主路门前穿向内院的门洞。门洞宽高及端面中线位置仍含估计，保留门禁属性；没有把整层架空。')
        changes.append(dict(entityId=entity,partId=part_id,target='frame',baselinePolygon=part['polygon'],openings=[opening]))
        def point(t,v):
            a=q[0]+(q[1]-q[0])*t;b=q[3]+(q[2]-q[3])*t
            return a+(b-a)*v
        t0,t1=fractions
        polygon=[point(t0,-.25),point(t1,-.25),point(t1,1.22),point(t0,1.22)]
        evidence=opening['evidence']+[f'aerial:{52 if entity=="boxue" else 64}']
        common=dict(sourceData='src/data/reconstructed-entrance-access.json',
            reliability='全景/地面片确认门洞及硬地；门洞位置和尺度随近似楼体，门禁是否开放不由照片推断',
            evidence=evidence,materialRole='concrete',surfaceY=.164)
        features.append(dict(id=f'{entity}-main-entry-walk',name=f'{obj["name"]}门洞步行通路',kind='walkway',
            polygon=np.round(polygon,4).tolist(),access='gate-controlled',passagePartId=part_id,
            notesZh=opening['notesZh'],**common))
        court=obj['courtyards'][0]['polygon']
        features.append(dict(id=f'{entity}-inner-court-paving',name=f'{obj["name"]}内院硬地',kind='plaza',
            polygon=court,surfaceY=.072,materialRole='concrete',sourceData=common['sourceData'],
            evidence=[f'pano:{"9461803bf8443b52" if entity=="boxue" else "63922959c3819dc9"}',*evidence],
            reliability='内院全景与既有院落边界共同解释；檐下地面尺度仍随近似楼体',
            notesZh='内院为真实硬质铺地。只铺现有开放内院范围，廊下仍由原楼板结构表示，不新增车行穿院路线。'))
    result=dict(schemaVersion=1,sourceTransform=frame['transform']['rawToCampus'],coordinateSystem=frame['axes'],
        features=features,buildingRefinements=changes,
        limitationsZh=['门洞的存在由影像确认，绝对位置、2.8米宽和3米高仍为估计。',
            '门禁属于受控通行，连续铺地不代表门始终打开。'])
    path=ROOT/'src/data/reconstructed-entrance-access.json';path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    for change in changes:
        obj=next(o for o in frame['objects']if o['id']==change['entityId'])
        part=next(p for p in obj['parts']if p['id']==change['partId'])
        if not np.allclose(part['polygon'],change['baselinePolygon']):raise ValueError('Doorway baseline changed')
        part['openings']=change['openings']
    (ROOT/'src/data/reconstructed-frame.json').write_text(json.dumps(frame,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(dict(features=len(features),openedParts=[c['partId']for c in changes])))


if __name__=='__main__':main()
