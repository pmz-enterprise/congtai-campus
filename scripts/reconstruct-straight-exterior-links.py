#!/usr/bin/env python3
"""Continue the original gallery axes to exterior end-corridor landings.

The user's corrected topology supersedes the former slant-to-north-wall model.
No receiving building is cut or moved. Source observations remain unchanged.
"""
from pathlib import Path
import hashlib
import json
import math
import sys
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.tools/python'))
from shapely.geometry import Polygon,LineString,box
from shapely.ops import unary_union

DATA=ROOT/'src/data/reconstructed-elevated-links.json'
REVIEW=ROOT/'reference/spatial-layout/straight-exterior-links-review'
ROUTE=ROOT/'reference/spatial-layout/upper-gallery-route-review/route-review.json'


def read(path):return json.loads(path.read_text())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def rounded(value):
    if isinstance(value,float):return round(value,9)
    if isinstance(value,list):return [rounded(x)for x in value]
    if isinstance(value,dict):return {k:rounded(x)for k,x in value.items()}
    return value
def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    display=rounded(data)
    for key in ['sourceTransform','sourceObservations','sourcePanoramaChecks']:
        if key in data:display[key]=data[key]
    text=json.dumps(display,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
    if not path.exists()or path.read_text()!=text:path.write_text(text)


def main():
    frame=read(ROOT/'src/data/reconstructed-frame.json');roads=read(ROOT/'src/data/reconstructed-road-network.json');route=read(ROUTE)
    if route['sourceTransform']!=frame['transform']['rawToCampus']:raise ValueError('Different source frame')
    parts={p['id']:p for o in frame['objects']for p in o.get('parts',[])}
    ground=[(f['id'],Polygon(f['polygon'],f.get('holes',[])))for f in roads['features']if f.get('polygon')]
    ground_union=unary_union([p for _,p in ground])
    objects=[];checks=[]
    specs=[('lizhi','shiben','lizhi-low-front-wing',-1),('boxue','chaoyue','boxue-low-front-gallery',1)]
    for origin_id,target_id,origin_part_id,outward in specs:
        id_=f'{origin_id}-{target_id}-elevated-link';origin=parts[origin_part_id];target=parts[f'{target_id}-main']
        op=np.asarray(origin['polygon']);tp=np.asarray(target['polygon'])
        north=np.mean(op[np.argsort(op[:,1])[:2]],axis=0);south=np.mean(op[np.argsort(op[:,1])[-2:]],axis=0)
        slope=float((south[0]-north[0])/(south[1]-north[1]));zstart=float(south[1])
        axis=lambda z:float(south[0]+slope*(z-zstart))
        south_edge=sorted(op[np.argsort(op[:,1])[-2:]].tolist(),key=lambda q:q[0]);a,b=south_edge
        start_z=lambda x:a[1]+(x-a[0])*(b[1]-a[1])/(b[0]-a[0])
        width=2.;half=width/2;landing_depth=2.;slab=.18;column=.22
        middle_z=float((tp[:,1].min()+tp[:,1].max())/2)
        landing_north=middle_z-landing_depth/2;end_z=middle_z+landing_depth/2
        target_wall=float(tp[:,0].min()if outward<0 else tp[:,0].max())
        stem=[[axis(zstart)-half,start_z(axis(zstart)-half)],
              [axis(zstart)+half,start_z(axis(zstart)+half)],
              [axis(end_z)+half,end_z],[axis(end_z)-half,end_z]]
        inner=lambda z:axis(z)-outward*half
        tab=[[inner(landing_north),landing_north],[target_wall,landing_north],
             [target_wall,end_z],[inner(end_z),end_z]]
        # Construct the shared exterior directly. A numerical seam between a
        # tiny rotated stem and its tab must not create separate deck islands.
        outline=([stem[0],stem[1],[inner(landing_north),landing_north],
                  [target_wall,landing_north],[target_wall,end_z],stem[3]]if outward<0 else
                 [stem[0],stem[1],stem[2],[target_wall,end_z],
                  [target_wall,landing_north],[inner(landing_north),landing_north]])
        union=Polygon(outline)
        if not union.is_valid:raise ValueError('Exterior deck is disconnected')
        mouth=LineString(stem[:2]);contact=LineString([[target_wall,landing_north],[target_wall,end_z]])
        rails=[]
        for p,q in zip(outline,outline[1:]+outline[:1]):
            edge=LineString([p,q]);length=edge.length
            if length<1e-7:continue
            if edge.intersection(mouth).length>length-1e-6 or edge.intersection(contact).length>length-1e-6:continue
            dx,dz=q[0]-p[0],q[1]-p[1]
            sign=1 if union.exterior.is_ccw else -1
            normal=[-dz/length*sign,dx/length*sign]
            rails.append([[p[0]+normal[0]*.08,p[1]+normal[1]*.08],[q[0]+normal[0]*.08,q[1]+normal[1]*.08]])
        level=origin['blueRailLevels'][0];thickness=origin.get('slabThickness',min(.18,origin['height']/20));base=origin.get('baseY',0)
        walk_y=max(base,min(base+level-thickness/2,base+origin['height']-thickness))+thickness
        supports=[];support_rows=[]
        first=max(p[1]for p in parts[f'{origin_id}-south-wing']['polygon'])+.8
        for candidate in np.linspace(first,landing_north-.8,7):
            selected=None;fallback=None
            for delta in [0,.25,-.25,.5,-.5,.75,-.75,1.,-1.]:
                z=float(candidate+delta)
                if not first-.1<z<landing_north-.35:continue
                pair=[[axis(z)-half+.18,z],[axis(z)+half-.18,z]]
                free=[not box(x-.11,z-.11,x+.11,z+.11).buffer(.12).intersects(ground_union)for x,z in pair]
                if all(free):selected=pair;break
                if fallback is None and any(free):fallback=[p for p,keep in zip(pair,free)if keep]
            selected=selected or fallback
            if selected:supports.extend(selected);support_rows.append(selected[0][1])
        # The external landing is also supported from below where a column
        # can stay clear of the mapped ground routes and receiving wall.
        landing_supports=[]
        for z in [landing_north+.2,end_z-.2]:
            x=target_wall+outward*.18
            foot=box(x-.11,z-.11,x+.11,z+.11)
            if union.covers(foot)and not foot.buffer(.12).intersects(ground_union):landing_supports.append([x,z])
        supports.extend(landing_supports)
        if len(supports)<6:raise ValueError('Insufficient clear support positions')
        collisions=[]
        for oid in ['lizhi','boxue','shiben','chaoyue']:
            for part in next(o for o in frame['objects']if o['id']==oid)['parts']:
                if part['id']==origin_part_id:continue
                if part.get('baseY',0)>walk_y or part.get('baseY',0)+part['height']<walk_y-slab:continue
                area=union.intersection(Polygon(part['polygon'])).area
                if area>1e-6:collisions.append(dict(partId=part['id'],area=area))
        if collisions:raise ValueError(f'Exterior deck intersects a building: {collisions}')
        contact_length=union.boundary.intersection(Polygon(target['polygon']).boundary).length
        origin_length=union.buffer(1e-7).intersection(Polygon(origin['polygon']).boundary).length
        if min(contact_length,origin_length)<1.999:raise ValueError('Incomplete exterior connection')
        evidence=['user:straight-exterior-gallery-connections']+[f"aerial:{o['seconds']}"for o in route['observations']if origin_id in o.get('entityIds',[])]
        if origin_id=='lizhi':evidence+=['aerial:112']
        name='励志—师本二楼直连廊'if origin_id=='lizhi'else'博学—超越二楼直连廊'
        part=dict(id=id_+'-deck-and-columns',name=name,kind='elevated-bridge',structure='open',polygon=outline,
            baseY=0,height=walk_y,floors=1,levels=[walk_y],slabThickness=slab,supports=supports,columnWidth=column,
            blueRailPaths=rails,blueRailLevels=[walk_y],galleryFasciaHeight=.24,evidence=evidence,
            sourceData='src/data/reconstructed-elevated-links.json',noAdditionalRoof=True,
            notesZh='主跨延续原连廊轴线；同高外侧接台在南楼端面中走廊处接合，不凿北墙或端面体块。栏杆沿联合外缘，起端与楼端留口，平台与主跨之间没有横栏。',
            reliability='主跨方向和楼外端接由用户纠正；桥宽、平台大小、柱距及遮挡接点为解释估计。')
        external=dict(kind='external-end-corridor-landing',targetEntityId=target_id,targetPartId=target['id'],
            centerXZ=[target_wall,middle_z],side='west'if outward<0 else'east',outwardNormalXZ=[outward,0],
            platformPolygon=tab,centerCorridorAxisZ=middle_z,walkY=walk_y,buildingBodyCut=False,
            doorVisual=dict(width=1.6,height=2.3,material='doorRed'if origin_id=='lizhi'else'dark',
                evidenceStatus='112秒师本端面红双门可见；尺寸估计'if origin_id=='lizhi'else'端门形被树挡，按用户中走廊端接作中性门面示意',
                geometryMode='surface-panel-on-intact-wall'))
        objects.append(dict(id=id_,name=name,type='building',elevatedLink=True,parts=[part],
            position=[axis(middle_z),walk_y,(zstart+end_z)/2],originEntityId=origin_id,originPartId=origin_part_id,
            targetEntityId=target_id,targetPartId=target['id'],walkY=walk_y,originNominalSlabLevel=level,
            originSlabThickness=thickness,displayCenterline=[[axis(zstart),zstart],[axis(middle_z),middle_z]],
            mainSpanCenterline=[[axis(zstart),zstart],[axis(end_z),end_z]],mainSpanPolygon=stem,
            walkingPath=[[axis(zstart),zstart],[axis(middle_z),middle_z],[target_wall,middle_z]],
            exteriorConnection=external,spanLength=end_z-zstart,angleFromSouthDegrees=math.degrees(math.atan(slope)),
            evidence=evidence,notesZh=part['notesZh'],reliability=part['reliability']))
        pillar_hits=[dict(position=[x,z],featureId=fid)for x,z in supports for fid,p in ground if box(x-.11,z-.11,x+.11,z+.11).intersection(p).area>1e-8]
        if pillar_hits:raise ValueError('Column blocks a mapped ground route')
        checks.append(dict(id=id_,originContact=origin_length,targetContact=contact_length,groundColumnCollisions=pillar_hits,
            buildingVolumeCollisions=collisions,axisXZ=[north.tolist(),south.tolist()],mainAxisSlope=slope,
            actualSurfaceY=walk_y,externalTargetXZ=[target_wall,middle_z],bodyCut=False,railPaths=len(rails),
            landingArea=Polygon(tab).area,deckArea=union.area,supportCount=len(supports),supportRows=support_rows))
    output=dict(schemaVersion=2,sourceTransform=frame['transform']['rawToCampus'],coordinateSystem=frame['axes'],
        sourceReview=str(ROUTE.relative_to(ROOT)),sourceObservations=route['observations'],sourcePanoramaChecks=route.get('panoramaChecks',[]),
        objects=objects,targetBuildingRefinements=[],validation=checks,
        limitationsZh=['用户已纠正为原轴直延及楼外端部接台；旧斜桥和北长墙凹槽不再生成。',
            '平台对准中走廊端面；师本红双门有112秒原片，超越端门与平台尺寸仍为解释。',
            '原相机/像点及实际扫描不改；保留板心与板顶的正确高度约定，不新画全楼内部。'])
    save(DATA,output);save(REVIEW/'validation.json',dict(status='passed',checks=checks))
    print(json.dumps(dict(status='passed',straightExteriorLinks=len(objects),buildingCuts=0)))


if __name__=='__main__':main()
