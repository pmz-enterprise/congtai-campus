#!/usr/bin/env python3
"""Reviewed continuous science block, east height steps and notched joint.

Only interpreted solids change. A guarded restore exposes the older source
parts before legacy regularization; no original observations/scans are moved.
"""
from pathlib import Path
import argparse
import copy
import hashlib
import json
import statistics
import sys
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
PATH=ROOT/'src/data/reconstructed-landmarks.json'
OUT=ROOT/'reference/spatial-layout/science-rear-roof-review'
sys.path.insert(0,str(ROOT/'.tools/python'))
from shapely.geometry import Polygon
MARKER='scienceContinuityCorrection'
OLD_STEPS=['science-east-step-near','science-east-step-back',
    'science-east-step-back-main-continuation','science-east-step-near-main-continuation']
OLD_IDS=['science-main',*OLD_STEPS,'science-east-two-floor-tip','library-science-corner-link']
NEW_STEP='science-east-stepped-three-storey'
NEW_IDS=['science-main',NEW_STEP,'science-east-two-floor-tip','library-science-corner-link']


def rear_roof_regions(part,left,right,lower_y,status):
    """Partition, rather than overlay, a small low roof opening to the east."""
    footprint=Polygon(part['polygon'])
    low=Polygon([[left,109.2],[right,109.2],[right,115.8],[left,115.8]])
    if not footprint.covers(low):raise ValueError('Rear roof lowering extends outside its building')
    high=footprint.difference(low)
    if high.geom_type!='Polygon' or not high.is_valid:raise ValueError('Roof remnant must remain continuous')
    def loop(p):return [[round(x,9),round(z,9)]for x,z in list(p.exterior.coords)[:-1]]
    part['solidRegions']=[dict(id=part['id']+'-upper-roof-remnant',polygon=loop(high),height=part['height'],baseY=part.get('baseY',0)),
        dict(id=part['id']+'-rear-lowered-roof',polygon=loop(low),height=lower_y,baseY=part.get('baseY',0))]
    part['roofLowerings']=[dict(id=part['id']+'-rear-pocket',polygon=loop(low),roofY=lower_y,
        upperRoofY=part['height'],opensToward='east-adjacent-lower-tier',evidenceStatus=status,
        scopeZh='只降低后半部小片屋顶，完整楼脚/正面/窗列/共同进深不变。高低区域互斥，不在原高实顶上叠贴片。',
        sourceReview='reference/spatial-layout/science-rear-roof-review/roof-region-proposal.json')]


def digest(x):
    return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    text=json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
    if not path.exists() or path.read_text()!=text:
        temporary=path.with_suffix(path.suffix+'.continuity.tmp')
        temporary.write_text(text);temporary.replace(path)


def restore(data):
    marker=data.get(MARKER)
    if not marker:
        print('No science continuity overlay to restore');return
    current={p['id']:p for p in data['features']}
    for id in NEW_IDS:
        if id not in current or digest(current[id])!=marker['afterPartDigests'][id]:
            raise ValueError(f'{id}: independent changes; refusing stale science restore')
    if digest(data.get('scienceFacadeLayout'))!=marker['afterFacadeDigest']:
        raise ValueError('Science facade interpretation changed independently')
    before=marker['beforeParts'];original_order=marker['originalFeatureOrder']
    rest={id:p for id,p in current.items() if id not in NEW_IDS}
    restored={**rest,**before}
    data['features']=[restored[id]for id in original_order]
    data['features'] += [p for id,p in rest.items() if id not in original_order]
    if marker['beforeFacade'] is None:data.pop('scienceFacadeLayout',None)
    else:data['scienceFacadeLayout']=copy.deepcopy(marker['beforeFacade'])
    del data[MARKER]
    save(PATH,data)
    print('Restored guarded science source-part baseline')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--restore-base-layout',action='store_true')
    args=parser.parse_args();data=json.loads(PATH.read_text())
    if args.restore_base_layout:restore(data);return
    parts={p['id']:p for p in data['features']}
    if MARKER in data:
        marker=data[MARKER]
        assert all(digest(parts[id])==marker['afterPartDigests'][id]for id in NEW_IDS),'Reviewed science solids independently changed'
        assert digest(data.get('scienceFacadeLayout'))==marker['afterFacadeDigest'],'Reviewed facade independently changed'
        print('Science continuity already applied; unchanged');return
    if not all(id in parts for id in OLD_IDS):raise ValueError('Missing reviewed original science parts')
    before={id:copy.deepcopy(parts[id])for id in OLD_IDS}
    original_order=[p['id']for p in data['features']]
    before_facade=copy.deepcopy(data.get('scienceFacadeLayout'))
    baseline=OUT/'before-reconstructed-landmarks.json'
    if not baseline.exists():save(baseline,data)
    obs=json.loads((ROOT/'src/data/panorama-detail-observations.json').read_text())
    obs=next(o for o in obs['observations']if o['id']=='science-north-facade-windows')
    curtain=data['scienceFoyerGeometry']['mainCurtainWall']
    source_center=sum(obs['centralCurtainX'])/2
    delta=curtain['centerX']-source_center
    # Keep the measured main-window rhythm. The 124s aerial shows four
    # intermediate bays; two low bays are visible and agree with the archive.
    # Their hidden end and precise bay boundaries remain interpreted.
    groups=[sorted(x for x in obs['columnsCampusX']if x<source_center),
            sorted(x for x in obs['columnsCampusX']if x>source_center)]
    pitch=statistics.median(b-a for g in groups for a,b in zip(g,g[1:]))
    last_main=max(obs['columnsCampusX'])+delta
    three_columns=[round(last_main+pitch*i,9)for i in range(1,5)]
    low_columns=[round(last_main+pitch*i,9)for i in range(5,7)]
    main_end=round(last_main+pitch*.5,9)
    three_end=round(last_main+pitch*4.5,9)
    low_end=round(last_main+pitch*6.5,9)
    front,back=100.88,118.502
    rectangle=lambda left,right:[[right,back],[left,back],[left,front],[right,front]]
    main_part=parts['science-main']
    main_part['polygon']=rectangle(-27.374,main_end)
    main_part['layoutInterpretationZh']='按用户确认的恒宽连续降层和航拍窗跨，主楼/三层/低段共用前后墙；分层分界在相邻窗跨中线，四层及15.906米屋高保持，原tracedPolygon/heightFit不改。'
    main_part['buildingAssembly']='science-one-building-east-descending-storeys'
    source_steps=[parts[id]for id in OLD_STEPS]
    three=dict(id=NEW_STEP,entityId='science',name='科学馆东侧三层连续退台',
        kind='stepped-wing',role='continuous-east-height-step',baseY=0,height=12.50,floors=3,
        polygon=rectangle(main_end,three_end),
        evidence=sorted({e for p in source_steps for e in p.get('evidence',[])}),
        sourcePartIds=OLD_STEPS,sourceRoofHeightRange=[12.376,12.615],
        sourceArchive=str(baseline.relative_to(ROOT)),
        buildingAssembly='science-one-building-east-descending-storeys',
        reliability='用户确认同一栋楼向东降层；三层存在有窗行旁证，统一12.50米为旧两组屋高之间的解释值。',
        notesZh='同一栋科学馆东侧三层段；按航拍124前后四个窗跨定展开，前后墙与主楼/低段共线，仅层数降低。旧near/back和补缝轮廓来自屋面遮挡截止边，不再当楼脚；源观察和高度拟合存档。')
    rear_roof_regions(main_part,15.8,main_end,12.50,'three-view floor track 11233: Y12.476; nominal display roof12.50, footprint interpreted')
    rear_roof_regions(three,29.6,three_end,7.981,'visible pocket and user-confirmed topology; nominal neighbour-low-roof level, not triangulated')
    tip=parts['science-east-two-floor-tip']
    tip['polygon']=rectangle(three_end,low_end)
    tip['floors']=2
    tip['layoutInterpretationZh']='保留7.981米低屋面和两层形态，按可见两窗跨及用户恒宽确认接到同一前后墙；旧10米深的屋面可见patch不当楼脚，树挡末端仍属解释。'
    tip['buildingAssembly']='science-one-building-east-descending-storeys'
    link=parts['library-science-corner-link']
    link['polygon']=[[low_end,98.4],[53.06,98.4],[53.06,104.164],[48.0,104.164],[48.0,107.7],[low_end,107.7]]
    link['name']='科学馆—图书馆外角切缺连接楼'
    link['layoutInterpretationZh']='L形连接体西边随窗跨核定的低段端墙接合；东南外角切缺继续保留，屋面7.981米沿用实点支持值，树遮层数及室内联通不由此确定。'
    link['outerNotchXZ']=[[48.0,104.164],[53.06,104.164],[53.06,107.7],[48.0,107.7]]
    link['buildingAssembly']='science-library-notched-outer-joint'
    result=[];inserted=False
    for p in data['features']:
        if p['id']in OLD_STEPS:
            if not inserted:result.append(three);inserted=True
        else:result.append(p)
    data['features']=result
    data['scienceFacadeLayout']=dict(schemaVersion=1,axisX=curtain['centerX'],
        sourceCurtainX=obs['centralCurtainX'],sourceOrdinaryColumnsX=obs['columnsCampusX'],
        ordinaryWindowDisplayOffsetX=delta,
        displayOrdinaryColumnsX=[round(x+delta,9)for x in obs['columnsCampusX']],
        sourceWallEdgeXZ=before['science-main']['polygon'][2:4],
        sourceObservationFile='src/data/panorama-detail-observations.json',
        observationPixelsAndYUnchanged=True,
        bayPitchMetres=pitch,
        commonDepthXZ=dict(frontZ=front,backZ=back,depth=back-front),
        heightBreaksX=[main_end,three_end,low_end],
        steppedWindows=[dict(partId=NEW_STEP,columnCentersX=three_columns,rowCentersY=obs['rowCentersY'][:3],
            source='aerial 118/124/126: four continuous bays, three aligned rows',columnCount=4,storeys=3),
            dict(partId='science-east-two-floor-tip',columnCentersX=low_columns,rowCentersY=obs['rowCentersY'][:2],
            source='aerial 118/124/126 partly occluded; two visible bays agree with visit497 archival footage',columnCount=2,storeys=2,
            qualificationZh='树挡末端和背面未逐窗复原；只建可见两列，精确端墙与窗距为整栋节奏约束下的解释。')],
        policyZh='中央幕墙与12列普通窗作为同一立面节奏共同移到主路展示轴；源窗列/像点/Y保持，修复只移动幕墙导致的相邻窗挤压。')
    after={p['id']:p for p in result if p['id']in NEW_IDS}
    data[MARKER]=dict(schemaVersion=3,date='2026-10-28',
        authorizationZh='用户确认恒宽逐级减层与窗跨，并指出从北门看为正面的主楼/退台背侧各有一小片降低；两馆接角和正面保持。',
        originalFeatureOrder=original_order,beforeParts=before,beforeFacade=before_facade,
        afterPartDigests={id:digest(p)for id,p in after.items()},
        afterFacadeDigest=digest(data['scienceFacadeLayout']),
        actualScansAndSourceObservationsUnchanged=True,
        script='scripts/apply-science-continuity.py')
    save(PATH,data)
    report=dict(status='applied',mainPolygon=main_part['polygon'],
        threeStoreyPolygon=three['polygon'],threeStoreyUnifiedRoofY=12.5,
        lowPolygon=tip['polygon'],notchedConnectorPolygon=link['polygon'],
        outerNotchXZ=link['outerNotchXZ'],facadeLayout=data['scienceFacadeLayout'],
        removedOverlappingSourcePartIds=OLD_STEPS,
        unchangedSourceHeights={id:before[id]['height']for id in ['science-main','science-east-two-floor-tip','library-science-corner-link']},
        commonDepthMetres=back-front,windowBayPitch=pitch,heightBreaksX=[main_end,three_end,low_end],
        rearRoofLowerings={p['id']:p['roofLowerings']for p in [main_part,three]},
        policyZh='解释性恒宽连续降层；旧屋面遮挡patch不再当楼脚，窗跨与用户恒宽约束共同确定解释平面，不反射/平移实际扫描或原像点。')
    save(OUT/'applied-layout.json',report)
    print(json.dumps({k:report[k]for k in ['status','threeStoreyUnifiedRoofY','removedOverlappingSourcePartIds']},ensure_ascii=False))


if __name__=='__main__':main()
