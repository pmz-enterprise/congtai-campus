#!/usr/bin/env python3
"""Straight, parallel primary road edges with preserved junction controls."""
from pathlib import Path
import copy
import json
import numpy as np
import sys
import subprocess

ROOT=Path(__file__).resolve().parents[1]
REVIEW=ROOT/'reference/spatial-layout/regularization'
sys.path.insert(0, str(ROOT/'.tools/python'))
from shapely.geometry import Polygon
from shapely.ops import unary_union


def save(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def main():
    REVIEW.mkdir(parents=True,exist_ok=True)
    report=[]
    main_path=ROOT/'src/data/reconstructed-main-axis.json'
    baseline=REVIEW/'baseline-main-axis.json'
    if not baseline.exists():save(baseline,json.loads(main_path.read_text()))
    original=json.loads(baseline.read_text());data=copy.deepcopy(original)
    fits=original['fitBySide'];slope=float(np.mean([fits[s][1]for s in ['west','east']]))
    center=float(np.mean([fits[s][0]for s in ['west','east']]))
    width=7.5;offset=original['sourceObservations']['interpretation']['sidewalkOuterOffsetEstimate']
    lines={side:np.array([center+direction*width/2,slope])for side,direction in [('west',-1),('east',1)]}
    north=original['connectionEndpoints']['north'];end=original['connectionEndpoints']['south']['west'][1]
    levels=np.array([north['west'][1],-16.,0.,16.,28.,40.,48.,56.,64.,end])
    edges={side:np.c_[line[0]+line[1]*levels,levels]for side,line in lines.items()}
    for side in edges:edges[side][0]=north[side]
    byid={f['id']:f for f in data['features']}
    road=byid['main-axis-continuous-carriageway']
    road['polygon']=np.r_[edges['west'],edges['east'][::-1]].round(5).tolist()
    road['notesZh']='主通行段采用7.5米宽平行直边；北侧保留原路口控制，用一段短直线过渡接入。宽度、树下路缘为多源与用户规整先验的解释。'
    for side,direction in [('west',-1),('east',1)]:
        curb=edges[side];outer=curb.copy();outer[:,0]+=direction*offset
        byid[f'main-axis-{side}-sidewalk']['polygon']=np.r_[curb,outer[::-1]].round(5).tolist()
        byid[f'main-axis-{side}-curb']['polyline']=curb.round(5).tolist()
    sports_path=ROOT/'src/data/reconstructed-sports-access.json'
    if sports_path.exists():
        sports=json.loads(sports_path.read_text())
        cross=next((f for f in sports['features']if f['id']=='sports-shiben-south-main-axis-crossroad'),None)
        if cross:
            z0,z1=min(p[1]for p in cross['polygon']),max(p[1]for p in cross['polygon'])
            # A driveway crosses the west brick band. Break its raised strip
            # and curb here so the joined road is not blocked by a kerbstone.
            north_levels=np.r_[levels[levels<z0],z0]
            south_levels=np.r_[z1,levels[levels>z1]]
            template_walk=copy.deepcopy(byid['main-axis-west-sidewalk'])
            template_curb=copy.deepcopy(byid['main-axis-west-curb'])
            for label,z,walk,curb in [('north',north_levels,byid['main-axis-west-sidewalk'],byid['main-axis-west-curb']),
                                      ('south',south_levels,template_walk,template_curb)]:
                edge=np.c_[lines['west'][0]+lines['west'][1]*z,z];outer=edge.copy();outer[:,0]-=offset
                walk['polygon']=np.r_[edge,outer[::-1]].round(5).tolist();curb['polyline']=edge.round(5).tolist()
                walk['notesZh']='主路西侧连续砖带，师本南横路路口留出车行开口。原完整外包络在baseline中保留。'
                if label=='south':
                    walk['id']='main-axis-west-sidewalk-south-of-sports-crossing'
                    curb['id']='main-axis-west-curb-south-of-sports-crossing'
                    data['features'].extend([walk,curb])
            data['junctionOpenings']=[dict(roadId=cross['id'],side='west',zRange=[z0,z1],
                policyZh='横路跨越砖带处同高接入车道，路缘与抬高步道分段，不让连续路牙挡住路口。')]
    frame=json.loads((ROOT/'src/data/reconstructed-frame.json').read_text())
    for f in data['features']:
        if not f['id'].startswith('main-axis-')or not f['id'].endswith('-pedestrian-approach'):continue
        obj=next(o for o in frame['objects']if any(p['id']==f['sourcePartId']for p in o.get('parts',[])))
        part=next(p for p in obj['parts']if p['id']==f['sourcePartId']);p=np.array(part['polygon'])
        side='west'if p[:,0].mean()<-4 else'east';direction=-1 if side=='west'else 1
        pairs=[(a,b)for a,b in zip(p,np.roll(p,-1,axis=0))if abs(b[1]-a[1])>abs(b[0]-a[0])]
        a,b=(max if side=='west'else min)(pairs,key=lambda pair:(pair[0][0]+pair[1][0])/2)
        zs=[(a[1]+b[1])/2-1.5,(a[1]+b[1])/2+1.5]
        start=lambda z:float(lines[side][0]+lines[side][1]*z+direction*offset)
        finish=lambda z:float(a[0]+(z-a[1])*(b[0]-a[0])/(b[1]-a[1])-direction*.7)
        f['polygon']=[[start(zs[0]),zs[0]],[finish(zs[0]),zs[0]],[finish(zs[1]),zs[1]],[start(zs[1]),zs[1]]]
    data['rawIndependentFitBySide']=original['fitBySide'];data['fitBySide']={s:v.tolist()for s,v in lines.items()}
    data['regularization']=dict(userPrior='straight parallel roads, 2026-10-27',constantMainWidth=width,
        rawObservationSensitivity=original.get('sensitivity'),sourceCornersMoved=False,
        northTransition='Original interface controls remain exact; straight taper to regular road at z=-16')
    data['connectionEndpoints']['south']={s:edges[s][-1].tolist()for s in edges}
    data['widthRangeEstimated']=[float(np.linalg.norm(np.array(north['west'])-north['east'])),width]
    save(main_path,data);report.append(dict(source=str(main_path.relative_to(ROOT)),width=width,sharedSlope=slope))
    north_path=ROOT/'src/data/reconstructed-north-axis.json';baseline=REVIEW/'baseline-north-axis.json'
    if not baseline.exists():save(baseline,json.loads(north_path.read_text()))
    original=json.loads(baseline.read_text());data=copy.deepcopy(original);byid={f['id']:f for f in data['features']}
    old=np.array(byid['north-axis-road']['polygon']);east=old[:len(old)//2];west=old[len(old)//2:][::-1]
    mids=(east+west)/2;coef=np.polyfit(mids[:,1],mids[:,0],1);width=7.0
    zs=np.array([float(mids[0,1]),float(mids[-1,1])])
    ex=np.polyval(coef,zs)+width/2;wx=np.polyval(coef,zs)-width/2
    e=np.c_[ex,zs];w=np.c_[wx,zs]
    byid['north-axis-road']['polygon']=np.r_[e,w[::-1]].round(5).tolist()
    for side,points,direction in [('east',e,1),('west',w,-1)]:
        outer=points.copy();outer[:,0]+=direction*3.0
        byid[f'north-{side}-brick-walk']['polygon']=np.r_[points,outer[::-1]].round(5).tolist()
        byid[f'north-{side}-observed-curb']['polyline']=points.round(5).tolist()
        byid[f'north-{side}-observed-curb']['notesZh']='规整显示路缘；原逐点测线保留在baseline-north-axis和projected-observations，不把手工起伏当真实弯曲。'
    gate=np.array(byid['gate-road-short-transition']['polygon'])
    gate_e=gate[:2][np.argmin(gate[:2,1])];gate_w=gate[2:][np.argmin(gate[2:,1])]
    byid['gate-road-short-transition']['polygon']=[gate_e.tolist(),e[0].tolist(),w[0].tolist(),gate_w.tolist()]
    approach=byid['star-road-north-approach'];p=np.array(approach['polygon']);half=len(p)//2
    p[0]=e[-1];p[-1]=w[-1];approach['polygon']=p.tolist()
    data['regularization']=dict(userPrior='straight parallel roads, 2026-10-27',constantNorthWidth=width,
        sharedSlope=float(coef[0]),originalCurbs='reference/spatial-layout/regularization/baseline-north-axis.json')
    entrance_path=ROOT/'src/data/entrance-detail-observations.json'
    if entrance_path.exists():
        entrance=json.loads(entrance_path.read_text())
        if entrance['sourceTransform']!=frame['transform']['rawToCampus']:
            raise ValueError('Entrance plinths and north paving have different coordinate frames')
        ground_parts=[part for obj in entrance['objects']for part in obj['parts']
                      if part.get('baseY',0)<.2 and part['height']>.05]
        footprints=unary_union([Polygon(part['polygon'])for part in ground_parts])
        openings=[]
        for side in ['east','west']:
            feature=byid[f'north-{side}-brick-walk']
            original_paving=Polygon(feature['polygon'])
            paving=original_paving.difference(footprints)
            if paving.geom_type!='Polygon' or not paving.is_valid:
                raise ValueError(f'Entrance footings split the {side} footway; review the actual layout')
            feature['polygon']=[list(v)for v in list(paving.exterior.coords)[:-1]]
            feature['holes']=[[list(v)for v in list(ring.coords)[:-1]]for ring in paving.interiors]
            feature['notesZh']='北侧砖步道保留原直边，在新校门柱石座实际足迹处留孔；周围步行铺地连续，车道边线不变。'
            openings.append(dict(featureId=feature['id'],holeCount=len(feature['holes']),
                                 excludedFootingAreaSquareMetres=original_paving.area-paving.area))
        data['entranceFootingOpenings']=dict(sourceData='src/data/entrance-detail-observations.json',
            features=openings,policyZh='石座与柱脚占据的平面从步道扣除，不把铺地画进实体，也不挪动校门来回避碰撞。')
    save(north_path,data);report.append(dict(source=str(north_path.relative_to(ROOT)),width=width,sharedSlope=float(coef[0])))
    save(REVIEW/'road-regularization.json',dict(schemaVersion=1,segments=report,
        policyZh='直路共享方向与宽度，路口保留短过渡；圆台绕行、真实弧门及跑道弧线不拉直。原始像点及逐点投影保留。'))
    print(json.dumps(report,ensure_ascii=False))
    arterial_script=ROOT/'scripts/straighten-campus-arterials.py'
    if arterial_script.exists():
        subprocess.run([sys.executable,str(arterial_script)],cwd=ROOT,check=True)


if __name__=='__main__':main()
