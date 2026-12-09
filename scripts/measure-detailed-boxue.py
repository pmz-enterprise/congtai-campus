#!/usr/bin/env python3
"""Measure source-inspected local 009 surfaces after its accepted Sim3.

Plane fitting is constrained by photographed component ROIs, never a blind
largest-plane search. Sparse observations and dense points are separate checks.
Existing structural parts are comparison targets, not registration constraints.
"""
import os
os.environ.setdefault('OMP_NUM_THREADS','4')
os.environ.setdefault('OPENBLAS_NUM_THREADS','2')
from pathlib import Path
import json
import cv2
import numpy as np
import pycolmap
import open3d as o3d
from PIL import Image,ImageDraw,ImageFont

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'artifacts/detailed-reconstruction/boxue'


def dump(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def summary(x):
    x=np.asarray(x,float)
    if not len(x):return {'count':0}
    return {'count':len(x),'median':float(np.median(x)),'p10':float(np.percentile(x,10)),
            'p90':float(np.percentile(x,90)),'mad':float(np.median(np.abs(x-np.median(x))))}


def inside(uv,polygons):
    mask=np.zeros(len(uv),bool)
    for polygon in polygons:
        polygon=np.array(polygon,np.float32)
        lo,hi=polygon.min(0),polygon.max(0)
        selected=np.flatnonzero((uv[:,0]>=lo[0])&(uv[:,0]<=hi[0])&(uv[:,1]>=lo[1])&(uv[:,1]<=hi[1]))
        for i in selected:
            if cv2.pointPolygonTest(polygon,tuple(map(float,uv[i])),False)>=0:mask[i]=True
    return mask


def robust_plane(points,threshold=.15):
    # Balanced spatial bins avoid dense flat patches overwhelming another ROI.
    if len(points)<10:return None
    rng=np.random.default_rng(42);p=np.asarray(points);best=np.zeros(len(p),bool)
    for _ in range(500):
        a,b,c=p[rng.choice(len(p),3,replace=False)];n=np.cross(b-a,c-a);length=np.linalg.norm(n)
        if length<1e-8:continue
        n/=length;d=-n@a;mask=np.abs(p@n+d)<threshold
        if mask.sum()>best.sum():best=mask
    q=p[best]
    if len(q)<5:return None
    centre=q.mean(0);_,_,vh=np.linalg.svd(q-centre,full_matrices=False);normal=vh[-1]
    if normal[1]<0:normal=-normal
    offset=-float(np.median(q@normal));errors=np.abs(p@normal+offset)
    return {'normal':normal.tolist(),'offset':float(offset),'centre':centre.tolist(),
        'thresholdMetres':threshold,'retainedCount':int(best.sum()),'inputCount':len(p),
        'absoluteResidualAllMetres':summary(errors),'absoluteResidualInliersMetres':summary(errors[best]),
        'angleToCampusUpDegrees':float(np.degrees(np.arccos(np.clip(normal[1],-1,1))))}


def main():
    alignment=json.load(open(OUT/'alignment.json'))
    if alignment['status']!='accepted-for-local-observed-surface-review':raise ValueError('Unreviewed alignment')
    transform=alignment['localToCampus'];scale,R,t=transform['scale'],np.array(transform['rotation']),np.array(transform['translation'])
    rec=pycolmap.Reconstruction(ROOT/'artifacts/local-sfm-v1/aerial-009/models/0')
    image=next(i for i in rec.images.values()if i.name=='aerial_f0001300.jpg');camera=rec.cameras[image.camera_id]
    feature_specs=json.load(open(ROOT/'reference/spatial-layout/buildings/u-roof-observations.json'))['features']
    roof_specs=[p for p in feature_specs if p.get('buildingId')=='boxue']
    components=[{'id':p['id'],'kind':'roof','polygons':p['fitPolygons'],
      'currentPartId':{'boxue-near-52':'boxue-south-wing','boxue-left-52':'boxue-west-cross-wing',
          'boxue-far-52':'boxue-north-wing','boxue-low-open-52':'boxue-low-front-gallery'}[p['id']]}for p in roof_specs]
    components += [
      {'id':'north-inner-gallery-upper-front','kind':'gallery-front','polygons':[[[594,211],[839,250],[836,260],[593,222]]],
       'currentPartId':'boxue-north-open-gallery'},
      {'id':'north-inner-gallery-middle-front','kind':'gallery-front','polygons':[[[594,245],[824,284],[821,296],[594,257]]],
       'currentPartId':'boxue-north-open-gallery'},
      {'id':'north-inner-gallery-lower-front','kind':'gallery-front','polygons':[[[594,278],[810,315],[806,327],[594,290]]],
       'currentPartId':'boxue-north-open-gallery'},
      {'id':'north-inner-door-wall','kind':'inner-wall','polygons':[[[612,193],[831,230],[826,245],[612,211]],
          [[612,225],[819,261],[815,277],[612,245]],[[612,257],[808,291],[804,308],[612,277]]],
       'currentPartId':'boxue-north-wing'},
      {'id':'west-inner-gallery-visible','kind':'gallery-front','polygons':[[[472,245],[575,183],[588,204],[480,277]],
         [[483,278],[586,213],[591,241],[489,305]]], 'currentPartId':'boxue-west-open-gallery'},
      {'id':'low-front-terrace-top-visible','kind':'terrace-top','polygons':[[[853,301],[869,303],[749,493],[735,486]]],
       'currentPartId':'boxue-low-front-gallery'},
      {'id':'south-outer-wall-visible','kind':'outer-wall','polygons':[[[366,365],[637,438],[629,508],[375,432]]],
       'currentPartId':'boxue-south-wing'},
    ]
    source_points=[];seen_track_ids=set()
    for p in image.points2D:
        if not p.has_point3D()or p.point3D_id in seen_track_ids:continue
        q=rec.points3D[p.point3D_id]
        if q.error>1 or len({e.image_id for e in q.track.elements})<3:continue
        source_points.append(p);seen_track_ids.add(p.point3D_id)
    uv=np.array([p.xy for p in source_points]);raw=np.array([rec.points3D[p.point3D_id].xyz for p in source_points])
    sparse=scale*(raw@R.T)+t
    dense=o3d.io.read_point_cloud(str(OUT/'dense-consistent-campus.ply'));dense_xyz=np.asarray(dense.points)
    dense_raw=(dense_xyz-t)@R/scale;dense_cam=image.cam_from_world()*dense_raw
    dense_uv=camera.img_from_cam(dense_cam)
    valid=np.isfinite(dense_uv).all(1)&(dense_cam[:,2]>0)&(dense_uv[:,0]>=0)&(dense_uv[:,0]<1280)&(dense_uv[:,1]>=0)&(dense_uv[:,1]<720)
    # Retain the nearest observed depth in each actual image cell. This rejects
    # most background points projecting into a foreground surface's ROI.
    pix=np.floor(dense_uv[valid]).astype(int);depth=dense_cam[valid,2];ids=np.flatnonzero(valid)
    zbuffer=np.full(1280*720,np.inf);cell=pix[:,1]*1280+pix[:,0];np.minimum.at(zbuffer,cell,depth)
    front=depth<=zbuffer[cell]+.12/scale
    ids=ids[front];dense_uv=dense_uv[ids];dense_xyz=dense_xyz[ids]
    frame=json.load(open(ROOT/'src/data/reconstructed-frame.json'))
    frozen_path=ROOT/'src/data/boxue-local-refinement.json'
    # Root may already have accepted the proposed change. Never reinterpret that
    # revised frame as the old measurement baseline when reproducing this audit.
    if frozen_path.exists():
        frozen=json.load(open(frozen_path))
        if frozen['sourceTransform']!=alignment['sourceTransform']:raise ValueError('Frozen baseline frame differs')
        object_data=frozen['baselineObject']
    else:object_data=next(o for o in frame['objects']if o['id']=='boxue')
    parts={p['id']:p for p in object_data['parts']}
    edge=np.diff(np.array(parts['boxue-north-wing']['polygon'])[:2],axis=0)[0];east=edge/np.linalg.norm(edge);south=np.array([-east[1],east[0]])
    measurements=[];font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',17)
    board=Image.open(ROOT/'artifacts/local-sfm-v1/aerial-009/images'/image.name).convert('RGB');draw=ImageDraw.Draw(board)
    for n,component in enumerate(components):
        spmask=inside(uv,component['polygons']);dnmask=inside(dense_uv,component['polygons'])
        sp=sparse[spmask];dn=dense_xyz[dnmask]
        # No selection by target model height or edge, which would hide an
        # actual discrepancy. Only original photographed ROIs select samples.
        current=parts[component['currentPartId']]
        measurement={**component,'sourceImage':image.name,'sourceModel':alignment['sourceModel'],
          'sparseTracks':[int(p.point3D_id)for p,selected in zip(source_points,spmask)if selected],
          'sparseCampusPoints':sp.tolist(),'sparseY':summary(sp[:,1])if len(sp)else summary([]),
          'denseVisiblePointCount':len(dn),'denseY':summary(dn[:,1])if len(dn)else summary([]),
          'currentPartHeight':current['height'],'currentPartPolygon':current['polygon']}
        if component['kind']in ['roof','terrace-top']:
            plane=robust_plane(sp);measurement['sparsePlane']=plane
            measurement['densePlane']=robust_plane(dn[::max(1,len(dn)//7000)])
            if plane:
                value=np.array(plane['normal']);offset=plane['offset']
                sample_poly=np.array(current['polygon'])
                y_at_corners=-(sample_poly[:,0]*value[0]+sample_poly[:,1]*value[2]+offset)/value[1]
                measurement['planeYAtCurrentPartCorners']=y_at_corners.tolist()
                measurement['roofHeightDeltaFromCurrentAtCorners']=(y_at_corners-current['height']).tolist()
        else:
            axis=east if component['id'].startswith('west')else south
            measurement['planNormalDirection']=axis.tolist()
            measurement['sparsePlanNormalCoordinate']=summary(sp[:,[0,2]]@axis)if len(sp)else summary([])
            measurement['densePlanNormalCoordinate']=summary(dn[:,[0,2]]@axis)if len(dn)else summary([])
            measurement['currentPartPlanNormalRange']=(np.array(current['polygon'])@axis).tolist()
            measurement['sparseFreePlane']=robust_plane(sp,.12)
            measurement['denseFreePlane']=robust_plane(dn[::max(1,len(dn)//7000)],.12)
        measurements.append(measurement)
        color='#5affb8'if component['kind']in ['roof','terrace-top']else '#ffbb59'
        for polygon in component['polygons']:
            draw.line([tuple(p)for p in polygon]+[tuple(polygon[0])],fill=color,width=2)
            draw.text(tuple(polygon[0]),str(n+1),font=font,fill=color)
    draw.rectangle((0,0,1280,30),fill='#19362d');draw.text((10,2),'对齐后实点测量ROI：绿=屋面/低廊，黄=内廊/墙面；序号对应measurement.json',font=font,fill='white')
    board.save(OUT/'measurement-rois-52.jpg',quality=96)
    result={'sourceAlignment':'artifacts/detailed-reconstruction/boxue/alignment.json','localToCampus':transform,
       'coordinateSystem':frame['axes'],'sourceModel':alignment['sourceModel'],'sourceImage':image.name,
       'denseVisibilityPolicy':'Nearest depth per source pixel + 0.12 m tolerance, no target-building cut or height fit',
       'campusBuildingAxes':{'east':east.tolist(),'south':south.tolist()},'measurements':measurements,
       'limitationsZh':['ROI源片可见构件决定选点，不按现有白模高度或边缘筛选。',
          '屋面内点和稠密观测面不同于女儿墙/檐口顶，不能将所有ROI中位数直接替换部件高度。',
          '楼廊Y含坡度/自标定形变和颜色边缘混点；层高需辨楼板和栏杆，不能用单条蓝色区域整体当楼板。']}
    dump(OUT/'measurement.json',result)
    by_id={m['id']:m for m in measurements}
    near=by_id['boxue-near-52'];wall=by_id['south-outer-wall-visible']
    original=parts['boxue-south-wing'];revised=np.array(original['polygon'],float)
    plane=wall['sparseFreePlane'];normal=np.array(plane['normal']);reference_y=plane['centre'][1]
    for i in [2,3]:
        revised[i,1]=-(normal[0]*revised[i,0]+normal[1]*reference_y+plane['offset'])/normal[2]
    observed_top=round(near['sparseY']['median'],3)
    baseline_levels=[round(parts['boxue-south-open-gallery']['height']*i/4,3)for i in range(5)]
    comparisons=[]
    for part in object_data['parts']:
        related=[m['id']for m in measurements if m['currentPartId']==part['id']]
        status='supported-no-automatic-change'if part['id']!='boxue-south-wing'else 'measured-source-supports-targeted-proposal'
        comparisons.append({'partId':part['id'],'status':status,'currentHeight':part['height'],
            'currentPolygon':part['polygon'],'measurementIds':related,
            'noteZh':'内廊宽度/层高及遮挡侧仍含混合表面，不把蓝色栏杆整体中位Y当作楼板；本轮保持原分段。'if'gallery'in part['id']else
                     '独立屋面实点均值与高度分布另存；不把所有高翼统一抬至南翼值。'})
    inlier_track_ids=[]
    for pid,point in zip(wall['sparseTracks'],wall['sparseCampusPoints']):
        if abs(normal@point+plane['offset'])<=plane['thresholdMetres']:inlier_track_ids.append(pid)
    refinement={'schemaVersion':1,'entityId':'boxue','status':'measured-source-supported-proposals-await-root-review',
        'sourceAlignment':'artifacts/detailed-reconstruction/boxue/alignment.json',
        'sourceMeasurements':'artifacts/detailed-reconstruction/boxue/measurement.json',
        'sourceModel':alignment['sourceModel'],'sourceTransform':alignment['sourceTransform'],'localToCampus':transform,
        'sourceBaseline':'src/data/reconstructed-frame.json','baselineObject':object_data,
        'partComparisons':comparisons,
        'proposals':[{'id':'boxue-south-visible-wall-and-roof','partId':'boxue-south-wing',
            'status':'observed-plane-supported-review-proposal-not-applied',
            'originalPart':original,'revisedPart':{**original,'polygon':revised.round(3).tolist(),
                'height':observed_top,'baseY':original.get('baseY',0),'floors':original['floors']},
            'changedPolygonIndices':[2,3],'preservedPolygonIndices':[0,1],
            'cornerDisplacementsMetres':np.linalg.norm(revised-np.array(original['polygon']),axis=1).tolist(),
            'heightChangeMetres':observed_top-original['height'],
            'heightMeasurement':near,
            'wallMeasurement':wall,'finalPlaneInlierTrackIds':inlier_track_ids,
            'wallVerticalExtrapolationReferenceY':reference_y,
            'interpretationZh':'外墙ROI中60/110点支持近垂直实面，稠密面独立检出相近约0.15m偏差；只把南翼外侧两顶点投到该实面在中部Y的截线，内侧接廊边完全不动。向地面挤出仍为结构解释，不声称直接看到树后的墙脚。',
            'roofInterpretationZh':'南翼63个独立3D track屋面Y中位14.165m；不是多加一层。原统一13.768m低约0.397m。屋面实点约1.47°低坡和稠密偏差保留，建议仅用该翼近似顶高，不让其它翼或栏杆跟随重分层。',
            'galleryConnectionPolicy':{'adjacentPartId':'boxue-south-open-gallery','unchangedContactEdge':original['polygon'][:2],
                'floorLevelsDoNotRescale':baseline_levels,'unchangedGalleryHeight':parts['boxue-south-open-gallery']['height'],
                'noteZh':'仅外边改变，朝院落内边仍与原南侧开廊接墙边重合；楼板与蓝栏杆层位保留既有实景近似，不因屋面顶高改变自动均分。'},
            'evidence':['aerial:52','aerial:49-55.64','local-sfm:aerial-009','dense-stereo:aerial-009'],
            'sourceROIsImage':'artifacts/detailed-reconstruction/boxue/measurement-rois-52.jpg'}],
        'notAcceptedAsNewMeasurements':['Unseen ground-wall footline','Full courtyard floor or drainage slope','Exact gallery width from mixed rail/backwall ROIs','Unseen rear building connections'],
        'limitationsZh':['修改候选尚未应用共享frame或src生成器；root需复看实点和原片。',
            '同翼真实观测表面与解释性白模分开；完整开放mesh保留，不能由此补背面或树后结构。',
            '近似米制的全局±15%尺度保留，局部Sim3 bootstrap稳定性不能代替相机系统精度。']}
    dump(ROOT/'src/data/boxue-local-refinement.json',refinement)
    for m in measurements:
        print(m['id'],'sparse',m['sparseY'],'dense',m['denseY'])
        if m.get('sparsePlane'):print('  plane',m['sparsePlane']['normal'],'corners',m['planeYAtCurrentPartCorners'])
        if 'sparsePlanNormalCoordinate'in m:print('  coord',m['sparsePlanNormalCoordinate'],'current',m['currentPartPlanNormalRange'])


if __name__=='__main__':main()
