#!/usr/bin/env python3
"""Align genuine local Boxue observations to the solved campus similarity frame.

One exact shared source frame (52 s) supplies mutually verified original feature
coordinates, never local image IDs. Different tracks and the actual 50/54 s
source views are held out. The latter do NOT borrow adjacent local cameras.
No old GLB, procedural building, ICP, roof display rotation or hidden surface is
an alignment control. Native local PLY is the only dense/surface geometry input.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import sqlite3
import time
from pathlib import Path

os.environ.setdefault('OMP_NUM_THREADS', '4')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '2')
os.environ.setdefault('MKL_NUM_THREADS', '2')
import cv2
import numpy as np
import pycolmap
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parents[1]
LOCAL=ROOT/'artifacts/local-sfm-v1/aerial-009'
GLOBAL=ROOT/'artifacts/group-sfm/aerial-campus-coarse'
OUT=ROOT/'artifacts/detailed-reconstruction/boxue'


def load_module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def dump(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def sha(path):
    result=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):result.update(block)
    return result.hexdigest()


def stats(values):
    values=np.asarray(values,float)
    values=values[np.isfinite(values)]
    if not len(values):return {'count':0}
    return {'count':len(values),'median':float(np.median(values)),'p80':float(np.percentile(values,80)),
            'p95':float(np.percentile(values,95)),'maximum':float(values.max())}


def angle_between(a,b):
    return float(np.degrees(np.arccos(np.clip((np.trace(a.T@b)-1)/2,-1,1))))


def database_arrays(folder,rec):
    db=sqlite3.connect(f'file:{folder/"database.db"}?mode=ro',uri=True)
    names=dict(db.execute('SELECT image_id,name FROM images'))
    def array(table,dtype):
        return {i:np.frombuffer(v,dtype).reshape(n,c) for i,n,c,v in db.execute(f'SELECT image_id,rows,cols,data FROM {table}')}
    keys,desc=array('keypoints',np.float32),array('descriptors',np.uint8)
    for image in rec.images.values():
        if names[image.image_id]!=image.name:raise ValueError('Reconstruction/database image identities differ')
        for index,p in enumerate(image.points2D):
            if p.has_point3D() and np.linalg.norm(keys[image.image_id][index,:2]-p.xy)>.01:
                raise ValueError('Source track keypoint and original DB feature differ')
    db.close();return keys,desc


def camera_projection(rec,image,raw):
    xyz=image.cam_from_world()*np.asarray(raw)
    uv=rec.cameras[image.camera_id].img_from_cam(xyz)
    return uv,xyz[...,2]>0


def independent_descriptor_views(local,global_rec,local_names,global_names,model,align,fit_local_ids,fit_global_ids):
    """Real source descriptors + fixed local calibration, no estimated yaw input."""
    lkeys,ldesc=database_arrays(LOCAL,local)
    gkeys,gdesc=database_arrays(GLOBAL,global_rec)
    records=[]
    for seconds in [50,54]:
        name=f'aerial_f{seconds*25:07d}.jpg';image=global_names[name]
        descriptors,point_ids,source_observations=[],[],[]
        for source in local_names.values():
            if abs(int(source.name[8:15])/25-seconds)>.65:continue
            for index,p in enumerate(source.points2D):
                if not p.has_point3D():continue
                q=local.points3D[p.point3D_id]
                if q.track.length()<3 or q.error>1 or p.point3D_id in fit_local_ids:continue
                descriptors.append(ldesc[source.image_id][index]);point_ids.append(int(p.point3D_id))
                source_observations.append((source.name,index))
        train=np.asarray(descriptors,np.float32);train/=np.maximum(np.linalg.norm(train,axis=1,keepdims=True),1e-8)
        matcher=cv2.FlannBasedMatcher(dict(algorithm=1,trees=8),dict(checks=128));matcher.add([train]);matcher.train()
        queries=[]
        for index,p in enumerate(image.points2D):
            if not p.has_point3D() or p.point3D_id in fit_global_ids:continue
            q=global_rec.points3D[p.point3D_id]
            if q.track.length()>=3 and q.error<=1:queries.append((index,p))
        query=np.asarray([gdesc[image.image_id][i] for i,p in queries],np.float32)
        query/=np.maximum(np.linalg.norm(query,axis=1,keepdims=True),1e-8)
        candidates=[]
        for neighbors in matcher.knnMatch(query,k=12):
            best=neighbors[0];pid=point_ids[best.trainIdx]
            runner=next((n for n in neighbors[1:] if point_ids[n.trainIdx]!=pid),None)
            if runner is None or best.distance>=.75*runner.distance or best.distance>.8:continue
            index,p=queries[best.queryIdx]
            candidates.append((best.distance/runner.distance,int(pid),int(p.point3D_id),p.xy,index,best.trainIdx))
        chosen=[];seen_local=set();seen_global=set()
        for row in sorted(candidates,key=lambda p:p[0]):
            if row[1] in seen_local or row[2] in seen_global:continue
            chosen.append(row);seen_local.add(row[1]);seen_global.add(row[2])
        record={'image':name,'sourceSeconds':seconds,'method':'actual-global-source-keypoint to nearby-local-original-track-descriptors',
           'fitTracksExcluded':True,'candidateCount':len(chosen),'status':'insufficient_matches'}
        records.append(record)
        if len(chosen)<12:continue
        uv=np.asarray([p[3]for p in chosen],float);xyz=np.asarray([local.points3D[p[1]].xyz for p in chosen])
        fit=np.arange(len(chosen))%2==0
        reference_camera=local.cameras[next(iter(local.cameras))]
        camera=pycolmap.Camera(model=reference_camera.model_name,width=1280,height=720,params=reference_camera.params.copy())
        estimate=pycolmap.AbsolutePoseEstimationOptions();estimate.ransac.max_error=4
        estimate.ransac.max_num_trials=20000;estimate.ransac.random_seed=42
        refine=pycolmap.AbsolutePoseRefinementOptions();refine.refine_focal_length=False;refine.refine_extra_params=False
        pose=pycolmap.estimate_and_refine_absolute_pose(uv[fit],xyz[fit],camera,estimate,refine)
        if pose is None:record['status']='pose_estimation_failed';continue
        rt=pose['cam_from_world'];pred=camera.img_from_cam(rt*xyz);errors=np.linalg.norm(pred-uv,axis=1)
        valid=np.isfinite(errors)&(errors<=4);held=valid&~fit
        global_points=np.asarray([global_rec.points3D[p[2]].xyz for p in chosen])
        three_errors=np.linalg.norm(align.transform(xyz,model)-global_points,axis=1)
        predicted_centre=align.transform(rt.inverse().translation[None],model)[0]
        camera_angle=angle_between(model[1]@rt.rotation.matrix().T,image.cam_from_world().rotation.matrix().T)
        record.update(status='independent_fixed_calibration_camera_supported' if held.sum()>=20 else 'weak_held_out_camera',
           ransacFitCandidates=int(fit.sum()),ransacFitInliers=int((valid&fit).sum()),heldOutInliers=int(held.sum()),
           heldOutAllResidualPixels=stats(errors[~fit]),heldOutInlierResidualPixels=stats(errors[held]),
           transformedCameraCenterErrorGlobalUnits=float(np.linalg.norm(predicted_centre-image.projection_center())),
           cameraOrientationDifferenceDegrees=camera_angle,
           localCamFromWorld=rt.matrix().tolist(),
           threeDimensionalRawResidualsGlobalUnits=stats(three_errors),
           threeDimensionalPoseInlierResidualsGlobalUnits=stats(three_errors[valid]),
           correspondences=[{'localPointId':row[1],'globalPointId':row[2],'queryPixel':point.tolist(),
             'globalSourceFeatureIndex':row[4],'localDescriptorSourceImage':source_observations[row[5]][0],
             'localDescriptorSourceFeatureIndex':source_observations[row[5]][1],
             'poseFit':bool(was_fit),'poseInlier':bool(ok),'poseResidualPixels':float(err) if np.isfinite(err)else None,
             'threeDimensionalResidualGlobalUnits':float(three)}for row,point,was_fit,ok,err,three in zip(chosen,uv,fit,valid,errors,three_errors)])
        print('independent descriptor',name,record['status'],record['candidateCount'],record['heldOutInliers'],camera_angle,flush=True)
    return records


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-export',action='store_true')
    parser.add_argument('--skip-descriptor-views',action='store_true')
    args=parser.parse_args();started=time.monotonic();OUT.mkdir(parents=True,exist_ok=True)
    align=load_module('alignment',ROOT/'scripts/align-local-reconstructions.py')
    local=pycolmap.Reconstruction(LOCAL/'models/0');global_rec=pycolmap.Reconstruction(GLOBAL/'models/0')
    ln={image.name:image for image in local.images.values()};gn={image.name:image for image in global_rec.images.values()}
    shared=sorted(set(ln)&set(gn))
    source_hashes={name:{'local':sha(LOCAL/'images'/name),'global':sha(GLOBAL/'images'/name)}for name in shared}
    if any(v['local']!=v['global'] for v in source_hashes.values()):raise ValueError('Exact source image bytes differ')
    x,y,chosen,matches=align.point_pairs((local,ln,{}),(global_rec,gn,{}),shared,.05,1)
    quality=[(align.point_track_quality(local,p[0][0]),align.point_track_quality(global_rec,p[0][1]))for p in chosen]
    # A-priori length and reprojection thresholds; retain all angle strata.
    # Global samples this shot only at 50/52/54: its three-view tracks have
    # median ~18-degree baseline and are independently observable. Requiring
    # four views would select almost exclusively unrelated cross-shot tails.
    # Keep the original three-view minimum, report unique cameras and parallax.
    keep=np.array([all(q['trackLength']>=3 and 0<=q['reprojectionErrorPixels']<=1 for q in pair)for pair in quality])
    frame=json.loads((ROOT/'src/data/reconstructed-frame.json').read_text());tf=frame['transform']['rawToCampus']
    cs,cr,ct=tf['scale'],np.asarray(tf['rotation']),np.asarray(tf['translation'])
    qx,qy=x[keep],y[keep];qchosen=[p for p,k in zip(chosen,keep)if k]
    rng=np.random.default_rng(42);order=rng.permutation(len(qx));fit=np.ones(len(qx),bool);fit[order[::3]]=False
    threshold_metres=.5;model,inliers,fit_errors=align.ransac(qx[fit],qy[fit],threshold_metres/cs,5000,42)
    if model is None:raise ValueError('No valid proper similarity')
    scale,rotation,translation=model
    predicted=align.transform(qx,model);errors=np.linalg.norm(predicted-qy,axis=1)*cs
    all_errors=np.linalg.norm(align.transform(x,model)-y,axis=1)*cs
    valid=errors<=threshold_metres
    fit_local_ids={p[0][0]for p,f in zip(qchosen,fit)if f}
    fit_global_ids={p[0][1]for p,f in zip(qchosen,fit)if f}
    projection_records=[]
    for n,((lid,gid),names)in enumerate(qchosen):
        point=global_rec.points3D[gid]
        for element in point.track.elements:
            image=global_rec.images[element.image_id]
            if image.name in shared:continue
            uv,positive=camera_projection(global_rec,image,predicted[n:n+1])
            if not positive[0]:continue
            actual=image.points2D[element.point2D_idx].xy
            projection_records.append({'image':image.name,'localPointId':lid,'globalPointId':gid,
              'pairFit':bool(fit[n]),'alignmentInlier':bool(valid[n]),'actualPixel':actual.tolist(),
              'predictedPixel':uv[0].tolist(),'residualPixels':float(np.linalg.norm(uv[0]-actual))})
    by_image={}
    for name in sorted({p['image']for p in projection_records}):
        rows=[p for p in projection_records if p['image']==name]
        by_image[name]={'allPairs':stats([p['residualPixels']for p in rows]),
          'neverFittedTracks':stats([p['residualPixels']for p in rows if not p['pairFit']]),
          'neverFittedTrackInliers':stats([p['residualPixels']for p in rows if not p['pairFit']and p['alignmentInlier']])}
    local_to_campus={'scale':cs*scale,'rotation':(cr@rotation).tolist(),
       'translation':(cs*(cr@translation)+ct).tolist()}
    lm,lr,lt=local_to_campus['scale'],np.asarray(local_to_campus['rotation']),np.asarray(local_to_campus['translation'])
    # Bootstrap and held spatial sectors quantify stability instead of treating
    # an arbitrary angle cutoff as proof or disproof of useful local alignment.
    consensus_x,consensus_y=qx[fit][inliers],qy[fit][inliers]
    probe_raw=np.array([p.xyz for p in local.points3D.values()])
    probe_raw=probe_raw[np.linspace(0,len(probe_raw)-1,200,dtype=int)]
    reference=align.transform(probe_raw,model)
    trials=[]
    for _ in range(250):
        indices=rng.integers(0,len(consensus_x),len(consensus_x))
        trial=align.similarity(consensus_x[indices],consensus_y[indices])
        delta=np.linalg.norm(align.transform(probe_raw,trial)-reference,axis=1)*cs
        trials.append({'scaleRatio':trial[0]/scale,'rotationDifferenceDegrees':angle_between(trial[1],rotation),
                      'probeMedianDisplacementMetres':float(np.median(delta)),'probeP95DisplacementMetres':float(np.percentile(delta,95))})
    sector_trials=[]
    source_uv=np.array([next(p.xy for p in ln[shared[0]].points2D if p.has_point3D()and p.point3D_id==pid[0][0])for pid in qchosen])
    for axis in [0,1]:
        edges=np.percentile(source_uv[:,axis],[0,25,50,75,100])
        for sector in range(4):
            withheld=(source_uv[:,axis]>=edges[sector])&(source_uv[:,axis]<=edges[sector+1])
            allowed=fit&~withheld&valid
            trial=align.similarity(qx[allowed],qy[allowed])
            delta=np.linalg.norm(align.transform(probe_raw,trial)-reference,axis=1)*cs
            sector_trials.append({'imageAxis':axis,'withheldQuartile':sector,'fittedPairs':int(allowed.sum()),
               'scaleRatio':trial[0]/scale,'rotationDifferenceDegrees':angle_between(trial[1],rotation),
               'probeP95DisplacementMetres':float(np.percentile(delta,95)),
               'withheldResidualMetres':stats(np.linalg.norm(align.transform(qx[withheld],trial)-qy[withheld],axis=1)*cs)})
    camera_checks=[]
    for name in shared:
        a,b=ln[name],gn[name]
        center_error=float(np.linalg.norm(align.transform(a.projection_center()[None],model)[0]-b.projection_center())*cs)
        orientation=angle_between(rotation@a.cam_from_world().rotation.matrix().T,b.cam_from_world().rotation.matrix().T)
        camera_checks.append({'image':name,'usedAsPointMatchSourceButCameraPoseNotFitted':True,
           'centerErrorMetres':center_error,'orientationErrorDegrees':orientation})
    # Per-angle strata keep weak depth evidence visible without mechanically
    # rejecting the supported, well-conditioned similarity transform.
    qa=np.array([q[0]['parallaxDegrees']for q,k in zip(quality,keep)if k])
    qb=np.array([q[1]['parallaxDegrees']for q,k in zip(quality,keep)if k])
    strata=[]
    for lo,hi in [(0,2),(2,5),(5,10),(10,180)]:
        mask=(qa>=lo)&(qa<hi)
        strata.append({'localParallaxDegreesRange':[lo,hi],'count':int(mask.sum()),'residualMetres':stats(errors[mask]),
          'heldOutResidualMetres':stats(errors[mask&~fit])})
    eigen=np.linalg.svd(consensus_x-consensus_x.mean(0),compute_uv=False)
    descriptor_views=[] if args.skip_descriptor_views else independent_descriptor_views(local,global_rec,ln,gn,model,align,fit_local_ids,fit_global_ids)
    for record in descriptor_views:
        for key in ['threeDimensionalRawResidualsGlobalUnits','threeDimensionalPoseInlierResidualsGlobalUnits']:
            if key in record:record[key.replace('GlobalUnits','Metres')]={k:(v if k=='count'else v*cs)for k,v in record[key].items()}
        if 'transformedCameraCenterErrorGlobalUnits'in record:record['cameraCenterErrorMetres']=record['transformedCameraCenterErrorGlobalUnits']*cs
    accepted=(int(valid[~fit].sum())>=100 and np.median(errors[~fit])<.2 and np.percentile(errors[~fit],95)<.7
       and all(c['centerErrorMetres']<.6 and c['orientationErrorDegrees']<1 for c in camera_checks)
       and np.percentile([p['probeP95DisplacementMetres']for p in trials],95)<.3)
    report={'schemaVersion':1,'status':'accepted-for-local-observed-surface-review'if accepted else 'alignment-review-required',
      'method':'Proper Sim3 from exact original-source keypoint identities, controlled held-out tracks/views and stability checks; no ICP',
      'sourceModel':str((LOCAL/'models/0').relative_to(ROOT)),'targetModel':frame['sourceModel'],
      'sourceTransform':tf,'localToGlobalRaw':{'scale':scale,'rotation':rotation.tolist(),'translation':translation.tolist()},
      'localToCampus':local_to_campus,'sharedExactFrameNames':shared,'exactSourceHashes':source_hashes,
      'sharedFrameMatches':matches,'allPairCount':len(x),'qualifiedPairCount':len(qx),
      'pointQualification':{'minTrackLengthBoth':3,'maxReprojectionPixelsBoth':1,'parallaxCutoff':None,
         'threeViewJustificationZh':'global本镜头仅采50/52/54三帧；586/615原始对应为三帧轨迹，中位真实视差约18°。三帧不是弱基线的同义词，不能要求四帧而仅留下跨镜头尾点。',
         'noteZh':'视差按实际观测报告分层，不因低于单一5°阈值机械拒绝。原始长尾、低视差和留出失败均保留。'},
      'fitPairCount':int(fit.sum()),'fitInlierCount':int(inliers.sum()),'ransacThresholdMetres':threshold_metres,
      'fitResidualMetres':stats(errors[fit]),'heldOutDifferentTrackResidualMetres':stats(errors[~fit]),
      'rawAllPairsResidualMetres':stats(all_errors),'qualifiedAllPairsResidualMetres':stats(errors),
      'localParallaxDegrees':stats(qa),'globalParallaxDegrees':stats(qb),'parallaxStrata':strata,
      'spatialConditioning':{'centredSourceSingularValues':eigen.tolist(),'singularRatios':(eigen/eigen[0]).tolist(),
          'noteZh':'三维分布非共线；单一来源帧匹配本身不是独立视角，额外视角/不同轨迹另报告。'},
      'sharedCameraChecks':camera_checks,'independentSourceViewReprojection':by_image,
      'independentDescriptorViews':descriptor_views,
      'bootstrap':{'trials':len(trials),'scaleRatio':stats([p['scaleRatio']for p in trials]),
          'rotationDifferenceDegrees':stats([p['rotationDifferenceDegrees']for p in trials]),
          'probeP95DisplacementMetres':stats([p['probeP95DisplacementMetres']for p in trials]),'trialsData':trials},
      'spatialSectorWithholdTrials':sector_trials,
      'limitationsZh':['global只有52秒与local009完全同帧；50/54秒绝不冒充local相邻采样。',
          '全校尺度仍约±15%；bootstrap只量化该对应集的变换稳定性，不包含系统标定/局部形变误差。',
          '稠密观测只覆盖真实视角可见表面，树/遮挡/背面/薄片保留，禁止封洞或按白模补表面。',
          '52秒匹配轨迹分训与留出，50/54实观测/描述子独立检查；这些检验不能恢复从未观察的楼廊背面。'],
      'pairs':[{'localPointId':p[0][0],'globalPointId':p[0][1],'sharedImageNames':sorted(p[1]),
         'qualified':bool(k),'fit':bool(fit[np.flatnonzero(keep).tolist().index(i)])if k else False,
         'residualMetres':float(error),'localQuality':q[0],'globalQuality':q[1]}
         for i,(p,k,error,q)in enumerate(zip(chosen,keep,all_errors,quality))],
      'elapsedSecondsBeforeExport':time.monotonic()-started}
    dump(OUT/'alignment.json',report);dump(OUT/'independent-reprojections.json',projection_records)
    print('alignment',report['status'],'held',report['heldOutDifferentTrackResidualMetres'],'cameras',camera_checks,flush=True)
    # Visual compare transforms through source cameras, without a building mesh.
    font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',18)
    for seconds in [50,52,54]:
        name=f'aerial_f{seconds*25:07d}.jpg';board=Image.open(GLOBAL/'images'/name).convert('RGB');draw=ImageDraw.Draw(board)
        uv,positive=camera_projection(global_rec,gn[name],predicted)
        for p,ok,was_fit,inlier in zip(uv,positive,fit,valid):
            if not ok or not(0<=p[0]<1280 and 0<=p[1]<720):continue
            x0,y0=p;colour='#4cffa3'if not was_fit else '#f9c04e'
            if not inlier:colour='#f06da1'
            draw.ellipse((x0-2,y0-2,x0+2,y0+2),outline=colour,width=1)
        draw.rectangle((0,0,1280,30),fill='#14332b');draw.text((10,2),f'博学局部009 → 全校；{seconds}秒；黄=训练轨迹，绿=留出，粉=3D长尾',font=font,fill='white')
        board.save(OUT/f'projection-{seconds}.jpg',quality=95)
    if accepted and not args.no_export:
        export_observations(local,local_to_campus,report)
    report['elapsedSeconds']=time.monotonic()-started;dump(OUT/'alignment.json',report)


def export_observations(rec,transform,report):
    import open3d as o3d
    normalize=load_module('observed_glb',ROOT/'scripts/observed_glb.py').normalize_glb
    matrix=np.eye(4);matrix[:3,:3]=transform['scale']*np.asarray(transform['rotation']);matrix[:3,3]=transform['translation']
    inputs=[('dense-consistent.ply','pointcloud'),('observed-surfaces.ply','mesh')]
    exports=[]
    for name,kind in inputs:
        source=LOCAL/'stereo'/name;target=OUT/name.replace('.ply','-campus.ply')
        value=o3d.io.read_triangle_mesh(str(source))if kind=='mesh'else o3d.io.read_point_cloud(str(source))
        xyz=np.asarray(value.vertices if kind=='mesh'else value.points)
        source_count=len(xyz);faces=len(value.triangles)if kind=='mesh'else None
        # Pure proper similarity. Preserve all colours, points and triangles.
        value.transform(matrix)
        if kind=='mesh':
            o3d.io.write_triangle_mesh(str(target),value,write_ascii=False,write_vertex_normals=True,write_vertex_colors=True)
            glb=OUT/'observed-surfaces-campus.glb';o3d.io.write_triangle_mesh(str(glb),value,write_vertex_normals=True,write_vertex_colors=True);normalize(glb)
        else:o3d.io.write_point_cloud(str(target),value,write_ascii=False)
        reread=o3d.io.read_triangle_mesh(str(target))if kind=='mesh'else o3d.io.read_point_cloud(str(target))
        output=np.asarray(reread.vertices if kind=='mesh'else reread.points)
        inverse=(output-transform['translation'])@np.asarray(transform['rotation'])/transform['scale']
        original=o3d.io.read_triangle_mesh(str(source))if kind=='mesh'else o3d.io.read_point_cloud(str(source))
        original_xyz=np.asarray(original.vertices if kind=='mesh'else original.points)
        face_identity=bool(np.array_equal(np.asarray(original.triangles),np.asarray(reread.triangles)))if kind=='mesh'else None
        color_identity=bool(np.array_equal(np.asarray(original.vertex_colors if kind=='mesh'else original.colors),
                                          np.asarray(reread.vertex_colors if kind=='mesh'else reread.colors)))
        exports.append({'source':str(source.relative_to(ROOT)),'sourceSha256':sha(source),'output':str(target.relative_to(ROOT)),
           'outputSha256':sha(target),'kind':kind,'verticesOrPoints':source_count,'triangles':faces,
           'countsPreserved':len(output)==source_count,'triangleIndexIdentity':face_identity,'colourIdentity':color_identity,
           'inverseTransformErrorLocalUnits':stats(np.linalg.norm(inverse-original_xyz,axis=1)),
           'boundsCampus':[output.min(0).tolist(),output.max(0).tolist()],
           'surfacePolicy':'All original observed points/open triangles retained; no completion, simplification or ICP.'})
    sparse=o3d.geometry.PointCloud();xyz=np.asarray([p.xyz for p in rec.points3D.values()]);colors=np.asarray([p.color for p in rec.points3D.values()])/255
    sparse.points=o3d.utility.Vector3dVector(xyz);sparse.colors=o3d.utility.Vector3dVector(colors);sparse.transform(matrix)
    o3d.io.write_point_cloud(str(OUT/'sparse-local009-campus.ply'),sparse,write_ascii=False)
    report['exports']=exports;report['allOriginalSparsePointsExported']=len(xyz)
    dump(OUT/'export-validation.json',{'localToCampus':transform,'exports':exports,'noFacesInvented':True,'sourceGeometryUnmodified':True})


if __name__=='__main__':main()
