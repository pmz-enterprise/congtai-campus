#!/usr/bin/env python3
"""Add narrow, evidence-constrained garden access bands in the campus frame.

Run with /data/miniconda3/envs/da3/bin/python.  Visible source pixels are
ray/ground intersections.  Tree-covered connections are separate interpreted
centerlines; they are never presented as measured pavement boundaries.
Only this script's two output directories and dedicated JSON are written.
"""
import json
import os
from pathlib import Path

os.environ.setdefault('OMP_NUM_THREADS', '4')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '2')
import numpy as np
import pycolmap
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reference/spatial-layout/garden-access'
DATA = ROOT / 'src/data/reconstructed-garden-access.json'
FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def strip(points, width):
    """Mitered, capped pedestrian strip; centerline bends stay visible in data."""
    p = np.asarray(points, float)
    directions = np.diff(p, axis=0)
    directions /= np.linalg.norm(directions, axis=1)[:, None]
    normals = np.c_[-directions[:, 1], directions[:, 0]]
    offsets = [normals[0] * width / 2]
    for a, b in zip(normals[:-1], normals[1:]):
        n = a + b
        n /= np.linalg.norm(n)
        offsets.append(n * (width / 2) / max(.5, np.dot(n, b)))
    offsets.append(normals[-1] * width / 2)
    offsets = np.asarray(offsets)
    return np.concatenate([p + offsets, (p - offsets)[::-1]]).round(3).tolist()


def inside(p, poly):
    x, y = p
    c = False
    for a, b in zip(poly, poly[1:] + poly[:1]):
        if (a[1] > y) != (b[1] > y):
            if x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
                c = not c
    return c


def area(poly):
    p = np.asarray(poly)
    return abs(float(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - p[:, 1] * np.roll(p[:, 0], -1)))) / 2


def segment_distance(a, b, c, d):
    a,b,c,d = [np.asarray(x,float) for x in [a,b,c,d]]
    def cross(u,v):return u[0]*v[1]-u[1]*v[0]
    ab,cd=b-a,d-c
    den=cross(ab,cd)
    if abs(den)>1e-9:
        u,v=cross(c-a,cd)/den,cross(c-a,ab)/den
        if 0<=u<=1 and 0<=v<=1:return 0.
    def point_line(p,q,r):
        u=np.clip(np.dot(p-q,r-q)/max(1e-15,np.dot(r-q,r-q)),0,1)
        return np.linalg.norm(p-(q+u*(r-q)))
    return min(point_line(a,c,d),point_line(b,c,d),point_line(c,a,b),point_line(d,a,b))


def polygon_contact(a,b):
    if any(inside(p,b) for p in a) or any(inside(p,a) for p in b):return True
    return any(segment_distance(p,q,r,s)<.005
               for p,q in zip(a,a[1:]+a[:1]) for r,s in zip(b,b[1:]+b[:1]))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    frame = json.loads((ROOT / 'src/data/reconstructed-frame.json').read_text())
    tf = frame['transform']['rawToCampus']
    s, r, t = tf['scale'], np.asarray(tf['rotation']), np.asarray(tf['translation'])
    rec = pycolmap.Reconstruction(ROOT / frame['sourceModel'])
    byname = {im.name: im for im in rec.images.values()}

    def ray(pixels, image_name, y=0):
        im = byname[image_name]
        cam = rec.cameras[im.camera_id]
        center = s * (r @ im.projection_center()) + t
        rays = np.c_[cam.cam_from_img(np.asarray(pixels, float)), np.ones(len(pixels))]
        rays = rays @ im.cam_from_world().rotation.matrix() @ r.T
        d = (y - center[1]) / rays[:, 1]
        if np.any(d <= 0):
            raise ValueError('Plane is behind the source camera')
        return (center + d[:, None] * rays)[:, [0, 2]]

    def pixel(xz, image_name, y=.06):
        im = byname[image_name]
        cam = rec.cameras[im.camera_id]
        xz = np.asarray(xz)
        xyz = np.c_[xz[:, 0], np.full(len(xz), y), xz[:, 1]]
        raw = (xyz - t) @ r / s
        camera_points = raw @ im.cam_from_world().rotation.matrix().T + im.cam_from_world().translation
        return cam.img_from_cam(camera_points)

    # These source controls are genuine near-ground features.  The gallery
    # roof and timber/V-shelter tops are deliberately not ground controls.
    measured = [
        dict(id='a-wall-foot-visible-line', garden='A', image='aerial_f0001700.jpg', seconds=68,
             kind='walk-centerline-reference', planeY=0,
             pixels=[[570,706],[713,620],[896,517]],
             descriptionZh='励志楼外墙脚可见窄通行带的纵向参考点；只约束中心走向，未量出两侧路缘。'),
        dict(id='a-visible-garden-walk', garden='A', image='aerial_f0001700.jpg', seconds=68,
             kind='visible-walk-polygon', planeY=0,
             pixels=[[728,247],[805,224],[831,228],[887,245],[835,266],[786,275],
                     [754,304],[742,358],[728,392],[712,403],[721,350],[727,294]],
             descriptionZh='既有A可见六边砖片段，只引用、不重复新增。'),
        dict(id='b-visible-statue-paving', garden='B', image='aerial_f0001250.jpg', seconds=50,
             kind='visible-walk-polygon', planeY=0,
             pixels=[[421,600],[421,642],[478,656],[548,598],[528,592],[489,616],[444,608]],
             descriptionZh='既有B像前红边铺地，只引用、不扩大为整个庭园。'),
        dict(id='b-statue-foot-check', garden='B', image='aerial_f0001350.jpg', seconds=54,
             kind='ground-anchor', planeY=0, pixels=[[455,543]],
             descriptionZh='独立54秒像台地脚，核对50秒铺地所在空间；不是入口路缘。'),
    ]
    for ob in measured:
        ob['campusXZ'] = ray(ob['pixels'], ob['image'], ob['planeY']).round(5).tolist()
        ob['planeHeightSensitivity'] = {
            str(y): ray(ob['pixels'], ob['image'], ob['planeY'] + y).round(5).tolist()
            for y in [-.25, .25]}
        rng = np.random.default_rng(107)
        p = np.asarray(ob['pixels'], float)
        trials = np.asarray([ray(p + rng.uniform(-3,3,p.shape), ob['image'], ob['planeY']) for _ in range(200)])
        base = np.asarray(ob['campusXZ'])
        ob['pixelPerturbation3px95DistanceMetres'] = np.quantile(np.linalg.norm(trials-base, axis=2), .95, axis=0).round(3).tolist()
        ob['measurementStatus'] = 'registered-ray-ground-intersection-with-assumed-plane'

    lower = np.asarray(measured[0]['campusXZ'])
    # Straighten only the small centerline waviness.  Preserve every observed
    # ray intersection and the correction magnitude in the review.
    center = lower.mean(0)
    _, _, vt = np.linalg.svd(lower - center)
    regularized = center + ((lower-center) @ vt[0])[:, None] * vt[0]
    lower_line = regularized[[0,-1]].round(4).tolist()
    common_a = ['aerial:68','immersive:114','immersive:120','immersive:138','immersive:145','pano:15f56832827668b7']
    common_b = ['aerial:50','aerial:54','immersive:327','immersive:343','immersive:355','immersive:374','pano:4712c49ee900a84f']
    rows = [
        ('garden-a-lizhi-wall-walk','A','A庭园励志墙脚窄步道',lower_line,1.4,'visible-centerline-estimated-width',
         '68秒原图墙脚参考线，细小读点起伏用一条直线规整；1.4m宽是保守通行带估计，不是量得路缘。',
         ['a-wall-foot-visible-line'], .8),
        ('garden-a-platform-side-link','A','A庭园台缘与墙脚间曲径',
         [[-41.8,7.8],[-41.8,10.5],[-41.6,12.7],[-42.0,15.0],[-41.8,16.9]],1.4,'interpreted-occluded-path',
         '全景确认六边砖在台缘/种植岛间弯行；北端接墙脚带，南端接既有可见台缘。树下转点为近似，不跨已记录绿篱边。',
         ['a-wall-foot-visible-line','garden-a-platform-visible-rim'],1.5),
        ('garden-a-lab-side-entry','A','A庭园场边巷侧白柱入口',
         [[-61.1,20.0],[-57.3,20.0],[-54.2,19.2],[-52.0,19.2]],1.6,'interpreted-occluded-connection',
         '114秒从停车巷旁白柱廊连续入园，68秒同侧可见圆梯/场边长楼与铺地。连接只补窄带；柱间开口和树下短段约略放置，不铺整片车道前场。',
         ['a-visible-garden-walk','sports-lab-east-continuous-access'],1.8),
        ('garden-a-shiben-side-walk','A','A庭园师本墙旁与木廊通行带',
         [[-51.0,20.5],[-52.5,20.5],[-54.0,22.8],[-52.0,25.2],[-45.0,25.2],[-15.0,25.2]],1.5,'interpreted-occluded-path',
         '68秒树冠下的墙旁通道与木廊出口，结合120至145连续走镜/全景补齐；西端绕既有绿篱已露边线外侧，保留庭园中央种植岛。临墙范围为近似通行子集。',
         ['a-visible-garden-walk'],2.0),
        ('garden-a-main-axis-entry','A','A庭园木廊至主轴步道',
         [[-15.0,25.2],[-9.8,25.2]],2.0,'interpreted-occluded-connection',
         '138至145从木廊走出至主路砖带。只接西侧人行砖带，不跨沥青车道；树下起点和2m宽度为合理补齐。',
         ['garden-a-shiben-side-walk','main-axis-west-sidewalk'],1.8),
        ('garden-b-chaoyue-wall-walk','B','B庭园超越墙旁六边砖步道',
         [[13.0,25.0],[45.0,25.0]],1.8,'interpreted-occluded-path',
         '4712全景沿爬山虎墙可见连续六边砖与两侧花栏，327至374在同园行走。路大体直，离墙保留种植带，未把绿篱铺掉；位置由50/54园区与像台锚约束、边界含约2m估计。',
         ['b-visible-statue-paving','b-statue-foot-check'],2.0),
        ('garden-b-main-axis-entry','B','B庭园主轴侧入口',
         [[2.5,25.0],[13.0,25.0]],2.0,'interpreted-occluded-connection',
         '374至388出园回主轴，木廊、花栏与主路砖带对应。只补入口通行子集，2m宽度和树挡折点为估计；不接两馆后侧或东巷。',
         ['garden-b-chaoyue-wall-walk','main-axis-east-sidewalk'],2.0),
        ('garden-b-statue-paving-link','B','B庭园墙旁至像前铺地通路',
         [[33.2,25.0],[32.5,22.7],[32.6,20.0],[33.0,16.5]],1.8,'interpreted-occluded-path',
         '从可见像前铺地南缘接全景圆棚旁硬地/六边砖通路。绕行折点为近似，圆棚顶不当路面控制，不复制整圆平台或整园铺地。',
         ['b-visible-statue-paving','garden-b-chaoyue-wall-walk'],2.0),
        ('garden-b-colonnade-side-inner-walk','B','B庭园柱廊侧内步道',
         [[45.0,25.0],[48.1,23.3],[48.1,19.0]],1.6,'interpreted-occluded-path',
         '327秒白柱廊旁确有入园硬地，54秒该侧为低廊屋顶遮挡。只保留庭园内部窄带并在19m处收口，不把低廊顶投为地面，也不接东侧外巷。绿门未定米制位置，不能据此穿门。',
         ['garden-b-chaoyue-wall-walk'],2.2),
    ]
    features = []
    for fid, garden, name, line, width, status, note, controls, uncertainty in rows:
        features.append(dict(id=fid, entityId='garden-lizhi-shiben' if garden=='A' else 'garden-boxue-chaoyue',
            name=name, kind='walkway', polygon=strip(line,width), polyline=line,
            width=width, surfaceY=.074, materialRole='paving',
            evidence=common_a if garden=='A' else common_b,
            reliability='可见通行关系和注册相机约束；遮挡内线位、路宽为规整估计',
            status=status, inferred=status!='visible-centerline-estimated-width',
            controlIds=controls, estimatedBoundaryUncertaintyMetres=uncertainty,
            sourceAnnotations='reference/spatial-layout/garden-access/observations.json',
            notesZh=note, garden=garden))
    selected_images = ['aerial_f0001250.jpg','aerial_f0001350.jpg','aerial_f0001700.jpg']
    cameras=[]
    for name in selected_images:
        im = byname[name]; cam = rec.cameras[im.camera_id]
        cameras.append(dict(imageName=name,imageId=im.image_id,cameraId=im.camera_id,
            imageSize=[cam.width,cam.height],model=cam.model.name,params=cam.params.tolist(),
            cameraFromWorldRotation=im.cam_from_world().rotation.matrix().tolist(),
            cameraFromWorldTranslation=im.cam_from_world().translation.tolist(),
            centerCampus=(s*(r@im.projection_center())+t).tolist()))
    constraints=[
        dict(id='garden-b-green-gate-no-through-link',status='barrier-retained-world-location-unmeasured',
             evidence=['immersive:343','pano:4712c49ee900a84f'],
             forbiddenConnection=['garden-boxue-chaoyue','boxue-east-service-lane'],
             notesZh='全景/343秒窄路尽端绿门未穿。仅知存在封闭/受控尽端，不伪造其米制落点；本批没有任何B庭园至博学东外巷边。'),
        dict(id='gallery-and-pergola-roofs-not-ground',status='excluded-ground-control',
             evidence=['aerial:50','aerial:54','aerial:68'],
             notesZh='50/54蓝白低廊、68木廊和V棚均是高处屋顶/梁，未作为零高铺地控制。'),
    ]
    connections=[
        dict(id='a-west-lab-road',featureId='garden-a-lab-side-entry',targetFeatureId='sports-lab-east-continuous-access',point=[-61.1,20.0],status='topology-supported-position-approximate'),
        dict(id='a-east-axis-paving',featureId='garden-a-main-axis-entry',targetFeatureId='main-axis-west-sidewalk',point=[-9.8,25.2],status='continuous-video-supported-position-approximate'),
        dict(id='b-west-axis-paving',featureId='garden-b-main-axis-entry',targetFeatureId='main-axis-east-sidewalk',point=[2.5,25.0],status='continuous-video-supported-position-approximate'),
        dict(id='b-internal-colonnade-end',featureId='garden-b-colonnade-side-inner-walk',point=[48.1,19.0],status='internal-only-no-external-outlet'),
    ]
    observations=dict(schemaVersion='garden-access-observations-1.0',sourceModel=frame['sourceModel'],
        sourceTransform=tf,sourceCameras=cameras,observations=measured,
        regularization=dict(featureId='garden-a-lizhi-wall-walk',method='orthogonal-PCA-centerline-only',
            originalXZ=lower.tolist(),regularizedXZ=regularized.tolist(),
            maximumMoveMetres=float(np.linalg.norm(lower-regularized,axis=1).max()),
            widthMeasured=False),
        interpretedCenterlines=[dict(id=f['id'],centerline=f['polyline'],width=f['width'],
            sourceStatus=f['status'],notesZh=f['notesZh']) for f in features if f['inferred']],
        constraints=constraints,connectionEndpoints=connections)
    dump(OUT/'observations.json',observations)
    data=dict(schemaVersion='garden-access-1.0',sourceTransform=tf,coordinateSystem=frame['axes'],
        sourceModel=frame['sourceModel'],sourceObservations='reference/spatial-layout/garden-access/observations.json',
        status='source-constrained-interpreted-access-not-survey',features=features,objects=[],
        existingFeatureReferences=['garden-a-east-visible-walk','garden-a-platform-visible-rim',
            'garden-b-statue-forecourt-visible-paving'],
        connectionEndpoints=connections,barriers=constraints,
        limitationsZh=['校园尺度沿用航拍地面框架，整体约±15%；入口和树下路宽/转点另有约1–2.2m解释误差。',
            '实露像点反投、近地平面高度假设与合理补接分开留档；九条窄带不等于实测全部路缘。',
            '全景用于确认六边砖、花栏、种植岛、白柱和门墙身份；全景并未取得全站可靠校园相机，不用其跳转顺序测距。',
            'B尽端绿门与已知种植区保留；没有庭园至博学东巷的无条件边，也没有跨楼屋面道路。'])
    dump(DATA,data)

    # Original source images overlaid with the interpreted plan.  A projected
    # line behind vegetation is labelled an interpretation, not a visible edge.
    colors={'A':'#28d2e6','B':'#ffc653'}
    font=ImageFont.truetype(FONT,18)
    for name, sec in zip(selected_images,[50,54,68]):
        board=Image.open(ROOT/'artifacts/group-sfm/aerial-campus-coarse/images'/name).convert('RGB')
        d=ImageDraw.Draw(board)
        garden='A' if sec==68 else 'B'
        for f in features:
            if f['garden']!=garden:continue
            p=pixel(f['polygon'],name)
            d.line([tuple(v) for v in p]+[tuple(p[0])],fill=colors[garden],width=2)
            q=pixel([f['polyline'][len(f['polyline'])//2]],name)[0]
            if 0<=q[0]<1280 and 35<q[1]<700:
                d.text(tuple(q),f['id'].split('garden-')[1],font=font,fill=colors[garden])
        for ob in measured:
            if ob['image']!=name:continue
            pp=[tuple(v) for v in ob['pixels']]
            if len(pp)>1:d.line(pp+([] if ob['kind'].endswith('reference') else [pp[0]]),fill='#e666ff',width=3)
            for x,y in pp:d.ellipse((x-3,y-3,x+3,y+3),fill='#e666ff')
        d.rectangle((0,0,1280,31),fill='#132728')
        d.text((10,2),f'{sec}秒原帧回投：紫=实际像点；彩线=窄带估计，树下线不是实露路缘',font=font,fill='white')
        board.save(OUT/f'access-backprojection-{sec:03d}.jpg',quality=94)

    # Plan and clearance audit against existing solids are collision checks,
    # not a reverse proof of the source interpretation.
    plan=Image.new('RGB',(1420,660),'#f4f2e8'); d=ImageDraw.Draw(plan)
    def pt(p):return ((p[0]+70)*10+20,(p[1]+5)*12+70)
    solids=[]
    for o in frame['objects']:
        if o['id'] not in ['lizhi','boxue','shiben','chaoyue']:continue
        for part in o.get('parts',[]):
            if part.get('openGroundFloor') or 'gallery' in part.get('kind',''):continue
            pp=part['polygon'];solids.append((o['id'],part['id'],pp))
            d.polygon([pt(p) for p in pp],fill='#d2d3cb',outline='#91978f')
        d.text(pt([np.mean([p[0] for part in o['parts'] for p in part['polygon']]),
                        np.mean([p[1] for part in o['parts'] for p in part['polygon']])]),o['name'],font=font,fill='#4b514b')
    # Existing reviewed ground remains a different color from new connections.
    olda=json.loads((ROOT/'src/data/reconstructed-gardens.json').read_text())
    oldb=json.loads((ROOT/'src/data/reconstructed-garden-b.json').read_text())
    for g in olda['gardens']:
        for f in g['features']:
            if f.get('polygon') and f.get('kind') in ['walkway','platform']:
                d.polygon([pt(p) for p in f['polygon']],fill='#af97ca')
            elif f.get('polyline') and f.get('kind')=='hedge-edge' and f.get('renderByDefault',True):
                d.line([pt(p) for p in f['polyline']],fill='#3a9554',width=4)
    for f in oldb['features']:
        if 'polygon' in f:d.polygon([pt(p) for p in f['polygon']],fill='#af97ca')
    for f in features:d.polygon([pt(p) for p in f['polygon']],fill=colors[f['garden']],outline='#4a736a')
    for line in [[[-9.8,-2],[-9.8,39]],[[2.5,-2],[2.5,39]],[[-61.1,-2],[-61.1,39]]]:
        d.line([pt(p) for p in line],fill='#777e75',width=3)
    for c in connections:
        p=pt(c['point']);d.ellipse((p[0]-5,p[1]-5,p[0]+5,p[1]+5),fill='#d34e38')
    d.text((20,8),'庭园入口与通行带：北向上、东向右；紫=既有可见铺地，青/黄=本批窄带解释',font=font,fill='#273c32')
    d.text((20,34),'B绿门不穿、无东巷出口；灰楼体仅用于碰撞审查，不能替代影像证据',font=font,fill='#273c32')
    plan.save(OUT/'garden-access-plan.jpg',quality=95)
    collisions=[]
    for f in features:
        pp=f['polygon'];p=np.asarray(pp)
        for oid,pid,solid in solids:
            a=np.asarray(solid)
            lo=np.maximum(p.min(0),a.min(0));hi=np.minimum(p.max(0),a.max(0))
            if np.any(hi<=lo):continue
            xx=np.arange(lo[0]+.05,hi[0],.1);zz=np.arange(lo[1]+.05,hi[1],.1)
            n=sum(inside([x,z],pp) and inside([x,z],solid) for x in xx for z in zz)
            if n:collisions.append(dict(feature=f['id'],objectId=oid,partId=pid,approxOverlapArea=n*.01))
    report=dict(featureCount=len(features),featureAreasMetresSquared={f['id']:round(area(f['polygon']),3) for f in features},
        solidOverlapGridStep=.1,solidOverlaps=collisions,
        noBToEastLane=True,closedGateWorldPosition='not-invented',
        originalControlsPreserved=True,sourceCameras=[x['imageName'] for x in cameras])
    reviewed_paving=[]
    known_hedges=[]
    for garden in olda['gardens']:
        for f in garden['features']:
            if f.get('polygon') and f['kind'] in ['walkway','platform']:reviewed_paving.append(f)
            if f.get('polyline') and f['kind']=='hedge-edge' and f.get('renderByDefault',True):known_hedges.append(f)
    reviewed_paving.extend(f for f in oldb['features'] if f.get('polygon'))
    all_walks=features+reviewed_paving
    edges=[]
    for i,a in enumerate(all_walks):
        for b in all_walks[i+1:]:
            if polygon_contact(a['polygon'],b['polygon']):edges.append([a['id'],b['id']])
    neighbors={f['id']:set() for f in all_walks}
    for a,b in edges:neighbors[a].add(b);neighbors[b].add(a)
    connected=set(['garden-a-main-axis-entry','garden-b-main-axis-entry'])
    pending=list(connected)
    while pending:
        for nxt in neighbors[pending.pop()]-connected:connected.add(nxt);pending.append(nxt)
    report['geometricPavingConnections']=edges
    report['newFeaturesWithoutPathToMainAxis']=[f['id'] for f in features if f['id'] not in connected]
    hedge_crossings=[]
    for f in features:
        for h in known_hedges:
            line=h['polyline'];pp=f['polygon']
            if any(inside(p,pp) for p in line) or any(segment_distance(a,b,c,d)<.005
                    for a,b in zip(line,line[1:]) for c,d in zip(pp,pp[1:]+pp[:1])):
                hedge_crossings.append([f['id'],h['id']])
    report['crossingsOfReviewedVisibleHedgeLines']=hedge_crossings
    targets={f['id']:f for fn in ['reconstructed-main-axis.json','reconstructed-road-network.json']
             for f in json.loads((ROOT/'src/data'/fn).read_text())['features']}
    report['externalEndpointInsideTarget']={c['id']:inside(c['point'],targets[c['targetFeatureId']]['polygon'])
        for c in connections if c.get('targetFeatureId')}
    dump(OUT/'validation.json',report)
    (OUT/'README.md').write_text('''# 庭园入口与柱廊侧通路

本批补齐A（励志—师本）与B（博学—超越）的窄步行带，不铺满庭园。

- `observations.json`：68秒墙脚与实露铺地、50秒像前铺地、54秒像台脚的原像点/相机/零高反投和扰动；树下解释中心线单列。
- `access-backprojection-{050,054,068}.jpg`：新窄带回投原航拍，紫色为原控制，彩色为解释轮廓；树枝遮住的线不能称实露路缘。
- `garden-access-plan.jpg`：两园与既有楼体、可见铺地的关系。楼体仅做碰撞审查，没有用旧模型证明道路。
- `validation.json`：生成面积、实体碰撞采样和约束记录。
- `../../../src/data/reconstructed-garden-access.json`：合并用独立features、接合端点和门墙限制。

A以68秒实露墙脚/台缘为锚，114→120的白柱入口、138→145木廊出口说明可通行关系；西接场边巷，东接主轴西砖带。两段连接与墙旁树下路径的具体边线为合理解释。B沿4712全景明确的六边砖/爬山虎墙旁通路，在像前已见铺地与327→374实走入口之间补窄带，主轴侧入口以374→388复核。B柱廊侧仅保留庭园内部支线，**没有连接博学东外巷，没有穿343/4712尽端绿门**。绿门精确校园落点未解，不伪造门位置。

所有宽度（1.4–2米）和树下折点明确为估计，边界约1–2.2米另叠校园全局尺度约±15%。50/54蓝白低廊、68木廊/V棚屋顶不作为Y0道路；全景未取得可靠整站校园姿态，未拿它测距离。主要直段按用户允许规整，必要短连接明示推断，中央绿地及已记录绿篱保留。

复现：`/data/miniconda3/envs/da3/bin/python scripts/reconstruct-garden-access.py`。
''')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if collisions:raise RuntimeError('New garden walk overlaps solid building; inspect validation.json')
    if report['newFeaturesWithoutPathToMainAxis'] or hedge_crossings:
        raise RuntimeError('Disconnected paving or known hedge crossing; inspect validation.json')


if __name__=='__main__':
    main()
