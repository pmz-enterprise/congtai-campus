#!/usr/bin/env python3
"""Straighten the dormitory cross streets, corners and Boxue boundary lane.

The campus longitudinal axis is X=-2.519, normal width 7.5m. Cross streets
have Z=-34.6, width 5.8m. This script never changes buildings, other roads,
public assets or Blender. Source observations and first-run polygons remain
in the dedicated research archive. Repeated runs produce identical data.
"""
from pathlib import Path
import copy
import hashlib
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reference/spatial-layout/arterial-straightening'
SOURCE=ROOT/'src/data/reconstructed-north-access.json'
BASELINE=OUT/'dormitory-crossroads-before.json'
sys.path.insert(0,str(ROOT/'.tools/python'))
from shapely.geometry import Polygon
from shapely.ops import unary_union

TARGETS=['north-girls-dorm-crosslane','north-boys-dorm-crosslane',
         'girls-boxue-east-corner-turn','boys-dorm-sports-lane-turn',
         'boxue-east-service-lane']
MAIN_X=-2.519
MAIN_WIDTH=7.5
CROSS_Z=-34.6
CROSS_WIDTH=5.8
WEST_MAIN=-6.269
EAST_MAIN=1.231
Z_NORTH=-37.5
Z_SOUTH=-31.7
BOXUE_LANE_X=54.97
BOXUE_LANE_WIDTH=3.4
BOXUE_WEST=BOXUE_LANE_X-BOXUE_LANE_WIDTH/2
BOXUE_EAST=BOXUE_LANE_X+BOXUE_LANE_WIDTH/2


def dump(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def read(name):return json.loads((ROOT/'src/data'/name).read_text())


def rectangle(x0,x1,z0,z1):return [[x0,z0],[x1,z0],[x1,z1],[x0,z1]]


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    original=json.loads(SOURCE.read_text())
    if not BASELINE.exists():
        dump(BASELINE,dict(source='src/data/reconstructed-north-access.json',
            sourceSha256=sha(SOURCE),date='2026-10-28',data=original))
    baseline=json.loads(BASELINE.read_text())
    old={f['id']:f for f in baseline['data']['features']}
    data=copy.deepcopy(original)
    byid={f['id']:f for f in data['features']}
    for fid in TARGETS:
        if fid not in byid or fid not in old:raise ValueError(f'Missing owned street feature: {fid}')
    # Main rectangles are independent of the former building micro-rotation.
    proposals={
        'north-girls-dorm-crosslane':rectangle(EAST_MAIN,BOXUE_EAST,Z_NORTH,Z_SOUTH),
        'north-boys-dorm-crosslane':rectangle(-64.6,WEST_MAIN,Z_NORTH,Z_SOUTH),
        # Small orthogonal junction pads preserve the observed 90-degree
        # turns. They overlap their incident carriageways deliberately;
        # the whole road surface is their planar union, not a new loop.
        'girls-boxue-east-corner-turn':rectangle(BOXUE_WEST,BOXUE_EAST,CROSS_Z,-29.8),
        'boys-dorm-sports-lane-turn':rectangle(-64.95,-60.95,CROSS_Z,-29.022),
        'boxue-east-service-lane':rectangle(BOXUE_WEST,BOXUE_EAST,-33.2,17.0),
    }
    centers={
        'north-girls-dorm-crosslane':[[EAST_MAIN,CROSS_Z],[BOXUE_EAST,CROSS_Z]],
        'north-boys-dorm-crosslane':[[-64.6,CROSS_Z],[WEST_MAIN,CROSS_Z]],
        'girls-boxue-east-corner-turn':[[BOXUE_LANE_X,CROSS_Z],[BOXUE_LANE_X,-29.8]],
        'boys-dorm-sports-lane-turn':[[-62.95,CROSS_Z],[-62.95,-29.022]],
        'boxue-east-service-lane':[[BOXUE_LANE_X,-33.2],[BOXUE_LANE_X,17.0]],
    }
    notes={
        'north-girls-dorm-crosslane':'女生宿舍南侧至博学北侧横巷，按用户直路要求与西侧横街统一Z=-34.6、5.8米宽，西端接恒X=-2.519的主轴东边X=1.231。保留门前台阶和楼间净空，不依旧楼斜角做路边。',
        'north-boys-dorm-crosslane':'男生宿舍南侧至励志北侧横巷，与东侧横街统一Z=-34.6、5.8米宽，东端接主轴西边X=-6.269；西端仍经既有转角接场边巷和餐厅/操场门方向，不生成新环路。',
        'girls-boxue-east-corner-turn':'女生宿舍横街转博学—一层边界楼外巷的已确认转角，矩形转角坪随新巷边界53.27至56.67，保持北横街与南向巷道的L形通行。不扩进边界楼，不延伸到科学馆后侧。',
        'boys-dorm-sports-lane-turn':'男宿横街西端转场边巷的矩形短接，4米宽，南端与既有场边巷Z=-29.022共边；北端与横街重叠构成明确L角，保留餐厅/北操场门已确认路线。',
        'boxue-east-service-lane':'博学按用户确认的对称平面修正后，直巷改为恒中心X=54.97、净宽3.4米的估计路面，两侧留约半米肩带。南北端Z=-33.2至17保持，北端接女生横街；南端17至24接口由两馆分区重生。仅调整解释性路面，不移动边界小楼、真实原像点或原投影，不据此扩成后侧环路。',
    }
    for fid in TARGETS:
        f=byid[fid]
        f['polygon']=proposals[fid]
        f['notesZh']=notes[fid]+' 原像点、原轮廓和宽度解释另存于本轮报告；规整不是重新测绘。'
        form='orthogonal-crossstreet' if 'crosslane' in fid else ('straight-parallel-global-axis' if fid=='boxue-east-service-lane' else 'rectangular-junction')
        width=CROSS_WIDTH if 'crosslane' in fid else (BOXUE_LANE_WIDTH if fid in ['boxue-east-service-lane','girls-boxue-east-corner-turn']else 4.0)
        f['regularization']=dict(date='2026-10-28',form=form,
            authorizationZh='用户要求主干道路搞直，并允许规整直线与合理补齐遮挡短段。',
            mainAxisX=MAIN_X,mainAxisNormalWidth=MAIN_WIDTH,
            centerline=centers[fid],perpendicularWidth=width,
            sourceMeasurementsUnchanged=True,
            originalPolygon=copy.deepcopy(old[fid]['polygon']),
            originalObservationArchive='reference/spatial-layout/arterial-straightening/dormitory-crossroads-before.json',
            geometryStatus='user-authorized-regularized-model-not-survey')
        if 'crosslane' in fid:
            f['widthEstimate']=CROSS_WIDTH
            f['boundaryBasis']='Common Z=-34.6 straight street; 5.8 m width estimate. Original source observations retained, not a building-edge offset.'
        elif fid=='boxue-east-service-lane':
            f['widthEstimate']=BOXUE_LANE_WIDTH
            f['regularization']['constantCenterX']=BOXUE_LANE_X
            f['regularization']['southEndpointXZ']=[BOXUE_LANE_X,17.0]
        else:f['junctionRole']='observed-L-turn-rectangular-pad-not-new-through-route'
    # Validate before touching the shared source. These are independent GEOS
    # checks against the currently available buildings, plus explicit targets.
    frame=read('reconstructed-frame.json')
    landmarks=read('reconstructed-landmarks.json')
    sports=read('reconstructed-sports-access.json')
    north=read('reconstructed-north-axis.json')
    polys={fid:Polygon(proposals[fid])for fid in TARGETS}
    assert all(p.is_valid and p.area>0 for p in polys.values())
    walls=[(o['id'],p)for o in frame['objects']+data.get('objects',[])for p in o.get('parts',[])
        if not p.get('openGroundFloor') and 'gallery' not in p.get('kind','')]
    walls += [(p.get('entityId','landmark'),p)for p in landmarks.get('features',[])if p.get('polygon')]
    collisions=[];distances=[]
    for fid,p in polys.items():
        for entity,q in walls:
            shape=Polygon(q['polygon']);area=float(p.intersection(shape).area);distance=float(p.distance(shape))
            if area>.01:collisions.append(dict(featureId=fid,entityId=entity,partId=q['id'],area=area))
            if distance<4:distances.append(dict(featureId=fid,entityId=entity,partId=q['id'],distanceMetres=distance))
    star=next(x for x in north['candidates']if x['id']=='future-star-base')
    star_poly=Polygon(star['parts'][0]['polygon'])
    star_overlaps={fid:float(p.intersection(star_poly).area)for fid,p in polys.items()}
    s_byid={f['id']:f for f in sports['features']}
    external={
        'planned-main-axis':Polygon(rectangle(WEST_MAIN,EAST_MAIN,-95.8,73.3)).difference(star_poly.buffer(.06)),
        'sports-lab-east-continuous-access':Polygon(s_byid['sports-lab-east-continuous-access']['polygon']),
        'sports-north-gate-male-dorm-west-connector':Polygon(s_byid['sports-north-gate-male-dorm-west-connector']['polygon']),
    }
    all_p={**polys,**external};ids=list(all_p);links=[];adj={fid:set()for fid in ids}
    for i,a in enumerate(ids):
        for b in ids[:i]:
            distance=float(all_p[a].distance(all_p[b]))
            if distance<=.02:
                links.append(dict(a=a,b=b,distanceMetres=distance));adj[a].add(b);adj[b].add(a)
    connected=set();pending=['planned-main-axis']
    while pending:
        a=pending.pop()
        if a in connected:continue
        connected.add(a);pending.extend(adj[a]-connected)
    disconnected=[fid for fid in ids if fid not in connected]
    junction_overlaps=[]
    for i,a in enumerate(TARGETS):
        for b in TARGETS[:i]:
            area=float(polys[a].intersection(polys[b]).area)
            if area>1e-7:junction_overlaps.append(dict(a=a,b=b,area=area,
                meaning='intentional carriageway junction overlap; planar union represents one surface'))
    failure=bool(collisions or disconnected or any(a>.0001 for a in star_overlaps.values()))
    validation=dict(status='failed' if failure else 'passed',engine='GEOS/Shapely',
        mainAxisX=MAIN_X,crossStreetZ=CROSS_Z,crossStreetNormalWidth=CROSS_WIDTH,
        boxueLaneCenterX=BOXUE_LANE_X,boxueLaneWidth=BOXUE_LANE_WIDTH,
        boxueLaneSouthInterface=dict(z=17,west=[BOXUE_WEST,17],east=[BOXUE_EAST,17],center=[BOXUE_LANE_X,17],
            nextSector='two-halls short interface must regenerate from these exact endpoints'),
        substantialWallCollisions=collisions,nearestWallDistances=distances,
        starBaseOverlapSquareMetres=star_overlaps,disconnectedTargets=disconnected,links=links,
        deliberateJunctionOverlaps=junction_overlaps,
        exactRectangleAreas={fid:float(g.area)for fid,g in polys.items()},
        combinedNewSurfaceArea=float(unary_union(list(polys.values())).area),
        protectedUnchangedFeatureIds=[f['id']for f in original['features']if f['id']not in TARGETS],
        buildingFrameSha256=sha(ROOT/'src/data/reconstructed-frame.json'),
        sourceModelCoordinatesUnchanged=True,
        qualificationZh='仅规整本源五个道路要素，楼位和其它源道路不动；主轴连通按将采用的恒X=-2.519解析道路验证，集成后仍需全路网/网页复核。博学侧巷南端17至24短接口由两馆分区后续重生。门前台阶及树池细节、全局尺度仍含估计。')
    dump(OUT/'dormitory-crossroads-validation.json',validation)
    if failure:raise RuntimeError('Crossroad clearance/connectivity failed; shared source was not changed')
    for before,after in zip(original['features'],data['features']):
        if before['id']not in TARGETS and before!=after:raise AssertionError('Non-owned road changed')
    if original.get('objects')!=data.get('objects'):raise AssertionError('Buildings changed')
    data['crossroadsRegularization']=dict(date='2026-10-28',axisConvention='campus +X east, +Z south',
        mainAxisX=MAIN_X,mainAxisNormalWidth=MAIN_WIDTH,crossStreetZ=CROSS_Z,
        crossStreetNormalWidth=CROSS_WIDTH,changedFeatureIds=TARGETS,
        boxueLaneCenterX=BOXUE_LANE_X,boxueLaneNormalWidth=BOXUE_LANE_WIDTH,
        beforeSourceSha256=baseline['sourceSha256'],
        beforeArchive='reference/spatial-layout/arterial-straightening/dormitory-crossroads-before.json',
        validationReport='reference/spatial-layout/arterial-straightening/dormitory-crossroads-validation.json',
        buildingPositionsChanged=False,sourceObservationPixelsChanged=False)
    dump(SOURCE,data)
    dump(OUT/'dormitory-crossroads-result.json',dict(status='geometry-frozen',
        output='src/data/reconstructed-north-access.json',sha256=sha(SOURCE),
        features=[dict(id=fid,oldPolygon=old[fid]['polygon'],newPolygon=proposals[fid],
                       centerline=centers[fid])for fid in TARGETS],validation=validation,
        newThroughRoutes=False,blenderOrPublicChanged=False))
    print(json.dumps(dict(status='passed',changed=TARGETS,outputSha256=sha(SOURCE),
        substantialWallCollisions=collisions,disconnectedTargets=disconnected,
        starBaseOverlaps=star_overlaps),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
