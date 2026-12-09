#!/usr/bin/env python3
"""Adopt source-reviewed gallery end plates, open low spans and rail paths."""
from pathlib import Path
import copy
import hashlib
import json
import math
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
REVIEW=ROOT/'reference/spatial-layout/gallery-length-review'


def save(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def main():
    path=ROOT/'src/data/reconstructed-frame.json';frame=json.loads(path.read_text())
    boxue=json.loads((REVIEW/'boxue-review.json').read_text())
    lizhi=json.loads((REVIEW/'lizhi-review.json').read_text())
    for source in [boxue,lizhi]:
        if source['sourceTransform']!=frame['transform']['rawToCampus']:
            raise ValueError('Gallery observations belong to another campus frame')
    baseline_path=REVIEW/'accepted-baseline-frame.json'
    if not baseline_path.exists():save(baseline_path,frame)
    baseline=json.loads(baseline_path.read_text())
    original={p['id']:p for o in baseline['objects']for p in o.get('parts',[])}
    entities={o['id']:o for o in frame['objects']}
    additions={'boxue':copy.deepcopy(boxue['floorAdditions']),
               'lizhi':copy.deepcopy(lizhi['recommendedAddedParts'])}
    low_patches=[]
    for entity,source in [('boxue',boxue),('lizhi',lizhi)]:
        obj=entities[entity]
        for part in obj['parts']:
            if part['id']not in original:continue
            if part['id'].startswith(entity+'-')and ('gallery'in part.get('kind','')or 'low-front'in part['id']):
                if not np.allclose(part['polygon'],original[part['id']]['polygon']):
                    raise ValueError(f'Gallery baseline changed: {part["id"]}')
        low_id='boxue-low-front-gallery'if entity=='boxue'else'lizhi-low-front-wing'
        low=next(p for p in obj['parts']if p['id']==low_id)
        before=copy.deepcopy(original[low_id])
        low.update(kind='low-gallery',structure='open',blueRailEdges=[1,3],galleryFasciaHeight=.50,
            reviewedFeatureSource='src/data/gallery-refinements.json')
        low['blueRailLevels']=[low['height']/2,low['height']]
        inner_edge=3 if entity=='boxue'else 1
        a=np.array(low['polygon'][inner_edge]);b=np.array(low['polygon'][(inner_edge+1)%4]);direction=b-a
        length=float(np.linalg.norm(direction));openings=[]
        for parent_id in [entity+'-north-open-gallery',entity+'-south-open-gallery']:
            parent=original[parent_id];polygon=np.asarray(parent['polygon'])
            short_edges=[(p,q)for p,q in zip(polygon,np.roll(polygon,-1,axis=0))if np.linalg.norm(q-p)<3]
            p,q=min(short_edges,key=lambda pair:np.linalg.norm((pair[0]+pair[1])/2-(a+b)/2))
            fractions=sorted([float((point-a)@direction/(length*length))for point in [p,q]])
            openings.append(dict(pathIndex=[1,3].index(inner_edge),
                fractionRange=[max(0,fractions[0]-.12/length),min(1,fractions[1]+.12/length)],
                connectsTo=parent_id,marginEstimateMetres=.12,
                notesZh='低跨内侧护栏在高廊接入处留通行缺口，不横封新接板；外侧长栏保持完整。'))
        low['blueRailOpenings']=openings
        if entity=='lizhi':low['levels']=[0,3.542,7.084]
        low['notesZh']='地面漫游/内院全景与航拍共同确认两层开廊及顶上平台。保留原直跨长度，补内外两条长边蓝栏杆，二层不再封成实心房间。'
        low['evidence']=list(dict.fromkeys([*low.get('evidence',[]),
            *(["pano:9461803bf8443b52","immersive:425","aerial:52"]if entity=='boxue'else["pano:48fdd1c6f6be0134","pano:63922959c3819dc9","aerial:64"])]))
        low_patches.append(dict(entityId=entity,partId=low_id,before=before,after=copy.deepcopy(low)))
    # The 0.61m end plate only exists at the low span's levels; its short
    # exposed courtyard rim needs a rail, not a fence across the connection.
    short=next(p for p in additions['lizhi']if p['id']=='lizhi-northwest-low-span-end-connection')
    short['blueRailPaths']=[lizhi['railingPolicy']['northwestOptionalRailExtension']['segment']]
    short['blueRailLevels']=[3.542,7.084]
    # A local rounded landing follows the observed south end of the canopy,
    # adding about1.4m here instead of scaling the entire straight front span.
    radius=1.2;cx,cz=49.35,4.6
    arc=[[round(cx+radius*math.cos(a),6),round(cz+radius*math.sin(a),6)]for a in np.linspace(0,math.pi,25)]
    landing=dict(id='boxue-low-front-south-stair-landing',name='博学低廊南端转台',kind='stair-landing',
        polygon=[[cx-radius,4.15],[cx+radius,4.15],*arc],baseY=6.988,height=.16,floors=1,
        blueRailPaths=[arc,[[51.321,4.325],[50.55,4.325],[50.55,4.6]]],blueRailLevels=[7.148],
        galleryFasciaHeight=.24,evidence=boxue['stairCanopySuggestion']['evidence'],
        reliability='局部实景罩端与连续楼梯支持端部位置；转台半径1.2米、板厚和护栏为照片参照估计',
        reviewedFeatureSource='src/data/gallery-refinements.json',
        notesZh='只在南端补到约Z5.8的独立转台，原低廊直跨26.89米不整条拉长。圆弧端与外栏按可见楼梯形体解释；罩点9–13米高度未当踏步高度。')
    additions['boxue'].append(landing)
    for entity,parts in additions.items():
        obj=entities[entity];byid={p['id']:i for i,p in enumerate(obj['parts'])}
        for part in parts:
            part['name']=part.get('name',part.get('nameZh',part['id']))
            part['reviewedFeatureSource']='src/data/gallery-refinements.json'
            if part['id']in byid:obj['parts'][byid[part['id']]]=part
            else:obj['parts'].append(part)
        obj['notesZh']=list(dict.fromkeys([*obj.get('notesZh',[]),
            '内廊端部、L角楼板与低跨外栏已结合全景/航拍补齐，保留原楼位与内院开放范围。']))
    result=dict(schemaVersion=1,sourceTransform=frame['transform']['rawToCampus'],
        userScope=dict(date='2026-10-27',confirmedEntities=['boxue','lizhi'],claimZh='两楼蓝栏杆连廊比现模长，需结合地面漫游与航拍复核'),
        adoptedAdditions=additions,adoptedLowFrontChanges=low_patches,
        effectiveLengths=dict(boxue=boxue['alternativeMergedGalleryChanges'],lizhi=lizhi['effectiveSystemSpansMetresApproximate']),
        sourceReviews=[dict(path=str((REVIEW/name).relative_to(ROOT)),sha256=hashlib.sha256((REVIEW/name).read_bytes()).hexdigest())for name in ['boxue-review.json','lizhi-review.json','cross-review.md']],
        deferredStairDetails=dict(boxue=boxue['stairCanopySuggestion'],lizhi=lizhi['stairAndCanopy'],
            scopeZh='本批补端平台和连续走廊；完整踏步、弧梯与罩的分件在后续立面细化使用原始观测，不把罩顶高度当踏步。'),
        limitationsZh=['增加的是有照片支持的接合楼板与端平台，整个建筑没有统一缩放。',
            '保留原院缘护栏转折，端板不横加栏杆挡住走路接口。',
            '低前直跨原已接近完整，外侧栏杆、通透楼层和局部转台分别补齐。'])
    frame.setdefault('metadata',{})['galleryRefinements']='src/data/gallery-refinements.json'
    save(path,frame);save(ROOT/'src/data/gallery-refinements.json',result)
    print(json.dumps(dict(addedParts={k:len(v)for k,v in additions.items()},openLowSpans=2,
        retainedMainFootprints=True,globalBuildingRescale=False),ensure_ascii=False))


if __name__=='__main__':main()
