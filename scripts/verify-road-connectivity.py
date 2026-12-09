#!/usr/bin/env python3
"""Independent planar road topology and wall-clearance checks using GEOS."""
from pathlib import Path
import json
import sys
import numpy as np
from structure_supplements import load_supplements
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.tools/python'))
from shapely.geometry import Polygon
from shapely.ops import unary_union


def main():
    read=lambda name:json.loads((ROOT/'src/data'/name).read_text())
    frame=read('reconstructed-frame.json');landmarks=read('reconstructed-landmarks.json')
    network=read('reconstructed-road-network.json');main_axis=read('reconstructed-main-axis.json');north=read('reconstructed-north-axis.json')
    replaced=set(network['supersededGroundFeatureIds'])|set(main_axis['supersededGroundFeatureIds'])
    extra_objects,extra_features,_=load_supplements(frame)
    features=frame.get('features',[])+landmarks.get('groundFeatures',[])+main_axis['features']+north['features']+network['features']+extra_features
    features += read('reconstructed-garden-b.json')['features']
    features += [f for g in read('reconstructed-gardens.json')['gardens']for f in g['features']if f.get('renderByDefault')is not False]
    kinds={'road','walkway','plaza','lane','paving','paved-apron','paved-surface'}
    features=[f for f in features if f['id']not in replaced and f.get('polygon')and f.get('kind')in kinds]
    byid={f['id']:f for f in features};polygons={id:Polygon(f['polygon'],f.get('holes',[]))for id,f in byid.items()}
    assert all(p.is_valid and p.area>0 for p in polygons.values()),'Invalid road polygons'
    ids=list(polygons);tolerance=.15
    adjacent={id:[]for id in ids};edges=[]
    for i,a in enumerate(ids):
        for b in ids[:i]:
            distance=float(polygons[a].distance(polygons[b]))
            if distance<=tolerance:
                adjacent[a].append(b);adjacent[b].append(a);edges.append(dict(a=a,b=b,distance=distance))
    components=[];unseen=set(ids)
    while unseen:
        stack=[next(iter(unseen))];group=set()
        while stack:
            a=stack.pop()
            if a in group:continue
            group.add(a);stack.extend(adjacent[a])
        components.append(sorted(group));unseen-=group
    main_component=next(c for c in components if 'main-axis-continuous-carriageway'in c)
    required=['north-axis-road','north-girls-dorm-crosslane','north-boys-dorm-crosslane','boxue-east-service-lane',
        'two-halls-north-service-lane','sports-lab-east-continuous-access','sports-north-gate-visible-approach',
        'sports-fieldside-visible-paving-strip','sports-shiben-south-main-axis-crossroad','sports-lab-east-south-continuation',
        'boxue-main-entry-walk','boxue-inner-court-paving','lizhi-main-entry-walk','lizhi-inner-court-paving',
        'garden-a-main-axis-entry','garden-a-lab-side-entry','garden-b-main-axis-entry','garden-b-statue-paving-link']
    missing=[id for id in required if id not in main_component]
    parts=[p for o in frame['objects']+network.get('objects',[])+extra_objects for p in o.get('parts',[])]+landmarks['features']
    walls=[]
    for part in parts:
        if not part.get('baseY',0)<=1.65<part.get('baseY',0)+part['height']:continue
        if part.get('structure')=='open'or part.get('openGroundFloor')or any(k in part.get('kind','')for k in ['gallery','corridor','bridge']):continue
        solid=Polygon(part['polygon'])
        for opening in part.get('openings',[]):
            if opening['clearHeight']<=1.65:continue
            q=np.roll(np.asarray(part['polygon']),-opening['axisEdgeIndex'],axis=0);a,b=opening['fractionRange']
            strip=[q[0]+(q[1]-q[0])*a,q[0]+(q[1]-q[0])*b,q[3]+(q[2]-q[3])*b,q[3]+(q[2]-q[3])*a]
            solid=solid.difference(Polygon(strip))
        walls.append((part['id'],solid))
    collisions=[];small=[]
    for id,p in polygons.items():
        for part_id,wall in walls:
            area=float(p.intersection(wall).area)
            if area>.3:collisions.append(dict(road=id,part=part_id,area=area))
            elif area>1e-5:small.append(dict(road=id,part=part_id,area=area))
    errors=[]
    if missing:errors.append(f'Required access routes disconnected: {missing}')
    if collisions:errors.append('Substantial pavement overlaps solid walls')
    report=dict(status='passed'if not errors else'needs-review',engine='GEOS/Shapely',
        qualification='Planar paving connectivity when gates are open, not unconditional public access; widths and occluded edges remain interpreted.',
        adjacencyToleranceMetres=tolerance,featureCount=len(ids),mainComponentCount=len(main_component),components=components,
        requiredRoutes=required,disconnectedRequiredRoutes=missing,edges=edges,wallCollisions=collisions,
        smallBoundaryContacts=small,errors=errors)
    out=ROOT/'artifacts/road-network-review/connectivity.json';out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:report[k]for k in ['status','featureCount','mainComponentCount','disconnectedRequiredRoutes','wallCollisions','smallBoundaryContacts']},ensure_ascii=False,indent=2))
    if errors:raise SystemExit(1)


if __name__=='__main__':main()
