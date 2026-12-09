#!/usr/bin/env python3
"""Interpret source observations as straight, continuous two-hall access roads.

Raw registered-camera observations remain unchanged. Shared directions and
constant widths regularize the road interpretation; the curved library apron
remains curved. An exact planar boundary union produces one non-overlapping
render surface, without moving any existing building or source camera.
"""
from pathlib import Path
import hashlib
import json
import math
import shutil
import sys

import cv2
import numpy as np
import pycolmap
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '.tools/python'))
from shapely.geometry import Polygon, MultiPolygon, GeometryCollection
from shapely.ops import unary_union
from shapely import set_precision

OUT = ROOT / 'reference/spatial-layout/two-halls-access-review'
MODEL = 'artifacts/group-sfm/aerial-campus-coarse/models/0'
IMAGE_DIR = ROOT / 'artifacts/group-sfm/aerial-campus-coarse/images'
DATA_PATH = ROOT / 'src/data/reconstructed-two-halls-access.json'

# Every pixel is in the original registered 1280 x 720 image.  These are
# interior visible-ground limits; the elevated blue eave is NOT a curb.
OBSERVATIONS = [
    dict(id='east-side-visible-pavement-114', seconds=114, role='visible-paving-subset',
         pixels=[[52,620],[68,598],[86,574],[106,550],[122,526],[135,505],
                 [156,510],[143,531],[128,555],[111,577],[94,599],[75,622]],
         uncertaintyPixels=4,
         noteZh='超越东侧红砖小楼与蓝白低边界建筑之间可见窄地面；描可见通行子集，非高屋檐或墙顶。靠南端被旧楼屋檐遮的边不当实测墙脚。'),
    dict(id='east-side-visible-pavement-118', seconds=118, role='visible-paving-subset',
         pixels=[[14,665],[35,635],[54,605],[73,574],[91,546],
                 [116,550],[99,578],[80,608],[61,637],[39,666]],
         uncertaintyPixels=4,
         noteZh='118秒同一条窄巷的独立可见地面；近图书馆处在屋檐外保持窄子集，不向科学馆后侧延长。'),
    dict(id='service-lane-floor-154', seconds=154, role='visible-paving-subset',
         pixels=[[251,185],[330,180],[375,285],[438,420],[505,565],[578,660],
                 [464,674],[420,660],[367,565],[311,420],[271,285]],
         uncertaintyPixels=4,
         noteZh='灰红砖面中的保守通行范围；左边没有沿高处蓝色檐口描线，右边未扩到墙脚花池。车和树遮的短段只在同一条可见砖带内连接。'),
    dict(id='side-junction-floor-152', seconds=152, role='visible-paving-subset',
         pixels=[[421,563],[466,546],[538,566],[653,583],[665,627],[580,641],[473,664]],
         uncertaintyPixels=3,
         noteZh='服务巷口的可见红灰砖地，沿低绿篱与门前花坛外缘之间取保守子集。'),
    dict(id='curved-entry-apron-152', seconds=152, role='visible-paving-subset',
         pixels=[[722,566],[902,490],[1015,466],[1100,495],[965,599],[947,690],[840,690],[785,630]],
         uncertaintyPixels=3,
         noteZh='弧形入口外侧地面，避开馆前绿植岛和台阶，不从楼体空隙自动铺满。'),
    dict(id='curved-entry-passage-146', seconds=146, role='visible-paving-subset',
         pixels=[[738,417],[805,364],[864,308],[918,263],[960,228],[994,207],
                 [1034,230],[1040,280],[1001,329],[930,389],[860,436],[775,474]],
         uncertaintyPixels=4,
         noteZh='弧形玻璃入口外侧至两馆前场的可见灰色硬地通行子集；不含玻璃前台阶、树池或科学馆内部。'),
    dict(id='planter-outer-turn-154', seconds=154, role='visible-paving-subset',
         pixels=[[578,660],[620,655],[650,650],[690,640],[730,620],[760,600],
                 [790,610],[800,650],[750,690],[650,715],[540,715]],
         uncertaintyPixels=4,
         noteZh='154秒可见的花坛外侧砖地转角，连服务巷口与弧面入口前地面；不用146秒遮住地面的高屋檐描边。'),
    dict(id='forecourt-front-link-138', seconds=138, role='visible-paving-subset',
         pixels=[[220,335],[270,339],[320,340],[375,340],[425,336],[470,328],
                 [491,336],[485,345],[460,345],[425,346],[375,346],[320,346],
                 [280,352],[250,362],[220,370]],
         uncertaintyPixels=3,
         noteZh='138秒树池外侧、科学馆门厅抬高栏杆后方真正可见的窄灰地；不沿约y350–390的屋顶栏杆投地面，不把树冠影子当路缘。'),
    dict(id='library-forecourt-138-holdout', seconds=138, role='existing-feature-independent-check',
         pixels=[[465,240],[590,225],[601,306],[500,334],[424,355],[433,280]],
         uncertaintyPixels=3,
         noteZh='现有两馆露天前场的原帧控制；仅作为连通终点和复核，不重复导出实体。'),
    dict(id='service-floor-152-holdout', seconds=152, role='independent-visible-ground-check',
         pixels=[[226,306],[244,300],[291,362],[327,409],[353,444],[340,456],[297,408],[260,356]],
         uncertaintyPixels=3,
         noteZh='152秒独立可见砖面窄条，用于检查154秒巷道范围是否覆盖相同地面；不是路缘。'),
    dict(id='planter-exclusion-152', seconds=152, role='do-not-pave',
         pixels=[[533,501],[585,500],[624,522],[685,529],[720,551],[652,568],[590,551]],
         uncertaintyPixels=4,
         noteZh='入口转角花坛/低绿植岛，保留不铺；不把树冠外缘当花坛地脚。'),
]


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def area(poly):
    p = np.asarray(poly, float)
    q = np.roll(p, -1, axis=0)
    return abs(float((p[:,0]*q[:,1]-p[:,1]*q[:,0]).sum())) / 2


def clip_against_convex(subject, clip):
    """Exact local intersection for the tiny convex curved-facade overlap."""
    subject=[np.asarray(p,float)for p in subject];clip=np.array(clip,float)
    signed=(clip[:,0]*np.roll(clip[:,1],-1)-clip[:,1]*np.roll(clip[:,0],-1)).sum()
    sign=1 if signed>=0 else -1
    for a,b in zip(clip,np.roll(clip,-1,axis=0)):
        if not subject:break
        output=[];edge=b-a
        def side(p):return sign*(edge[0]*(p[1]-a[1])-edge[1]*(p[0]-a[0]))
        previous=subject[-1];dp=side(previous)
        for current in subject:
            dc=side(current)
            if (dc>=0)!=(dp>=0):output.append(previous+(current-previous)*dp/(dp-dc))
            if dc>=0:output.append(current)
            previous,dp=current,dc
        subject=output
    return [p.tolist()for p in subject]


def cross(a,b):return float(a[0]*b[1]-a[1]*b[0])


def straight_strip(start,end,width):
    start,end=np.array(start,float),np.array(end,float)
    d=end-start;n=np.array([-d[1],d[0]])/np.linalg.norm(d)*width/2
    return [(start+n).tolist(),(end+n).tolist(),(end-n).tolist(),(start-n).tolist()]


def curved_strip(control,width,count=25):
    """One smooth cubic Bezier centreline, constant perpendicular width."""
    p=np.array(control,float);t=np.linspace(0,1,count)[:,None]
    centers=(1-t)**3*p[0]+3*(1-t)**2*t*p[1]+3*(1-t)*t*t*p[2]+t**3*p[3]
    tangent=3*(1-t)**2*(p[1]-p[0])+6*(1-t)*t*(p[2]-p[1])+3*t*t*(p[3]-p[2])
    normals=np.c_[-tangent[:,1],tangent[:,0]]/np.linalg.norm(tangent,axis=1)[:,None]*width/2
    return np.vstack([centers+normals,(centers-normals)[::-1]]).tolist(),centers.tolist()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'frames').mkdir(exist_ok=True)
    (OUT / 'reprojections').mkdir(exist_ok=True)
    frame = json.loads((ROOT / 'src/data/reconstructed-frame.json').read_text())
    tf = frame['transform']['rawToCampus']
    scale, rot, trans = tf['scale'], np.array(tf['rotation']), np.array(tf['translation'])
    rec = pycolmap.Reconstruction(ROOT / MODEL)
    images = {im.name: im for im in rec.images.values()}

    def ground(seconds, pixels, y=0):
        im = images[f'aerial_f{seconds * 25:07d}.jpg']
        cam = rec.cameras[im.camera_id]
        center = scale * rot @ im.projection_center() + trans
        rays = np.c_[cam.cam_from_img(np.asarray(pixels, float)), np.ones(len(pixels))]
        rays = rays @ im.cam_from_world().rotation.matrix() @ rot.T
        distances = (y - center[1]) / rays[:, 1]
        if np.any(distances <= 0):
            raise ValueError('Ground point behind source camera')
        return (center + distances[:, None] * rays)[:, [0, 2]]

    def project(seconds, xz, y=0):
        im = images[f'aerial_f{seconds * 25:07d}.jpg']; cam = rec.cameras[im.camera_id]
        xz = np.asarray(xz)
        raw = (np.c_[xz[:, 0], np.full(len(xz), y), xz[:, 1]] - trans) @ rot / scale
        pose = im.cam_from_world()
        points = raw @ pose.rotation.matrix().T + pose.translation
        return cam.img_from_cam(points)

    cameras = {}
    for seconds in [114,118,138,142,146,152,154,164]:
        name = f'aerial_f{seconds * 25:07d}.jpg'; im = images[name]; cam = rec.cameras[im.camera_id]
        path = IMAGE_DIR / name
        if (cam.width, cam.height) != (1280,720):
            raise ValueError('Source pixels require original 1280 x 720 image')
        shutil.copy2(path, OUT / 'frames' / name)
        cameras[name] = dict(imageId=int(im.image_id), cameraId=int(im.camera_id),
            cameraModel=cam.model_name, width=cam.width, height=cam.height, parameters=cam.params.tolist(),
            camFromWorld=im.cam_from_world().matrix().tolist(), projectionCenterCampus=(scale*rot@im.projection_center()+trans).tolist(),
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(), originalFile=str(path.relative_to(ROOT)))

    obs = []
    for source in OBSERVATIONS:
        item = {**source, 'sourceImage': f"aerial_f{source['seconds']*25:07d}.jpg"}
        polygon = ground(source['seconds'], source['pixels'])
        item['campusXZ'] = polygon.tolist()
        item['groundHeightSensitivity'] = {str(y): ground(source['seconds'], source['pixels'], y).tolist() for y in [-.25,.25]}
        item['areaSquareMetresApproximate'] = area(polygon)
        error = np.linalg.norm(project(source['seconds'], polygon)-np.array(source['pixels']), axis=1)
        item['selfReprojectionErrorPixelsMax'] = float(error.max())
        item['selfReprojectionQualification'] = 'Numerical roundtrip only, not independent accuracy.'
        obs.append(item)
    byid = {o['id']:o for o in obs}
    common = dict(sourceData='src/data/reconstructed-two-halls-access.json',
        sourceAnnotations='reference/spatial-layout/two-halls-access-review/source-observations.json',
        reliability='原始注册相机地面投影与连续原片/全景共同约束；保守可见铺地子集，未测路缘',
        materialRole='paving', surfaceY=.075)
    definitions = [
        ('two-halls-north-service-lane','图书馆北侧砖铺服务巷','road','service-lane-floor-154',
         ['aerial:154','aerial:152','immersive:282','immersive:300','pano:46d527f0fd082167'],
         '服务巷在常态可通行；保留红灰砖面，尽头的两扇卷帘门在原片关闭，不能画成穿楼道路。汽车和短时遮挡不作为截断。'),
        ('two-halls-service-junction','服务巷口转角铺地','walkway','side-junction-floor-152',
         ['aerial:152','aerial:154','immersive:278','immersive:282'],
         '转角低绿篱和图书馆花坛之间的可见铺地。树遮和屋檐遮挡的小缺口不凭空扩宽。'),
        ('two-halls-curved-entry-apron','图书馆弧面入口外侧铺地','walkway','curved-entry-apron-152',
         ['aerial:152','aerial:146','immersive:208','immersive:265','pano:46d527f0fd082167'],
         '由主路侧人行铺地到弧面入口的外部通行区域；花坛和台阶不铺平。'),
        ('two-halls-curved-entry-passage','弧面入口至两馆前场通行地面','plaza','curved-entry-passage-146',
         ['aerial:146','aerial:138','aerial:142','immersive:201','immersive:208','pano:46d527f0fd082167'],
         '连接入口外侧与已有两馆露天前场，依据实际灰色硬地；只表达可见通行子集，不推断两楼室内联通。'),
        ('two-halls-planter-outer-turn','馆前花坛外侧转角通行地面','walkway','planter-outer-turn-154',
         ['aerial:154','aerial:152','immersive:265','immersive:278','immersive:282'],
         '沿可见花坛外侧铺地转入服务巷；保留绿植岛，不从花坛中穿过。154秒给出可见地面，146秒对应处被高屋檐遮挡，不能把该屋檐当路障。'),
        ('two-halls-forecourt-front-link','两馆前场入口灰地接头','plaza','forecourt-front-link-138',
         ['aerial:138','aerial:142','immersive:201','immersive:208','pano:46d527f0fd082167'],
         '沿绿植岛外侧真实灰色硬地接入原有露天前场；只是可见通行子集，不铺满树池或未见的楼后空隙。'),
    ]
    features = []
    for ident,name,kind,source_id,evidence,note in definitions:
        source=byid[source_id]
        features.append(dict(id=ident,name=name,kind=kind,polygon=source['campusXZ'],
            evidence=evidence, notesZh=note,sourceSections=[source_id],sourceImage=source['sourceImage'],
            sourcePixels=source['pixels'], **common))

    # Independent views constrain this southern continuation of the east lane.
    # Fit only the visible pavement interior, not the neighbouring old roof.
    # The short z17..24 interface is explicitly an occluded interpolation,
    # supported by the user's route identity but not a newly observed curb.
    lane_controls=[]
    for ident,count in [('east-side-visible-pavement-114',6),('east-side-visible-pavement-118',5)]:
        o=byid[ident];p=np.array(o['campusXZ'])
        for side,indices in [('east',range(count)),('west',range(count,len(p)))]:
            for i in indices:lane_controls.append(dict(sourceSection=ident,side=side,pixel=o['pixels'][i],campusXZ=p[i].tolist()))
    def fit_lane(side,section=None):
        p=np.array([c['campusXZ']for c in lane_controls if c['side']==side and (section is None or c['sourceSection']==section)])
        return np.linalg.lstsq(np.c_[np.ones(len(p)),p[:,1]],p[:,0],rcond=None)[0]
    lane_fit={side:fit_lane(side)for side in ['west','east']}
    lane_levels=[24,30,36,42,48,52]
    lane_edges={side:[[float(line[0]+line[1]*z),z]for z in lane_levels]for side,line in lane_fit.items()}
    for c in lane_controls:
        line=lane_fit[c['side']];x,z=c['campusXZ'];c['xResidualMetresApproximate']=float(x-line[0]-line[1]*z)
    lane_evidence=['aerial:114','aerial:118','aerial:152','aerial:154','user:boxue-east-lane-library-endpoint']
    features.append(dict(id='east-boundary-chaoyue-library-link',name='超越东侧至图书馆侧巷通行带',kind='walkway',
        polygon=lane_edges['west']+lane_edges['east'][::-1],sourceSections=['east-side-visible-pavement-114','east-side-visible-pavement-118'],
        evidence=lane_evidence,notesZh='两帧实际窄硬地约在x54–58,z24–52；只接到图书馆北侧服务铺地。此线不是对着旧楼包络生成，不向科学馆后方延长。',**common))
    north_path=ROOT/'src/data/reconstructed-north-access.json';north_data=json.loads(north_path.read_text())
    if north_data['sourceTransform']!=tf:raise ValueError('North interface frame differs')
    north_feature=next(f for f in north_data['features']if f['id']=='boxue-east-service-lane')
    endpoint=np.array([p for p in north_feature['polygon']if abs(p[1]-17)<1e-5])
    if len(endpoint)!=2:raise ValueError('Expected existing z17 two-point interface')
    west,east=endpoint[np.argmin(endpoint[:,0])],endpoint[np.argmax(endpoint[:,0])]
    features.append(dict(id='east-boundary-chaoyue-short-occluded-interface',name='东侧巷道屋檐遮挡短接口',kind='walkway',
        polygon=[west.tolist(),lane_edges['west'][0],lane_edges['east'][0],east.tolist()],
        surfaceY=.075,materialRole='paving',sourceData='src/data/reconstructed-two-halls-access.json',
        sourceSections=['east-side-visible-pavement-114','east-side-visible-pavement-118'],evidence=lane_evidence,
        reliability='用户确认同一条到图书馆的外巷；z17–24短段受屋檐遮挡，边界由两端保守连接，非实测',
        placementBasis='Short occluded interface between independently retained northern controls and first visible southern paving, not a facade-derived road',
        notesZh='北端取已有外巷z17接口，南端取114/118实际可见铺地z24。两端有约1–3米横向差，可能含视图自标定/地面假设误差；不把这7米的转折称为已测路缘。'))

    # Preserve all old interpretations and all camera pixels. The user now
    # explicitly prefers regular straight roads to copied point-picking noise.
    raw_features=features
    raw_byid={f['id']:f for f in raw_features}
    raw_lane_fit={k:v.copy()for k,v in lane_fit.items()}
    p=np.array([c['campusXZ']for c in lane_controls]);sides=np.array([-1 if c['side']=='west'else 1 for c in lane_controls])
    east_params=np.linalg.lstsq(np.c_[p[:,1],np.ones(len(p)),sides],p[:,0],rcond=None)[0]
    east_slope,east_intercept,east_half_width=map(float,east_params)
    lane_fit={'west':np.array([east_intercept-east_half_width,east_slope]),
              'east':np.array([east_intercept+east_half_width,east_slope])}
    east_center=lambda z:np.array([east_intercept+east_slope*z,z])
    east_width=2*east_half_width/math.sqrt(1+east_slope**2)
    for c in lane_controls:
        line=lane_fit[c['side']];x,z=c['campusXZ'];c['regularizedXResidualMetresApproximate']=float(x-line[0]-line[1]*z)

    service_points=np.array(byid['service-lane-floor-154']['campusXZ'])
    straight_indices=[0,8,9,10,1,2,3,4]
    q=service_points[straight_indices];sides=np.array([-1]*4+[1]*4)
    service_params=np.linalg.lstsq(np.c_[q[:,0],np.ones(len(q)),sides],q[:,1],rcond=None)[0]
    service_slope,service_intercept,service_half_width=map(float,service_params)
    service_center=lambda x:np.array([x,service_intercept+service_slope*x])
    service_width=2*service_half_width/math.sqrt(1+service_slope**2)

    original_curve_controls=[[13.5,60],[13.5,67],[8.7,73],[7.8,81.8]]
    curve_controls=[p[:]for p in original_curve_controls]
    science_layout=json.loads((ROOT/'src/data/reconstructed-landmarks.json').read_text()).get('scienceFoyerGeometry')
    if science_layout:
        # The alumnus corrected the former taper to a wider rectangular body.
        # Re-estimate this previously hand-interpreted curved strip explicitly,
        # retaining its source pixels and first proposal below. Do not clip
        # pavement invisibly against a building to hide a contradiction.
        right=science_layout['body']['rightX']
        curve_controls[2][0]=max(curve_controls[2][0],right+2.1+.35)
        curve_controls[3][0]=max(curve_controls[3][0],right+2.1+.15)
    curve,curve_centerline=curved_strip(curve_controls,4.2)
    interpreted={
        'two-halls-north-service-lane':dict(polygon=straight_strip(service_center(18),service_center(57.3),service_width),
            centerline=[service_center(18).tolist(),service_center(57.3).tolist()],width=service_width,form='straight-parallel'),
        'two-halls-service-junction':dict(polygon=straight_strip([20,50.4],[16,55],3.6),
            centerline=[[20,50.4],[16,55]],width=3.6,form='straight-parallel-junction'),
        'two-halls-planter-outer-turn':dict(polygon=straight_strip([16,55],[13.5,61],3.3),
            centerline=[[16,55],[13.5,61]],width=3.3,form='straight-parallel-junction'),
        'two-halls-curved-entry-passage':dict(polygon=curve,centerline=curve_centerline,width=4.2,form='smooth-curved-library-apron',
            interpretationCorrection=dict(originalControlPoints=original_curve_controls,
                currentControlPoints=curve_controls,rawPixelsUnchanged=True,
                reasonZh='用户确认科学馆前厅矩形主体后，重估其外侧已有弧形步行带南段；保留约0.15米名义边缘余量，不把旧手工曲线当实测路缘。')),
        'two-halls-curved-entry-apron':dict(polygon=[[7,60],[13.5,60],[13.5,65],[7,65]],
            form='rectangular-visible-apron'),
        'two-halls-forecourt-front-link':dict(polygonParts=[straight_strip([12.6,67],[18,84.5],1.8),straight_strip([18,84.5],[22,88],1.8)],
            centerline=[[12.6,67],[18,84.5],[22,88]],width=1.8,form='two-straight-parallel-sections-with-turn'),
        'east-boundary-chaoyue-library-link':dict(polygon=straight_strip(east_center(24),east_center(52),east_width),
            centerline=[east_center(24).tolist(),east_center(52).tolist()],width=east_width,form='straight-parallel'),
        'east-boundary-chaoyue-short-occluded-interface':dict(polygon=straight_strip((west+east)/2,east_center(24),east_width),
            centerline=[((west+east)/2).tolist(),east_center(24).tolist()],width=east_width,form='straight-parallel-occluded-interface')}
    # Read the actual published feature boundary, not a separately rounded
    # camera inversion, so adjacent surfaces share the same seam exactly.
    main_data=json.loads((ROOT/'src/data/reconstructed-main-axis.json').read_text())
    existing_forecourt=next(f for f in main_data['features']if f['id']=='library-science-visible-forecourt-paving')
    # Micrometre precision avoids sub-ulp cracks after chained GEOS overlays;
    # raw camera observations are never rounded or altered.
    precision=1e-6
    exclusions=set_precision(unary_union([Polygon(byid['planter-exclusion-152']['campusXZ']),Polygon(existing_forecourt['polygon']),Polygon(north_feature['polygon'])]),precision)
    def polygons(g):
        if g.is_empty:return []
        if isinstance(g,Polygon):return [g]
        return [part for child in g.geoms for part in polygons(child)]
    def serial_polygon(p):
        return dict(polygon=[list(v)for v in list(p.exterior.coords)[:-1]],
            holes=[[list(v)for v in list(r.coords)[:-1]]for r in p.interiors])
    regularized_segments=[];rendered=GeometryCollection();features=[]
    order=['two-halls-north-service-lane','east-boundary-chaoyue-library-link','east-boundary-chaoyue-short-occluded-interface',
           'two-halls-service-junction','two-halls-planter-outer-turn','two-halls-curved-entry-passage',
           'two-halls-curved-entry-apron','two-halls-forecourt-front-link']
    for ident in order:
        interpretation=interpreted[ident];raw=raw_byid[ident]
        g=set_precision(unary_union([Polygon(v)for v in interpretation.get('polygonParts',[interpretation.get('polygon')])]),precision)
        if not g.is_valid:raise ValueError(f'Invalid regularized interpretation {ident}')
        regularized_segments.append(dict(id=ident,name=raw['name'],evidence=raw['evidence'],sourceSections=raw['sourceSections'],
            form=interpretation['form'],centerline=interpretation.get('centerline'),width=interpretation.get('width'),
            interpretationCorrection=interpretation.get('interpretationCorrection'),
            polygons=[serial_polygon(p)for p in polygons(g)],
            qualificationZh='原像点约束下的规整连续通路解释；直段边线平行、恒宽，宽度与遮挡处含建模估计，不是测绘路缘。'))
        # Priority partitions ownership, not elevation. Subtract previously
        # assigned paving and the existing forecourt, retaining exact shared
        # seams. No opaque same-height faces overlap in the deliverable.
        assigned=set_precision(g.difference(exclusions).difference(rendered),precision)
        for i,piece in enumerate(polygons(assigned)):
            if piece.area<1e-7:continue
            features.append(dict(**{k:v for k,v in raw.items()if k not in ['id','polygon','sourcePixels','sourceImage','reliability','notesZh']},
                **serial_polygon(piece),id=ident if i==0 else f'{ident}-piece-{i+1}',regularizedSegmentId=ident,
                reliability='影像与校友连续路线约束下的规整建模；原观测另存，不复制手工抖动作为路缘',
                notesZh=raw['notesZh']+' 本实体为规整后无重叠铺地分区，路口与相邻分区共边。'+interpretation.get('interpretationCorrection',{}).get('reasonZh',''),
                interpretationCorrection=interpretation.get('interpretationCorrection'),
                regularizationForm=interpretation['form']))
        rendered=set_precision(unary_union([rendered,assigned]),precision)
    whole_access=set_precision(unary_union([rendered,Polygon(existing_forecourt['polygon']),Polygon(north_feature['polygon'])]),precision)
    if len(polygons(whole_access))!=1:
        parts=polygons(whole_access)
        dump(OUT/'regularization-debug.json',dict(type=whole_access.geom_type,parts=[dict(area=p.area,bounds=list(p.bounds))for p in parts],
            distances=[[a.distance(b)for b in parts]for a in parts],features=features))
        raise ValueError('Regularized paving plus shared forecourt/northern lane is disconnected; see regularization-debug.json')
    max_overlap=max((Polygon(a['polygon'],a['holes']).intersection(Polygon(b['polygon'],b['holes'])).area
                     for i,a in enumerate(features)for b in features[i+1:]),default=0)
    if max_overlap>1e-7:raise ValueError('Opaque paving partitions overlap')
    if rendered.intersection(exclusions).area>1e-7:raise ValueError('Regularized paving overlaps reserved planter or existing forecourt')
    regularization=dict(policyZh='用户要求建筑大体方正、道路基本直；可合理推断遮挡的连续通路，保留原观测作对照。',
        serviceLaneSharedDirection=dict(zSlopePerX=service_slope,centerIntercept=service_intercept,perpendicularWidth=service_width,
            controlledBy='service-lane-floor-154',straightVertexIndices=straight_indices),
        eastLaneSharedDirection=dict(xSlopePerZ=east_slope,centerIntercept=east_intercept,perpendicularWidth=east_width),
        partitionOrder=order,segmentCount=len(regularized_segments),renderPartitionCount=len(features),
        originalObservedUnionArea=unary_union([Polygon(f['polygon'])for f in raw_features]).area,
        exactNewPavingUnionArea=rendered.area,exactPairwiseRenderOverlapAreaMax=max_overlap,
        existingForecourtOverlapArea=rendered.intersection(Polygon(existing_forecourt['polygon'])).area,
        existingNorthernLaneOverlapArea=rendered.intersection(Polygon(north_feature['polygon'])).area,
        reservedPlanterOverlapArea=rendered.intersection(Polygon(byid['planter-exclusion-152']['campusXZ'])).area,
        unionPolygons=[serial_polygon(p)for p in polygons(rendered)],sourceRoadObservationsUnchanged=True,
        overlayPrecisionMetres=precision,connectedIncludingExistingForecourtAndNorthernLane=True,
        northInterfaceEstimateZh='z17–24连接北端与首次可见南段，只保留一个合理直段转折，非已测道路弯折。',
        closedPassagesInvented=False)

    # Quantify actual polygon overlaps without moving, shrinking, or clipping
    # source-backed paving to make it agree with the old building envelopes.
    buildings = []
    landmarks=json.loads((ROOT/'src/data/reconstructed-landmarks.json').read_text())
    for f in landmarks['features']:
        if f.get('polygon') and f.get('baseY',0)<1 and f.get('kind') not in ['ground','ground-patch']:
            buildings.append(f)
    for entity in frame['objects']:
        if entity['id'] in ['chaoyue','shiben']:
            buildings.extend(p for p in entity['parts'] if p.get('polygon'))
    bounds=np.array([[-80,-40],[75,125]],float);step=.08
    def mask(polygon,holes=()):
        result=np.zeros((int((bounds[1,1]-bounds[0,1])/step)+1,int((bounds[1,0]-bounds[0,0])/step)+1),np.uint8)
        cv2.fillPoly(result,[np.round((np.array(polygon)-bounds[0])/step).astype(np.int32)],1)
        for hole in holes:cv2.fillPoly(result,[np.round((np.array(hole)-bounds[0])/step).astype(np.int32)],0)
        return result
    masks={f['id']:mask(f['polygon'],f.get('holes',[])) for f in features}
    overlaps=[]
    for f in features:
        for b in buildings:
            a=float(np.logical_and(masks[f['id']],mask(b['polygon'])).sum()*step*step)
            if a>.08:
                item=dict(featureId=f['id'],buildingPartId=b['id'],overlapAreaSquareMetresApproximate=round(a,3),
                    status='source_review_required_not_auto_clipped')
                if cv2.isContourConvex(np.array(b['polygon'],np.float32)):
                    intersection=clip_against_convex(f['polygon'],b['polygon'])
                    item['exactPlanarIntersectionPolygon']=intersection
                    item['exactPlanarIntersectionAreaSquareMetres']=area(intersection) if len(intersection)>2 else 0
                if b['id']=='library-curved-entrance':
                    item.update(reasonZh='仅约0.11平方米的弧面外角边缘，138秒对应约15×2像素暗地面；小于3像素原点选择/屋顶包络误差，不是室内门槛或穿墙证据。',
                        recommendationZh='保留冲突和像点敏感性供审，不据此挪整馆、不升高道路；不以玻璃门可通行豁免。',
                        sourcePixelRegion138=[288,339.3,303.2,341.2],buildingMoveRecommended=False)
                overlaps.append(item)
    connections=[]
    partners=features+[existing_forecourt,north_feature]
    for ia,a in enumerate(partners):
        ga=set_precision(Polygon(a['polygon'],a.get('holes',[])),precision)
        for b in partners[ia+1:]:
            gb=set_precision(Polygon(b['polygon'],b.get('holes',[])),precision)
            boundary=ga.boundary.intersection(gb.boundary).length;inter=ga.intersection(gb).area
            if boundary>1e-5 or inter>1e-7:
                connections.append(dict(fromId=a['id'],toId=b['id'],sharedBoundaryLengthMetres=boundary,
                    exactOverlapAreaSquareMetres=inter,kind='regularized-shared-boundary-or-junction'))
    checkmask=mask(byid['service-floor-152-holdout']['campusXZ'])
    agreement=float(np.logical_and(checkmask,masks['two-halls-north-service-lane']).sum()/max(checkmask.sum(),1))
    planter_mask=mask(byid['planter-exclusion-152']['campusXZ'])
    planter_overlaps={f['id']:round(float(np.logical_and(masks[f['id']],planter_mask).sum()*step*step),3)for f in features}
    union=np.logical_or.reduce(list(masks.values()))
    # Check connectivity including the separately owned northern lane and
    # existing forecourt.  Boundary-touching interfaces have raster-thickness
    # overlap; that number is not a measured shared area.
    graph={f['id']:set()for f in partners}
    for c in connections:graph[c['fromId']].add(c['toId']);graph[c['toId']].add(c['fromId'])
    reached=set();stack=['boxue-east-service-lane']
    while stack:
        node=stack.pop()
        if node in reached:continue
        reached.add(node);stack.extend(graph[node]-reached)
    if any(f['id']not in reached for f in features):raise ValueError('New access paving has a disconnected component')
    if max(planter_overlaps.values())>.25:raise ValueError('Paving entered source-reserved planter')

    # Overlays show all polygons, not only camera-visible sections, so that
    # raised roofs, tree occlusion, and model conflicts remain inspectable.
    colors=['#fa6a51','#ffd35c','#46d9b4','#59b5ff','#e3a1fb','#e8aa70','#be719e','#cca9b9']
    for seconds in [114,118,138,142,146,152,154,164]:
        im=Image.open(IMAGE_DIR/f'aerial_f{seconds*25:07d}.jpg').convert('RGB');d=ImageDraw.Draw(im)
        for idx,f in enumerate(features):
            color=colors[idx%len(colors)]
            for ring in [f['polygon'],*f.get('holes',[])]:
                uv=project(seconds,ring);d.line([tuple(p) for p in np.vstack([uv,uv[0]])],fill=color,width=3)
            d.text((12,80+idx*18),f'{idx+1} {f["id"]}',fill=color,stroke_width=1,stroke_fill='black')
        for o in obs:
            if o['seconds']==seconds:
                for idx,(x,y) in enumerate(o['pixels']):
                    d.ellipse((x-3,y-3,x+3,y+3),fill='white',outline='black');d.text((x+4,y),str(idx),fill='white',stroke_width=1,stroke_fill='black')
        im.save(OUT/'reprojections'/f'access-{seconds}.jpg',quality=95)
    for seconds in [114,118,146,152,154]:
        im=Image.open(IMAGE_DIR/f'aerial_f{seconds*25:07d}.jpg').convert('RGB');d=ImageDraw.Draw(im)
        for f in features:
            uv=project(seconds,f['polygon']);d.line([tuple(p) for p in np.vstack([uv,uv[0]])],fill='#ffcf53',width=3)
        for b in buildings:
            uv=project(seconds,b['polygon']);d.line([tuple(p) for p in np.vstack([uv,uv[0]])],fill='#ef57a7',width=1)
        d.text((12,80),'yellow: paving Y0 / pink: current building footprints Y0 (occluded lines retained)',fill='white',stroke_width=1,stroke_fill='black')
        im.save(OUT/'reprojections'/f'building-conflict-{seconds}.jpg',quality=95)

    plan=Image.new('RGB',(1160,1250),'#f5f3eb');d=ImageDraw.Draw(plan)
    def pp(p):return [(70+(x+30)*10,50+(z-15)*10) for x,z in p]
    for b in buildings:
        d.polygon(pp(b['polygon']),fill='#d7d8d2',outline='#969d99')
    for idx,f in enumerate(features):
        d.polygon(pp(f['polygon']),fill=colors[idx%len(colors)],outline='#233f35')
        for hole in f.get('holes',[]):d.polygon(pp(hole),fill='#f5f3eb',outline='#233f35')
        c=np.array(f['polygon']).mean(0);d.text(pp([c])[0],str(idx+1),fill='black')
    d.polygon(pp(byid['library-forecourt-138-holdout']['campusXZ']),outline='#6b8134',width=3)
    d.polygon(pp(byid['planter-exclusion-152']['campusXZ']),fill='#a2b98e',outline='#52743e')
    font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',13)
    for idx,f in enumerate(features):d.text((25+(idx%3)*380,1120+(idx//3)*26),f'{idx+1} {f["name"]}',fill='#203b32',font=font)
    d.text((25,25),'N up; x east / z south; ground-plane intersections, scale approximate',fill='#203b32')
    plan.save(OUT/'access-plan.png')

    # Before/after share the same frame and scale. Source outlines remain
    # visible as evidence, while only the right panel is the render model.
    comparison=Image.new('RGB',(1640,1110),'#f5f3eb')
    titlefont=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',22)
    def cp(points):return [(30+(x+5)*10,(z-15)*10)for x,z in points]
    for panel in [0,1]:
        chart=Image.new('RGB',(810,950),'#f5f3eb');cd=ImageDraw.Draw(chart)
        for b in buildings:cd.polygon(cp(b['polygon']),fill='#dddcd5',outline='#a7aaa3')
        cd.polygon(cp(existing_forecourt['polygon']),fill='#d5cdbc',outline='#978d76')
        cd.polygon(cp(byid['planter-exclusion-152']['campusXZ']),fill='#a9bf98',outline='#52743e')
        if panel==0:
            for f in raw_features:cd.line(cp(f['polygon']+[f['polygon'][0]]),fill='#c76e59',width=2)
        else:
            for f in features:
                cd.polygon(cp(f['polygon']),fill='#9ab9bf',outline='#63838b')
                for hole in f.get('holes',[]):cd.polygon(cp(hole),fill='#f5f3eb')
        comparison.paste(chart,(panel*810,80));cd=ImageDraw.Draw(comparison)
        cd.text((panel*810+30,20),'原始可见面与手工控制'if panel==0 else'规整连续道路 · 分区共边',fill='#254436',font=titlefont)
        cd.text((panel*810+30,1050),'北向上；同一坐标和比例；灰：楼体　米灰：原有前场　绿：花坛',fill='#254436',font=font)
    comparison.save(OUT/'regularization-comparison.png')

    result=dict(schemaVersion=1,sourceTransform=tf,coordinateSystem=frame['axes'],sourceModel=MODEL,
        sourceObservations='reference/spatial-layout/two-halls-access-review/source-observations.json',sourceCameras=cameras,
        features=features,rawObservedFeatures=raw_features,regularizedSegments=regularized_segments,regularization=regularization,
        existingFeatureReferences=['library-science-visible-forecourt-paving','boxue-east-service-lane'],
        excludedPavingPolygons=[dict(id='library-entry-planter-reserved',polygon=byid['planter-exclusion-152']['campusXZ'],sourceSections=['planter-exclusion-152'])],
        relationships=connections,
        eastLaneFit=dict(controls=lane_controls,fitBySide={k:v.tolist()for k,v in lane_fit.items()},
            rawIndependentSideFits={k:v.tolist()for k,v in raw_lane_fit.items()},
            observationMeaning='Original visible pavement controls retained; regularized fit uses one shared direction and constant width, not surveyed curb',
            perViewSideFits={o:{side:fit_lane(side,o).tolist()for side in ['west','east']}for o in ['east-side-visible-pavement-114','east-side-visible-pavement-118']},
            stopAtSouthZ=52,continueBehindScience=False,
            noteZh='南段到图书馆北侧服务铺地，关闭卷帘门和图书馆主体阻止继续向南/向东穿越；不生成绕科学馆后方的连接。'),
        unresolved=[dict(id='garage-and-washtrough-turn',reasonZh='300秒两扇卷帘门关闭；303秒绕到红砖楼水槽一侧为真实右转，但该窄巷尚无独立全局相机控制，本轮不生成外接环路。',evidence=['immersive:300','immersive:303','immersive:312.9']),
                    dict(id='science-closed-entry',reasonZh='主片190–200秒只在关闭金属门外看见玻璃屋顶，不是穿过科学馆的连续通道。',evidence=['immersive:190','immersive:195'])],
        buildingCorrectionSuggestions=overlaps,
        reviewMetrics=dict(featureCount=len(features),semanticSegmentCount=len(regularized_segments),rawObservedFeatureCount=len(raw_features),
            areaSquareMetresApproximate={f['id']:round(Polygon(f['polygon'],f.get('holes',[])).area,3)for f in features},
            serviceLane152IndependentFloorCoverage=agreement,groundHeightAssumption=0,groundHeightSensitivityRange=[-.25,.25],
            selfRoundtripMaxPixels=max(o['selfReprojectionErrorPixelsMax']for o in obs),
            overlapRasterStepMetres=step,modelOverlapCount=len(overlaps),
            pavingUnionAreaSquareMetresApproximate=round(rendered.area,3),maxExactRenderOverlapArea=max_overlap,
            reservedPlanterOverlapSquareMetres=planter_overlaps,
            newFeaturesConnectedToNorthernLane=all(f['id']in reached for f in features),
            northernLaneConnectedToExistingForecourt='library-science-visible-forecourt-paving'in reached,
            eastLaneVisibleFitMaxResidualMetresApproximate=max(abs(c['xResidualMetresApproximate'])for c in lane_controls),
            eastLaneRegularizedFitMaxResidualMetresApproximate=max(abs(c['regularizedXResidualMetresApproximate'])for c in lane_controls)),
        supersededGroundFeatureIds=['aerial-coarse-152000-library-front-apron-visible','aerial-coarse-152000-library-side-junction-visible','aerial-coarse-152000-library-service-lane-visible'],
        limitationsZh=['原观测按Y=0求交保留；最终道路按用户要求规整，直段恒宽、边线平行，遮挡段允许合理连续解释，不能称测绘路缘。','原相机、自标定和整体约±15%尺度误差不在像素扰动统计中。','全景46d只用于铺装、树池与通行语义，未把未独立通过的全景位姿当米制控制。','不穿越关闭卷帘门或科学馆金属门，不推测室内互通，不把313秒剪辑跳跃补成连续路线。'])
    dump(OUT/'source-observations.json',dict(sourceModel=MODEL,sourceTransform=tf,observations=obs,sourceCameras=cameras))
    dump(DATA_PATH,result)
    dump(OUT/'building-correction-suggestions.json',dict(sourceModel=MODEL,sourceTransform=tf,suggestions=overlaps,
        policyZh='这是待原帧复核的重叠提示，不是自动位移方案；不得按碰撞检查裁切实际可见路面。'))
    # Ground video and cube faces constrain topology/material semantics only.
    # No panorama pose or an unregistered video camera is silently promoted
    # to a metric ground-plane control.
    qual_dir=OUT/'qualitative';qual_dir.mkdir(exist_ok=True)
    qualitative=[]
    for seconds,note in [(208,'蓝玻璃弧门、台阶、砖地与对面爬山虎楼分离；门前可从侧巷到达。'),
                         (265,'同一弧形入口出门，不能据此推断两馆室内相通。'),
                         (282,'巷内红灰砖地、黄线、两侧低绿篱；远端两扇卷帘门关闭。'),
                         (300,'卷帘门前止点；可见侧向转身，并非穿门。'),
                         (303,'转至红砖楼水槽一侧，窄地面确实存在；本轮无独立世界坐标，不接科学馆后侧。')]:
        source=ROOT/f'reference/spatial-layout/library-science-review/frames/immersive-{seconds:.3f}.jpg'
        if source.exists():
            target=qual_dir/source.name;shutil.copy2(source,target)
            qualitative.append(dict(id=f'immersive:{seconds}',sourceFile=str(source.relative_to(ROOT)),
                image=str(target.relative_to(ROOT)),sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                seconds=seconds,usage='qualitative_topology_only',noteZh=note))
    pano_dir=ROOT/'reference/panorama/cm720-201998c0555be124/scenes/46d527f0fd082167/vr'
    for face,note in [('b','图书馆弧门、爬山虎楼之间是宽砖铺侧巷，原face标签不是东西方位。'),
                      ('l','科学馆门前为车道末端；其侧边抬高砖停车/人行地面与图书馆入口前铺地连续；门关闭。')]:
        source=pano_dir/f'pano_{face}.jpg';target=qual_dir/f'panorama-46d-{face}.jpg';shutil.copy2(source,target)
        qualitative.append(dict(id=f'pano:46d527f0fd082167:{face}',originalFace=face,
            sourceFile=str(source.relative_to(ROOT)),image=str(target.relative_to(ROOT)),
            sourceUrl='http://www.cm720.com/tour/201998c0555be124',sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            usage='qualitative_topology_only_no_accepted_metric_pose',noteZh=note))
    dump(OUT/'qualitative-evidence.json',qualitative)
    dump(OUT/'route-topology.json',dict(coordinateSystem=frame['axes'],relationships=connections,
        northernInterface=dict(existingFeatureId='boxue-east-service-lane',campusXZ=endpoint.tolist(),
            interpretationZh='北端坐标由另一数据集负责；7米屋檐遮挡接口只连接两端，不宣称已观测精确拐弯。'),
        stopPolicy=dict(eastLaneStopsAt='library-north-service-paving',southLimitApproximateZ=52,
            noConnectionBehindScience=True,closedRollupDoorsCrossed=False),
        qualitativeEvidence='qualitative-evidence.json'))
    summary='''# 两馆周边与超越东巷：规整连续路网

用户要求建筑大体方正、道路基本直，允许合理解释遮挡部分。本版将影像约束整理为规整道路，保留全部原始像点和原8块多边形；没有移动楼体或改注册相机。

## 集成数据

`src/data/reconstructed-two-halls-access.json` 的 `features` 是最终渲染分区，`regularizedSegments` 是8个完整语义路段，`rawObservedFeatures` 是原8块观察解释。不要把后二者再次渲染为同高程实体。

服务巷两边共享一个方向、恒宽约5.30米；超越东巷两边共享一个方向、恒宽约2.96米。其余转角分成恒宽直段，只在路口转弯。图书馆弧门外保留平滑三次曲线，正好避开花坛和楼体，不复制像点抖动作为波浪边缘。宽度及遮挡边界仍是影像约束下的建模估计。

8语义路段经精确平面布尔分区后得到9个渲染分区（前场接头有2片，均保留同一regularizedSegmentId）。相邻地面共边，扣除了已有北巷和两馆前场的覆盖，不用抬路或叠放来制造连接。新铺地并集约481.18平方米，花坛与楼体实质重叠为0，分区间最大浮点交集小于0.0000001平方米。当前各分区holes为空，但格式仍保留holes。

## 通行拓扑

北段博学外巷 → z17–24屋檐遮挡短直段 → 114/118秒实见超越东巷 → 图书馆北侧砖铺服务巷 → 花坛外侧转角 → 图书馆弧门前通行地面 → 原有两馆露天前场。含已有前场/北巷时整体连续，没有孤立补丁。

东巷实见控制约x54–58,z24–52，比北段约x52–54稍偏东，因此保留一次合理直段转折；不把视图自标定/透视差每个点描成弯路。114/118的原控制残差和各视图独立拟合仍保留。只到图书馆服务铺地，不绕到科学馆后侧。服务巷东端的两扇卷帘门在原片关闭；303秒水槽旁窄巷虽确实存在，本版不据此补一个未知的环楼路。

超越当前主体东边约x47.5，没有压住上述可见东巷，本轮没有充分道路证据要求整体挪楼。原观察前场接头曾与图书馆弧角有约0.112平方米误差，已作为历史源观测保留；最终平行边前场通路避开该角，未移动图书馆，未把玻璃门当穿墙豁免。

## 原证据与复核

- `source-observations.json`：原始1280×720像点、原图名、相机内外参和SHA、Y0投影及Y±0.25米敏感性，未修改。
- `regularization-comparison.png`：原8块观察与最终规整路网的同尺度对照。
- `access-plan.png`：最终北向上平面与渲染分区。
- `reprojections/access-{114,118,138,142,146,152,154,164}.jpg`：最终路网回投原相机，原像点同时保留；线投在树冠/屋顶上表示地面被遮挡。
- `reprojections/building-conflict-*.jpg`：黄色地面与粉色现有楼体Y0轮廓。
- `qualitative/`、`qualitative-evidence.json`：主片208/265/282/300/303秒及全景46d的b/l原面，只作为铺装、关闭门、连续路线语义，未冒充米制定位。
- `route-topology.json`：分区的精确共边连通与止点；`building-correction-suggestions.json` 为本版楼位冲突，当前为空。

138秒y约350–390蓝白栏杆属于科学馆高处门厅，154/152秒斜蓝边属于超越高屋檐，都不是地面路缘。主片190–200秒没有穿过科学馆关闭金属门，313秒是剪辑跳跃，均未被补成新通道。

运行 `/data/miniconda3/envs/da3/bin/python scripts/reconstruct-two-halls-access.py` 可复现。脚本使用仓库 `.tools/python` 的Shapely做平面布尔，规整模型仅以1微米数值精度消除叠加裂隙，原相机和原像点不取整。集成时替换数据声明的3个旧孤立patch；只渲染features并支持holes，其他两组只作证据/参数。

这是统一地平面、近似米制的规整模型，整体约±15%尺度和局部自标定误差仍存在。自身回投接近零只证明数值反算，不是独立测量精度。
'''
    (OUT/'review-summary.md').write_text(summary)
    dump(OUT/'regularization-validation.json',dict(passed=True,
        rawObservationCount=len(obs),rawObservedFeatureCount=len(raw_features),
        semanticSegmentCount=len(regularized_segments),renderPartitionCount=len(features),
        serviceLaneParallelWidthMetres=service_width,eastLaneParallelWidthMetres=east_width,
        exactRenderOverlapMaximumSquareMetres=max_overlap,
        exactPlanterOverlapSquareMetres=regularization['reservedPlanterOverlapArea'],
        exactExistingForecourtOverlapSquareMetres=regularization['existingForecourtOverlapArea'],
        exactExistingNorthernLaneOverlapSquareMetres=regularization['existingNorthernLaneOverlapArea'],
        buildingConflicts=overlaps,connectedToExistingNorthLaneAndForecourt=True,
        noScienceRearContinuation=True,sourceTransformUnchanged=True,
        sourcePixelsUnchanged=all(o['pixels']==source['pixels']for o,source in zip(obs,OBSERVATIONS)),
        planarOverlayPrecisionMetres=precision))
    (OUT/'regularization-debug.json').unlink(missing_ok=True)
    print(json.dumps(result['reviewMetrics'],ensure_ascii=False))


if __name__=='__main__':main()
