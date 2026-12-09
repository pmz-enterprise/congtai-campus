#!/usr/bin/env python3
"""Independent solid/contact checks for the reviewed science height steps."""
from pathlib import Path
import json
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.tools/python'))
from shapely.geometry import Polygon
from shapely.ops import unary_union


def main():
    data=json.loads((ROOT/'src/data/reconstructed-landmarks.json').read_text())
    marker=data['scienceContinuityCorrection']
    byid={p['id']:p for p in data['features']}
    ids=['science-main','science-east-stepped-three-storey','science-east-two-floor-tip','library-science-corner-link']
    parts=[byid[id]for id in ids];polys={p['id']:Polygon(p['polygon'])for p in parts}
    checks=[]
    def check(name,passed,**detail):checks.append(dict(name=name,passed=bool(passed),**detail))
    check('valid continuous solids',all(p.is_valid and p.area>0 for p in polys.values()))
    heights=[p['height']+p.get('baseY',0)for p in parts[:3]]
    check('same main building descends four to three to low storeys',heights[0]>heights[1]>heights[2],roofHeights=heights)
    spans=[dict(id=p['id'],front=min(q[1]for q in p['polygon']),back=max(q[1]for q in p['polygon']))for p in parts[:3]]
    check('height steps keep one common front, rear and building depth',
        all(abs(p['front']-spans[0]['front'])<1e-8 and abs(p['back']-spans[0]['back'])<1e-8 for p in spans),
        actualDepths=[dict(**p,depth=p['back']-p['front'])for p in spans])
    intersections=[]
    for i,a in enumerate(parts):
        for b in parts[:i]:
            area=polys[a['id']].intersection(polys[b['id']]).area
            vertical=max(0,min(a.get('baseY',0)+a['height'],b.get('baseY',0)+b['height'])-max(a.get('baseY',0),b.get('baseY',0)))
            if area*vertical>1e-6:intersections.append(dict(a=a['id'],b=b['id'],volume=area*vertical))
    check('no overlapping solid volumes or duplicate roof patches',not intersections,intersections=intersections)
    contacts=[]
    chain=[*ids,'library-rear-return']
    for a,b in zip(chain,chain[1:]):
        pa,pb=Polygon(byid[a]['polygon']),Polygon(byid[b]['polygon'])
        length=pa.boundary.intersection(pb.boundary).length
        contacts.append(dict(a=a,b=b,sharedWallLength=length,distance=pa.distance(pb)))
    check('continuous shared walls from main to library corner',all(c['sharedWallLength']>2 for c in contacts),contacts=contacts)
    old=marker['beforeParts']
    before=unary_union([Polygon(old[id]['polygon'])for id in ids[2:]])
    after=unary_union([polys[id]for id in ids[2:]])
    delta=before.symmetric_difference(after).area
    check('notched connector joins the full-depth low tier',polys[ids[2]].boundary.intersection(polys[ids[3]].boundary).length>2,
        oldLowFootprintArea=before.area,newLowFootprintArea=after.area,
        changedFootprintSquareMetres=delta,
        qualification='The earlier visible roof patch is superseded by the user-confirmed equal-depth interpretation; it is not a frozen building footprint.')
    notch=Polygon(byid['library-science-corner-link']['outerNotchXZ'])
    occupied=unary_union([Polygon(p['polygon'])for p in data['features']if p.get('baseY',0)<1 and p.get('entityId')in['science','library']])
    filled=notch.intersection(occupied).area
    check('outer corner notch remains open',filled<1e-7,notchArea=notch.area,occupiedArea=filled)
    for id in ['science-main','science-east-two-floor-tip','library-science-corner-link']:
        check(f'{id}: source observations and fitted roof height kept',all(old[id].get(k)==byid[id].get(k)
              for k in ['tracedPolygon','heightFit','sourceRoofTrace','observedVisibleRoofPolygon','height','baseY']))
    source_parts=[Polygon(old[id]['polygon'])for id in old if id.startswith('science-east-step-')]
    old_sum=sum(p.area for p in source_parts);old_union=unary_union(source_parts)
    check('old duplicate footprint removed while original source remains archived',
        old_sum-old_union.area>19 and all(id not in byid for id in old if id.startswith('science-east-step-')),
        oldDuplicateFootprintSquareMetres=old_sum-old_union.area,newThreeStoreyArea=polys[ids[1]].area)
    layouts=data['scienceFacadeLayout']['steppedWindows'];window_bounds=[]
    for layout in layouts:
        p=byid[layout['partId']];left=min(q[0]for q in p['polygon']);right=max(q[0]for q in p['polygon'])
        positions=layout['columnCentersX'];ys=layout['rowCentersY']
        window_bounds.append(dict(id=p['id'],columns=len(positions),rows=len(ys),
            inside=all(left<x-.81<x+.81<right for x in positions) and all(0<y-.915<y+.915<p['height']for y in ys)))
    check('counted four and two window bays fit their continuous tiers',
        [(p['columns'],p['rows'])for p in window_bounds]==[(4,3),(2,2)] and all(p['inside']for p in window_bounds),
        windows=window_bounds)
    for p in parts[:2]:
        regions=p['solidRegions'];shapes=[Polygon(r['polygon'],r.get('holes',[]))for r in regions]
        combined=unary_union(shapes)
        overlap=sum(s.area for s in shapes)-combined.area
        error=combined.symmetric_difference(polys[p['id']]).area
        check(p['id']+': roof regions partition the unchanged footprint',
            all(s.is_valid and s.area>0 for s in shapes) and abs(overlap)<1e-7 and error<1e-7,
            overlapArea=overlap,missingOrAddedArea=error)
        low=[r for r in regions if r['height']<p['height']-.1]
        front=min(q[1]for q in p['polygon'])
        check(p['id']+': lowering is a small rear area and preserves front storeys',
            len(low)==1 and min(q[1]for q in low[0]['polygon'])>front+4 and 0<Polygon(low[0]['polygon']).area<polys[p['id']].area*.2,
            roofHeights=[r['height']for r in regions],lowAreaRatio=Polygon(low[0]['polygon']).area/polys[p['id']].area)
    out=ROOT/'artifacts/science-rear-roof-review';out.mkdir(parents=True,exist_ok=True)
    result=dict(status='passed'if all(c['passed']for c in checks)else'failed',checks=checks,
        qualification='Checks of interpreted geometry and retained source fields, not new survey measurements.')
    (out/'geometry-validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if result['status']!='passed':raise SystemExit(1)


if __name__=='__main__':main()
