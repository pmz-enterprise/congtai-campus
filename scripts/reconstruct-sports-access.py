#!/usr/bin/env python3
"""Source-constrained sports/fieldside access roads in the true campus frame.

Different registered cameras project their own original pixels. Shade and a
bridge overhead do not split a demonstrated continuous access lane. Ground
openings, roof/bridge surfaces and the raised grandstand are separate evidence.
No building or shared scene file is modified by this script.
"""
import os
os.environ.setdefault('OMP_NUM_THREADS','4')
os.environ.setdefault('OPENBLAS_NUM_THREADS','2')
from pathlib import Path
import json
import hashlib
import numpy as np
import cv2
import pycolmap
from PIL import Image,ImageDraw,ImageFont

ROOT=Path(__file__).resolve().parents[1]
REVIEW=ROOT/'reference/spatial-layout/sports-access-review'


def dump(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def summary(values):
    values=np.asarray(values,float)
    return {'count':len(values),'median':float(np.median(values)),'p95':float(np.percentile(values,95)),
            'maximum':float(values.max())}if len(values)else{'count':0}


def main():
    REVIEW.mkdir(exist_ok=True)
    frame=json.load(open(ROOT/'src/data/reconstructed-frame.json'))
    landmarks=json.load(open(ROOT/'src/data/reconstructed-landmarks.json'))
    frozen_path=REVIEW/'building-access-suggestions.json'
    if frozen_path.exists():
        frozen=json.load(open(frozen_path))
        if frozen.get('sourceTransform')!=frame['transform']['rawToCampus']:
            raise ValueError('Frozen lab measurement belongs to another campus frame')
        # Measuring again must not turn the already adopted correction into
        # its own "original" evidence or erase the recorded former collision.
        if frozen.get('originalPart'):
            i=next(i for i,p in enumerate(landmarks['features'])if p['id']=='fieldside-long-building')
            landmarks['features'][i]=frozen['originalPart']
    tf=frame['transform']['rawToCampus'];scale,R,t=tf['scale'],np.array(tf['rotation']),np.array(tf['translation'])
    rec=pycolmap.Reconstruction(ROOT/frame['sourceModel']);images={i.name:i for i in rec.images.values()}
    cameras=[]
    def ground(seconds,pixels,y=0):
        im=images[f'aerial_f{seconds*25:07d}.jpg'];camera=rec.cameras[im.camera_id]
        centre=scale*(R@im.projection_center())+t
        rays=np.c_[camera.cam_from_img(np.asarray(pixels,float)),np.ones(len(pixels))]@im.cam_from_world().rotation.matrix()@R.T
        d=(y-centre[1])/rays[:,1]
        if np.any(d<=0):raise ValueError('Behind-camera ground intersection')
        return centre+d[:,None]*rays
    def project(seconds,points):
        im=images[f'aerial_f{seconds*25:07d}.jpg'];camera=rec.cameras[im.camera_id]
        raw=(np.asarray(points)-t)@R/scale;cam=im.cam_from_world()*raw
        return camera.img_from_cam(cam),cam[:,2]>0
    # These are visible access-band controls, not an assertion that every pixel
    # lies on a surveyed wall foot. Roof-shadow/gutter boundaries remain uncertain.
    controls=[
      {'id':'lane-north-west','seconds':82,'pixel':[904,519],'role':'visible-west-access-band-edge','uncertaintyPixels':3},
      {'id':'lane-north-east-visible','seconds':82,'pixel':[974,529],'role':'visible-east-paving-edge','uncertaintyPixels':3},
      *[{'id':f'lane-west-90-{n}','seconds':90,'pixel':p,'role':'visible-west-access-band-edge','uncertaintyPixels':4}
         for n,p in enumerate([[450,511],[550,540],[650,566],[750,594],[950,646],[1100,686]])],
    ]
    for control in controls:
        p=ground(control['seconds'],[control['pixel']])[0]
        control.update(sourceImage=f'aerial_f{control["seconds"]*25:07d}.jpg',campusXZ=p[[0,2]].tolist(),
           groundHeightSensitivity={str(h):ground(control['seconds'],[control['pixel']],h)[0,[0,2]].tolist()for h in[-.25,.25]})
    raw_west=np.array([c['campusXZ']for c in controls if c['role']=='visible-west-access-band-edge'])
    raw_west=raw_west[np.argsort(raw_west[:,1])]
    lab=next(p for p in landmarks['features']if p['id']=='fieldside-long-building')
    # Freeze the measured-before rectangle, even after the parent accepts this
    # proposal into its main landmarks generator.
    previous_path=REVIEW/'building-access-suggestions.json'
    if previous_path.exists():
        previous=json.load(open(previous_path))
        if previous.get('originalPart',{}).get('id')==lab['id']:lab=previous['originalPart']
    # Actual multiview facade points, selected before any road/body clipping.
    # The two x modes correspond to the field and campus facades, not the old
    # enlarged east rectangle. Keep the complete candidate table for auditing.
    facade_candidates=[]
    for pid,p in rec.points3D.items():
        point=scale*(R@p.xyz)+t
        unique_views=len({e.image_id for e in p.track.elements})
        if unique_views<4 or p.error>2 or not(-76<point[0]<-57 and -29<point[2]<35 and 1<point[1]<9):continue
        facade_candidates.append({'trackId':int(pid),'campusPoint':point.tolist(),
           'uniqueViews':unique_views,'reprojectionErrorPixels':float(p.error),
           'sourceObservations':[{'image':rec.images[e.image_id].name,
              'pixel':rec.images[e.image_id].points2D[e.point2D_idx].xy.tolist()}for e in p.track.elements]})
    east_wall=[p for p in facade_candidates if -66.2<p['campusPoint'][0]<-64.2]
    west_wall=[p for p in facade_candidates if -74.5<p['campusPoint'][0]<-73.2]
    east_x=np.array([p['campusPoint'][0]for p in east_wall]);west_x=np.array([p['campusPoint'][0]for p in west_wall])
    east_fit=float(np.median(east_x));west_fit=float(np.median(west_x))
    def wall_stats(points):
        ordered=sorted(points,key=lambda p:p['trackId'])
        train=[p for n,p in enumerate(ordered)if n%3!=0];held_points=[p for n,p in enumerate(ordered)if n%3==0]
        train_median=float(np.median([p['campusPoint'][0]for p in train]))
        x=np.array([p['campusPoint'][0]for p in ordered])
        rng=np.random.default_rng(72)
        bootstrap=np.median(rng.choice(x,(600,len(x)),replace=True),axis=1)
        return {'trackCount':len(points),'xMedian':float(np.median(x)),'xP10P90':np.percentile(x,[10,90]).tolist(),
           'bootstrapMedianP025P975':np.percentile(bootstrap,[2.5,97.5]).tolist(),
           'trackSplitTrainCount':len(train),'trackSplitHeldOutCount':len(held_points),'trackSplitTrainMedian':train_median,
           'trackSplitHeldOutAbsoluteResidual':summary([abs(p['campusPoint'][0]-train_median)for p in held_points]),
           'heldOutTrackIds':[p['trackId']for p in held_points],
           'limitationZh':'这是不同真实三维轨迹的留出，不是独立相机标定；共享全局重建系统误差仍存在。'}
    wall_fit={'east':wall_stats(east_wall),'west':wall_stats(west_wall),
       'candidateSelection':{'minimumUniqueViews':4,'maximumReprojectionErrorPixels':2,'campusX':[-76,-57],'campusZ':[-29,35],'campusY':[1,9]},
       'eastModeX':[-66.2,-64.2],'westModeX':[-74.5,-73.2],'candidateCount':len(facade_candidates),
       'selectionReasonZh':'先按墙面真实点的东西双模态取分组，并在82/90/108/110原片复投检查。未以道路不相交或旧体块为筛选条件。',
       'candidateTracks':facade_candidates}
    # User explicitly prefers square buildings/straight roads: regularize the
    # modes to vertical, constant-X walls. Preserve residuals instead of turning
    # self-calibration, shadows and manual errors into a wavy street/facade.
    east_regular=round(east_fit/.05)*.05;west_regular=round(west_fit/.05)*.05
    z_north=float(np.mean(np.array(lab['polygon'])[:2,1]));z_south=float(np.mean(np.array(lab['polygon'])[2:,1]))
    regular_polygon=[[west_regular,z_north],[east_regular,z_north],[east_regular,z_south],[west_regular,z_south]]
    lab_regular={**lab,'polygon':regular_polygon,'height':lab['height'],'baseY':lab.get('baseY',0)}
    road_west=east_regular+.3;road_east=road_west+4.0
    west=np.array([[road_west,raw_west[0,1]],[road_west,raw_west[-1,1]]])
    east=west.copy();east[:,0]=road_east
    lane=np.vstack([west,east[::-1]])
    north_edge=[west[0].tolist(),east[0].tolist()]
    annotations=[
      {'id':'sports-lab-east-continuous-access','name':'场边长楼东侧通行巷','kind':'road','polygon':lane.round(3).tolist(),
       'surfaceY':.065,'materialRole':'carriageway','evidence':['aerial:82','aerial:88','aerial:90','pano:72ce4d318a9a2d8c'],
       'sourceControlIds':[c['id']for c in controls],
       'notesZh':'同一排长楼与低廊之间连续沥青巷。82/90原像点和独立88复核保留；按用户方正/直路要求，以真实墙点x模态和北口可见约4.4m宽度规整成4m平行直带。阴影/测量散差不做波浪路缘，树遮/桥下由全景连续性解释；须同时收回旧错误楼体东界。',
       'reliability':'多源证明连续通行，位置依注册相机与可见地面控制；阴影/檐遮边界和近地平面含估计',
       'widthEstimate':4.0,'widthPolicyZh':'北口实露宽约4.4m，结合全景车辆/步行带取4m方正规整街带；隐藏路缘不是精测。',
       'requiresBuildingReview':True},
    ]
    source_polygons=[
      {'id':'sports-fieldside-visible-paving-strip','name':'场边长楼临跑道步行带','kind':'walkway','seconds':108,
       'sourcePixels':[[20,359],[250,362],[490,365],[700,361],[950,359],[1120,356],
                       [1120,370],[950,372],[700,375],[490,377],[250,374],[20,372]],
       'materialRole':'sidewalk','evidence':['aerial:108','aerial:110','pano:05f1d996e63ae5bc','pano:46dc8f20348b6ac3'],
       'notesZh':'只取外墙/看台前与红跑道之间实际可见的浅色砖步行内带；未把看台上层平台投Y0，也未把整个跑道当车路。',
       'reliability':'108秒可见近地铺装，110秒与足球场全景同一外墙脚位置复核；局部台阶/地面高差仍含估计'},
      {'id':'sports-north-gate-visible-approach','name':'操场北端围网入口可见前场','kind':'road','seconds':82,
       'sourcePixels':[[835,284],[869,270],[887,284],[877,312],[859,354],[825,355],[818,339]],
       'materialRole':'carriageway','evidence':['aerial:82','aerial:80','immersive:535','immersive:540','immersive:550'],
       'notesZh':'北端围网入口旁实露硬地，535–560秒地面路线证明这个北端入口；它不是46dc全景的穿楼通道。旧82同片控制保留并替换，不重复叠面。',
       'reliability':'可见地面片段；连向餐厅岔口的树遮段由独立路网负责，不强补此处完整边界'},
    ]
    features=[*annotations]
    for a in source_polygons:
        p=ground(a['seconds'],a['sourcePixels'])
        features.append({**a,'sourceImage':f'aerial_f{a["seconds"]*25:07d}.jpg','polygon':p[:,[0,2]].round(3).tolist(),
           'surfaceY':.07,'groundY':0,'groundHeightSensitivity':{str(h):ground(a['seconds'],a['sourcePixels'],h)[:,[0,2]].round(3).tolist()for h in[-.25,.25]}})
    # Direct user correction fixes the relative bay, not every hidden wall.
    user_anchor={'id':'user:2026-10-27:lab-passage-south-of-grandstand','source':'user-text',
       'confirmedOn':'2026-10-27','quoteZh':'通道其实是在看台的南侧',
       'scopeZh':'确认看台南邻的穿楼通道；不把看台中央大口当通洞，门宽/净高仍需影像估计。'}
    lab_xy=np.array(lab_regular['polygon'],float)
    door_pixels=[[698,353],[740,353]]
    observed_door=ground(108,door_pixels)[:,[0,2]]
    axis=lab_xy[2]-lab_xy[1];axis_length=np.linalg.norm(axis);unit=axis/axis_length
    fractions=((observed_door-lab_xy[1])@unit)/axis_length
    f0,f1=float(fractions.min()),float(fractions.max())
    opening_polygon=np.array([lab_xy[0]+(lab_xy[3]-lab_xy[0])*f0,lab_xy[1]+axis*f0,
       lab_xy[1]+axis*f1,lab_xy[0]+(lab_xy[3]-lab_xy[0])*f1])
    # The south continuation is explicitly inferred from the same lane and the
    # panorama on both sides of the confirmed passage, not unobserved kerb data.
    continuation_north=float(west[-1,1]);continuation_south=float(observed_door[:,1].max()+1)
    continuation_x=float(west[-1,0])
    features.append({'id':'sports-lab-east-passage-approach','name':'场边东巷至看台南侧通道的连接','kind':'road',
       'polygon':[[continuation_x,continuation_north],[road_east,continuation_north],
                  [road_east,continuation_south],[continuation_x,continuation_south]],
       'surfaceY':.065,'materialRole':'carriageway','evidence':['aerial:90','pano:72ce4d318a9a2d8c','pano:46dc8f20348b6ac3',user_anchor['id']],
       'notesZh':'从实见窄巷端点直线延到用户确认的看台南邻穿楼通道，树/屋檐遮挡下连续路面由两侧全景和同一lab墙证明；与北段共享4m平行边，属于明确解释段，不称全段路缘实测。',
       'reliability':'连续通行关系明确，遮挡段边界含估计','geometryPolicy':'source-constrained-occluded-continuation',
       'requiresBuildingReview':True})
    paving_inner=np.array(next(p for p in features if p['id']=='sports-fieldside-visible-paving-strip')['polygon'][:6])
    paving_inner=paving_inner[np.argsort(paving_inner[:,1])]
    door_z0,door_z1=opening_polygon[:,1].min(),opening_polygon[:,1].max()
    west_join=np.interp([door_z0,door_z1],paving_inner[:,1],paving_inner[:,0])
    joined_floor=[[west_join[0],door_z0],[road_west,door_z0],[road_west,door_z1],[west_join[1],door_z1]]
    features.append({'id':'sports-lab-south-grandstand-through-floor','name':'看台南侧穿楼通道地坪','kind':'walkway',
       'polygon':np.round(joined_floor,3).tolist(),'surfaceY':.075,'materialRole':'sidewalk',
       'evidence':['aerial:108','pano:46dc8f20348b6ac3',user_anchor['id']],
       'notesZh':'用户确认在看台南侧；108秒只以南邻窄带估计平面门宽，砖地净空由全景直接看到。地坪两端补到场侧步行带内边和东侧直路边，约0.5m/0.3m肩带为解释性连接，洞口仍仅限楼体内的窄条。必须与lab显式底层opening共同集成，不能只把铺地画入实墙。',
       'openingWithinBuildingPolygon':opening_polygon.round(3).tolist(),
       'approachShouldersAreEstimated':True,
       'reliability':'用户定位同馆分节与影像宽度估计；通洞存在为高可信，精确截面含估计',
       'requiresOpening':'lab-ground-through-passage'})
    # Confirmed continuous north route wraps the male dormitory west/south;
    # this L connector is an explicit interpretation between measured patches.
    features.append({'id':'sports-north-gate-male-dorm-west-connector','name':'男宿西南角至北操场门的短街','kind':'road',
       'polygon':[[-74.8,-47.0],[-71.0,-47.0],[-71.0,-38.8],[-63.7,-38.8],[-63.7,-35.2],[-74.8,-35.2]],
       'surfaceY':.065,'materialRole':'carriageway',
       'evidence':['aerial:82','immersive:535','immersive:540','immersive:565','pano:bc4fb12b3d87ba04','route:continuous-main-450-535'],
       'notesZh':'保留82秒原入口硬地不挪；连续地面走镜证明同一路线绕男宿西端再转其南侧。L形仅为两可见端之间树/楼檐遮挡处的保守街带，路缘非逐点实测，不穿宿舍。',
       'reliability':'连续路线多源确认，局部路缘为解释性估计','geometryPolicy':'explicit-L-connection-between-visible-route-anchors'})
    # The later 108/110 side view exposes the actual ground between Shiben and
    # the metal hall, including pedestrians. This is not a roof intersection.
    cross_pixels110=[[612,80],[670,80],[680,130],[691,180],[698,235],[618,235],[622,180],[619,130]]
    cross_pixels108=[[615,80],[672,80],[686,130],[619,130]]
    cross_observations=[]
    for seconds,pixels,role in[(110,cross_pixels110,'primary-visible-ground-band'),(108,cross_pixels108,'independent-view-envelope-check')]:
        p=ground(seconds,pixels)
        cross_observations.append({'seconds':seconds,'sourceImage':f'aerial_f{seconds*25:07d}.jpg',
            'sourcePixels':pixels,'campusXZ':p[:,[0,2]].tolist(),'role':role,
            'noteZh':'师本南侧与蓝顶厅北侧之间真实露天地面，110可见行人；不将厅屋面或红雨檐投Y0。',
            'groundHeightSensitivity':{str(h):ground(seconds,pixels,h)[:,[0,2]].round(3).tolist()for h in[-.25,.25]}})
    features.append({'id':'sports-shiben-south-main-axis-crossroad','name':'师本南侧至蓝顶厅北侧横路','kind':'road',
        'polygon':[[road_east,49.0],[-7.0,49.0],[-7.0,53.0],[road_east,53.0]],
        'surfaceY':.065,'materialRole':'carriageway','widthEstimate':4.0,
        'evidence':['aerial:108','aerial:110','aerial:114','pano:46dc8f20348b6ac3'],
        'sourceObservations':cross_observations,
        'notesZh':'108/110侧视可见师本南侧与蓝顶厅北侧之间的灰色/粉色硬地及行人；源地面带投地Z约46..55，X约+1..-41。取Z49..53的4m直通行内带接主轴；西端约20m被lab屋面/檐遮，按同一街带与用户直路/合理补全授权延到lab东巷。保留师本和大厅两侧余地，不把15m楼间空隙全铺满。',
        'reliability':'东西连通方向及露天地面多视图明确；宽度和西端遮挡延拓含解释',
        'geometryPolicy':'straight-4m-inner-access-band-with-explicit-west-occlusion-completion',
        'mainAxisInterfaceZh':'横路止于主轴西车道边附近X=-7；集成时主轴西侧路缘在Z49..53留支路口。'})
    features.append({'id':'sports-lab-east-south-continuation','name':'看台南侧通道以南的场边东巷','kind':'road',
        'polygon':[[road_west,continuation_south],[road_east,continuation_south],[road_east,z_south],[road_west,z_south]],
        'surfaceY':.065,'materialRole':'carriageway','widthEstimate':4.0,
        'evidence':['aerial:108','aerial:110','aerial:114','aerial:118','pano:46dc8f20348b6ac3'],
        'notesZh':'蓝顶厅西侧红雨檐/入口与场边长楼之间保留约7m以上楼间隙，108/110可见两侧相对立面，穿楼全景可见出口外沥青与对侧门厅。沿已建立的同墙平行直巷从Z57.262延到lab南端88.554；屋檐遮住部分路面，不凭遮挡截断连续通行。南端以后路线未在本段继续猜。',
        'reliability':'同墙通行及门前关系有影像支持，南半段路缘主要为合理直线补全',
        'geometryPolicy':'same-wall-same-width-occluded-south-continuation',
        'notSurveyedKerbs':True})
    hall=next(p for p in landmarks['features']if p['id']=='north-metal-hall')
    hall_poly=np.array(hall['polygon'],float)
    hall_west=hall_poly[np.argsort(hall_poly[:,0])[:2]];hall_west=hall_west[np.argsort(hall_west[:,1])]
    door_front_z=[70.0,76.0]
    door_front_x=np.interp(door_front_z,hall_west[:,1],hall_west[:,0])
    features.append({'id':'sports-north-metal-hall-west-entrance-approach','name':'蓝顶大厅西侧门前短接','kind':'walkway',
        'polygon':np.round([[road_east,door_front_z[0]],[door_front_x[0],door_front_z[0]],
                    [door_front_x[1],door_front_z[1]],[road_east,door_front_z[1]]],3).tolist(),
        'surfaceY':.07,'materialRole':'sidewalk',
        'evidence':['aerial:108','aerial:110','aerial:114','pano:46dc8f20348b6ac3:b','pano:46dc8f20348b6ac3:l'],
        'notesZh':'蓝顶厅西向红雨檐和入口在108/110清楚可见，穿楼全景出口对面也见白瓷砖门厅及沥青。此处只把东巷接到大厅西墙，不穿大厅。取雨檐中段Z70..76的6m门前平台为保守解释，不称门口中心已精密定位。大厅墙侧依现有真实足迹边线收口。',
        'reliability':'入口方向与门前铺地明确；短接纵向范围含估计',
        'geometryPolicy':'estimated-short-entrance-landing-outside-hall-only',
        'relatedBuildingPartId':'north-metal-hall','sourceDoorCanopyPixels110':[[740,229],[1008,229],[1015,259],[739,259]],
        'canopyIsElevatedNotGround':True})
    # Entirely independent visible wall/access line from the 88 s registered view.
    held_pixels=[[478,382],[565,407],[650,428],[733,448],[910,486],[1033,513]]
    held_world=ground(88,held_pixels)
    held=[]
    source_west=raw_west.copy()
    for pixel,p in zip(held_pixels,held_world):
        prediction=road_west
        # Distance in x at observed z avoids false identities along repeated bays.
        held.append({'sourceImage':'aerial_f0002200.jpg','sourcePixel':pixel,'campusXZ':p[[0,2]].tolist(),
           'notUsedInFit':True,'normalResidualMetres':float(abs(p[0]-prediction)),
           'rawUnregularizedControlsResidualMetres':float(abs(p[0]-np.interp(p[2],source_west[:,1],source_west[:,0]))),
           'noteZh':'直路边与人工阴影/墙脚控制的差保留，未调像点凑线。'})
    rng=np.random.default_rng(42);sensitivity=[]
    for c in controls:
        px=np.array(c['pixel'])+rng.uniform(-c['uncertaintyPixels'],c['uncertaintyPixels'],(350,2))
        p=ground(c['seconds'],px)
        sensitivity.append({'controlId':c['id'],'pixelsUniformPlusMinus':c['uncertaintyPixels'],'trials':350,
            'campusXZP025MedianP975':np.percentile(p[:,[0,2]],[2.5,50,97.5],axis=0).tolist()})
    lab_poly=np.array(lab['polygon'],np.float32)
    # Quantify conflicts instead of clipping confirmed road to the old prism.
    conflicts=[]
    for feature in features:
        p=np.array(feature['polygon'],np.float32);samples=[]
        for x in np.linspace(p[:,0].min(),p[:,0].max(),120):
            for z in np.linspace(p[:,1].min(),p[:,1].max(),120):
                if cv2.pointPolygonTest(p,(float(x),float(z)),False)>=0:samples.append([x,z])
        samples=np.array(samples);inside=np.array([cv2.pointPolygonTest(lab_poly,tuple(map(float,p)),False)>0 for p in samples])
        area=float(cv2.contourArea(p));conflicts.append({'featureId':feature['id'],'sampleCount':len(samples),
            'samplesWithinOldLab':int(inside.sum()),'approximateOverlappedAreaSquareMetres':float(area*inside.mean()),
            'overlapPointsBoundsXZ':[samples[inside].min(0).tolist(),samples[inside].max(0).tolist()]if inside.any()else None})
    # Actual upper facade tracks give an independent warning about the coarse
    # rectangle. They are not silently promoted to unseen full-ground corners.
    im=images['aerial_f0002250.jpg'];roi=np.array([[455,437],[805,524],[806,579],[455,493]],np.float32)
    wall_points=[]
    for observation in im.points2D:
        if not observation.has_point3D()or cv2.pointPolygonTest(roi,tuple(observation.xy),False)<0:continue
        p=rec.points3D[observation.point3D_id]
        if p.track.length()<3 or p.error>1.2:continue
        wall_points.append({'trackId':int(observation.point3D_id),'pixel':observation.xy.tolist(),
            'campusPoint':(scale*(R@p.xyz)+t).tolist(),'trackLength':p.track.length(),'errorPixels':float(p.error)})
    # Opening position cannot be fixed from the raised-stage aerial aperture.
    opening={
       'id':'lab-ground-through-passage','status':'user-confirmed-south-neighbour-of-grandstand-with-estimated-section',
       'evidence':['pano:46dc8f20348b6ac3:f','pano:46dc8f20348b6ac3:r','pano:46dc8f20348b6ac3:b','pano:46dc8f20348b6ac3:l'],
       'existenceConfidence':'high-direct-opposite-openings-same-floor',
       'factZh':'同一砖地通洞一端开向跑道，一端开向校内沥青巷，有双铁门、白横梁及粉色圆柱，确实需底层开通。',
       'worldLocationBasis':'user-relative-bay-plus-registered108-ground-rays',
       'exactWorldPositionKnown':False,'worldPolygon':opening_polygon.round(3).tolist(),'worldCenterXZ':opening_polygon.mean(0).tolist(),
       'fieldsideGroundDoorPixels':door_pixels,'fieldsideGroundDoorXZ':observed_door.tolist(),
       'sourceImage':'aerial_f0002700.jpg','applyByDefault':False,
       'widthEstimateMetres':[3.0,4.2],'measuredCandidateWidthMetres':float((f1-f0)*axis_length),
       'clearHeightEstimateMetres':[2.6,3.6],
       'dimensionEvidenceZh':'用户确认看台南邻；108秒南邻窄带约3.46m平面宽度为保守读点估计，非中央13m看台。净高仅全景人像/门扇/砖格比例估计，尚无可靠全景外参。',
       'suggestedClearHeightMetres':3.0,'widthAndHeightAreEstimates':True,
       'parametricOpeningPolicy':{'partId':'fieldside-long-building','axisEdge':[1,2],'axisEdgeIndex':1,
           'fractionRange':[f0,f1],'clearHeight':3.0,'clearHeightEstimate':3.0,
           'assemblyZh':'沿修正后长轴fraction切出两侧底层体块与洞口上方实体；修正后的屋面、上层、外轮廓和part语义保持。不得把长楼整排抬高。'},
       'notTheSameAs':['immersive:535-560:north-fence-gate','aerial:108:raised-grandstand-aperture'],
       'questionImage':'reference/spatial-layout/sports-access-review/passage-location-question.jpg',
       'userEvidence':user_anchor,
       'reasonZh':'用户明确“通道其实是在看台的南侧”。据此取南邻窄带，保留原上层/屋面与两侧底层；不以中央看台大口整跨掏空。'}
    bridge={'id':'lab-east-lane-low-bridge','status':'observed-overhead-connection-endpoints-unmeasured',
        'sourceImage':'aerial_f0002250.jpg','sourcePixels':[[542,586],[653,617],[651,645],[540,612]],
        'evidence':['aerial:88','aerial:90','pano:72ce4d318a9a2d8c:r'],
        'surface':'elevated-bridge-not-ground','projectToGround':False,
        'factZh':'白石栏杆低桥廊/相邻弧梯在巷道上方，桥下可见空隙/车辆；保留为独立上跨事实，地面道路并不因此切断。',
        'endpointStatus':'which-building-ends-pending-user-or-independent-source-check',
        'heightRangeEstimateMetres':[3.0,7.5],'heightIsMeasured':False}
    revised_part={**lab_regular,'polygon':np.round(regular_polygon,3).tolist(),
       'openings':[{'id':opening['id'],'axisEdgeIndex':1,'fractionRange':[f0,f1],'clearHeight':3.0}],
       'reliability':'多视图墙点支持北/中段实际宽度；南端沿同楼正交延拓；穿楼通洞用户定位、截面估计',
       'notesZh':'按真实立面轨迹收回旧错误东界，保持南北端点、屋面高度和四层名义层数；东西墙方正规整为平行直墙。南段超出墙点范围部分为用户允许的同楼解释性延拓。看台南侧仅窄带底层开洞，上层和屋面保留。'}
    proposed_poly=np.array(regular_polygon,np.float32)
    after_conflicts=[]
    for feature in features:
        p=np.array(feature['polygon'],np.float32);sample=[]
        for x in np.linspace(p[:,0].min(),p[:,0].max(),100):
            for z in np.linspace(p[:,1].min(),p[:,1].max(),100):
                if cv2.pointPolygonTest(p,(float(x),float(z)),False)>=0:sample.append((float(x),float(z)))
        inside=np.array([cv2.pointPolygonTest(proposed_poly,q,False)>0 for q in sample])
        expected=feature.get('requiresOpening')==opening['id']
        after_conflicts.append({'featureId':feature['id'],'sampleCount':len(sample),'samplesWithinProposedLab':int(inside.sum()),
           'expectedInsideExplicitOpening':expected,'unexplainedConflict':bool(inside.any()and not expected),
           'approximateOverlappedAreaSquareMetres':float(cv2.contourArea(p)*inside.mean())})
    suggestion={
       'schemaVersion':1,'entityId':'lab','sourceTransform':tf,'originalPart':lab,
       'status':'review-required-no-shared-building-edited',
       'revisedPart':revised_part,'proposedPolygon':revised_part['polygon'],
       'beforeWidthMetres':float(np.linalg.norm(np.array(lab['polygon'])[1]-np.array(lab['polygon'])[0])),
       'afterWidthMetres':float(east_regular-west_regular),'wallFit':wall_fit,
       'roadConflicts':conflicts,'proposedBodyConflicts':after_conflicts,'wallROIPixels':roi.tolist(),'wallTracks':wall_points,
       'visibleAccessWestEdgeControlsXZ':source_west.tolist(),
       'suggestedLocalGroundBodyConstraint':{'measuredWallSupportZRange':[-29,35],
          'rawVisibleAccessWestControlsXZ':source_west.tolist(),'constantEastWallX':east_regular,'constantWestWallX':west_regular,
          'roadParallelEdgesX':[road_west,road_east],
          'policyZh':'旧矩形将东界扩到x约-62.6，与真实东墙模态-65.23偏差约2.5m，侵占已证实的路。采用垂直常量X墙，南北端位置及屋高不变；按用户方正/直路约束沿同一楼延拓至南端，保留实测支持范围。道路不向东剪挪以躲旧体块。',
          'roofPolicyZh':'当前白模没有独立檐口，建议屋面随同一规整楼体取8.6m宽，不把旧人工包络当真屋顶；未来若确证悬檐可再独立加薄檐。',
          'southernExtrapolationZRange':[35,z_south],'southIsDirectlyMeasured':False,
          'userSquareBuildingPrior':True,'allOtherBuildingsUnchanged':True},
       'requiredOpenings':[opening],'overheadConnections':[bridge],
       'limitationsZh':['不把上层屋面/桥顶/看台平台误投Y0。',
           '全校尺度约±15%，局部地面高差±0.25m和阴影人工点误差另存；此建议不是全楼测绘。',
           '不得把道路与原lab体块相交当作真实穿墙；道路交给root先修相关体量/开口后集成。']}
    dump(REVIEW/'building-access-suggestions.json',suggestion)
    dump(REVIEW/'wall-fit.json',wall_fit)
    observations={'schemaVersion':1,'sourceModel':frame['sourceModel'],'sourceImageSize':[1280,720],
       'controls':controls,'surfacePolygons':source_polygons,'heldOut88Controls':held,'elevatedBridge':bridge,
       'shibenSouthCrossroadGroundObservations':cross_observations,
       'rawAccessWestControlsXZ':raw_west.tolist(),'regularizedRoadEdgesX':[road_west,road_east],
       'regularizationZh':'保留全部源像点；以独立墙点及用户方正/直路约束生成平行直边，不把阴影读点偏差拟合为真实曲折墙。',
       'panoramaIdentities':['05f1d996e63ae5bc','46dc8f20348b6ac3','72ce4d318a9a2d8c'],
       'groundVideoRoute':'immersive535/540/550/560 is the north fence entrance, not the panorama through-building passage'}
    dump(REVIEW/'observations.json',observations)
    for sec in [80,82,88,90,100,108,110,114,118,146]:
        name=f'aerial_f{sec*25:07d}.jpg';im=images[name];cam=rec.cameras[im.camera_id]
        cameras.append({'image':name,'seconds':sec,'cameraModel':cam.model_name,'cameraParams':cam.params.tolist(),
          'rawCamFromWorld':im.cam_from_world().matrix().tolist(),'campusCameraCenter':(scale*(R@im.projection_center())+t).tolist(),
          'imageSha256':hashlib.sha256((ROOT/'artifacts/group-sfm/aerial-campus-coarse/images'/name).read_bytes()).hexdigest()})
        board=Image.open(ROOT/'artifacts/group-sfm/aerial-campus-coarse/images'/name).convert('RGB');draw=ImageDraw.Draw(board)
        for feature in features:
            p=np.array(feature['polygon']);xyz=np.c_[p[:,0],np.zeros(len(p)),p[:,1]];uv,positive=project(sec,xyz)
            if not positive.all()or not np.isfinite(uv).all():continue
            if np.max(np.abs(uv))>6000:continue
            draw.line([tuple(p)for p in uv]+[tuple(uv[0])],fill='#58eeb1'if feature['kind']=='road'else'#ffd274',width=3)
        # Existing lab footprint is an orange reference, never a clipping mask.
        p=np.array(lab['polygon']);xyz=np.c_[p[:,0],np.zeros(len(p)),p[:,1]];uv,positive=project(sec,xyz)
        if positive.all()and np.max(np.abs(uv))<6000:draw.line([tuple(p)for p in uv]+[tuple(uv[0])],fill='#ff9470',width=2)
        p=np.array(regular_polygon);uv,positive=project(sec,np.c_[p[:,0],np.zeros(len(p)),p[:,1]])
        if positive.all()and np.max(np.abs(uv))<6000:draw.line([tuple(p)for p in uv]+[tuple(uv[0])],fill='#78b8ff',width=3)
        font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',18)
        draw.rectangle((0,0,1280,31),fill='#17362a');draw.text((10,2),f'{sec}秒：绿=直路；黄=步行带；橙=旧包络；蓝=修正后墙脚（非屋顶线）',font=font,fill='white')
        board.save(REVIEW/f'reprojection-{sec}.jpg',quality=96)
        if sec in[82,90,108,110]:
            board=Image.open(ROOT/'artifacts/group-sfm/aerial-campus-coarse/images'/name).convert('RGB');draw=ImageDraw.Draw(board)
            for selected,colour in[(east_wall,'#38ffff'),(west_wall,'#ff75d2')]:
                for point in selected:
                    matches=[q for q in point['sourceObservations']if q['image']==name]
                    for q in matches:
                        x,y=q['pixel'];draw.ellipse((x-3,y-3,x+3,y+3),fill=colour)
            draw.rectangle((0,0,1280,31),fill='#182635');draw.text((10,2),f'{sec}秒真实多视图墙点：青=东墙；粉=场侧西墙；每点≥4视图，保留完整点号与像点',font=font,fill='white')
            if sec==108:
                draw.line(door_pixels,fill='#ffdd44',width=7);draw.text((700,382),'看台南邻窄通道（用户确认；宽度估计）',font=font,fill='#ffdd44')
            board.save(REVIEW/f'wall-fit-check-{sec}.jpg',quality=96)
    source_camera_data={'model':frame['sourceModel'],'cameras':cameras}
    dump(REVIEW/'source-cameras.json',source_camera_data)
    validation={'independentSourceImage':'aerial_f0002200.jpg','heldOutGroundEdgeNormalResidualMetres':summary([p['normalResidualMetres']for p in held]),
       'heldOutControls':held,'pixelAndGroundHeightSensitivity':sensitivity,'oldLabConflicts':conflicts,
       'heldOutRawUnregularizedControlsResidualMetres':summary([p['rawUnregularizedControlsResidualMetres']for p in held]),
       'wallFitSummary':{k:v for k,v in wall_fit.items()if k!='candidateTracks'},'proposedBodyConflicts':after_conflicts,
       'throughPassageRelativeBayUserConfirmed':True,'exactDoorSectionEstimated':True,'oldLabNotMoved':True,'bridgeNotProjectedToGround':True}
    dump(REVIEW/'validation.json',validation)
    data={'schemaVersion':1,'sourceTransform':tf,'coordinateSystem':frame['axes'],'sourceModel':frame['sourceModel'],
       'sourceObservations':'reference/spatial-layout/sports-access-review/observations.json',
       'sourceCameras':'reference/spatial-layout/sports-access-review/source-cameras.json','features':features,
       'connectionEndpoints':{'labEastLaneNorth':{'worldXZ':north_edge,'status':'visible82-mouth','connectTo':'male-dorm-south-crossroad',
           'notesZh':'与北侧横路间约1–2m檐/树遮路口由root合并解释，不挪原控制去凑边。'},
           'labEastLaneSouth':{'worldXZ':[[road_west,z_south],[road_east,z_south]],'status':'source-constrained-straight-continuation-to-lab-south-end'},
           'labEastLaneSouthGrandstandPassage':{'worldXZ':[[road_west,continuation_south],[road_east,continuation_south]],'status':'previous-occluded-segment-now-continues-further-south'},
           'labEastLaneVisibleSouth':{'worldXZ':[west[-1].tolist(),east[-1].tolist()],'status':'visible90-control-end-before-occluded-continuation'}},
       'supersededGroundFeatureIds':['aerial-coarse-082000-fieldside-lane-sunlit-patch','aerial-coarse-082000-fieldside-lane-shadow-patch'],
       'buildingSuggestions':'reference/spatial-layout/sports-access-review/building-access-suggestions.json',
       'requiredOpenings':[opening],'userEvidence':[user_anchor],
       'unresolved':[bridge,{'id':'lab-passage-exact-section','reasonZh':'通洞与看台南邻位置已用户确认；3.46m宽、3m净高为影像比例/射线窄带估计，尚无可靠全景外参精测。'}],
       'limitationsZh':['只负责操场/场边巷道，不重画主轴、宿舍南路、两馆前场或博学外侧巷。',
           '长巷连续性由多源原片/全景证明，保守通行内带经过遮挡连接，不强补整庭园/道路路缘。',
           '旧lab整体矩形侵占实见路，建议随本数据同时采用墙脚修正和看台南邻窄带开洞；不能按看台大黑口全跨开洞。',
           '整体尺度约±15%，地面平面与人工读点误差保留敏感性，不属于测绘。']}
    dump(ROOT/'src/data/reconstructed-sports-access.json',data)
    print(json.dumps({'features':len(features),'northEndpoint':north_edge,'heldOut':validation['heldOutGroundEdgeNormalResidualMetres'],'conflicts':conflicts},ensure_ascii=False))


if __name__=='__main__':main()
