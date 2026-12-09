#!/usr/bin/env python3
"""Controlled ordinary COLMAP retries from finished local segments.

Example (uses empirical same-video f=1056 at 1280 px, k=0):
  python scripts/refine-local-sfm.py --segment immersive-020 --reverify \
    --output artifacts/local-sfm-refined/immersive-020/f0825-k0

Never writes the source database. Keeps raw components, calibration checks and
triangulation metrics. A candidate is not automatically a reviewed campus model.
"""
from pathlib import Path
import argparse,json,sqlite3,time,math,traceback,shutil,os
from concurrent.futures import ThreadPoolExecutor
# Limit BLAS/OpenMP before imports; geometric verification has an explicit worker cap.
for _env in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS']:
 os.environ[_env]='4'
import numpy as np
import pycolmap

def json_write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2,default=lambda v: list(v) if isinstance(v,set) else str(v))+'\n')
def pair_ids(pair):return pair//2147483647,pair%2147483647

def stats(rec,frames):
 point_rows=list(rec.points3D.values());lengths=np.array([p.track.length() for p in point_rows]);errors=np.array([p.error for p in point_rows]);angles=[]
 for p in point_rows:
  cs=np.asarray([rec.images[e.image_id].projection_center() for e in p.track.elements])
  if len(cs)<2:continue
  aa=cs[np.argmax(np.linalg.norm(cs-cs[0],axis=1))];bb=cs[np.argmax(np.linalg.norm(cs-aa,axis=1))];v,w=aa-p.xyz,bb-p.xyz
  angles.append(math.degrees(math.acos(float(np.clip(np.dot(v,w)/max(1e-12,np.linalg.norm(v)*np.linalg.norm(w)),-1,1)))))
 cams=[]
 for iid in rec.reg_image_ids():
  im=rec.images[iid];c=rec.cameras[im.camera_id]
  cams.append(dict(imageId=iid,image=im.name,seconds=frames.get(im.name,{}).get('seconds'),center=im.projection_center().tolist(),numPoints3D=im.num_points3D,params=c.params.tolist(),focalRatio=c.mean_focal_length()/c.width))
 cams.sort(key=lambda r:r['seconds'] if r['seconds'] is not None else 0)
 centers=np.array([c['center'] for c in cams]);steps=np.linalg.norm(np.diff(centers,axis=0),axis=1) if len(cams)>1 else np.array([])
 val=lambda a,fn:float(fn(a)) if len(a) else None
 return dict(registeredImages=rec.num_reg_images(),points3D=rec.num_points3D(),cameraModels=[dict(cameraId=c.camera_id,model=c.model_name,params=c.params.tolist(),focalRatio=c.mean_focal_length()/c.width) for c in rec.cameras.values()],
  reprojectionErrorMean=val(errors,np.mean),reprojectionErrorMedian=val(errors,np.median),reprojectionErrorP95=val(errors,lambda x:np.percentile(x,95)),trackLengthMedian=val(lengths,np.median),trackAtLeast3Fraction=val(lengths,lambda x:np.mean(x>=3)),triangulationAngleMedianDegrees=val(angles,np.median),triangulationAngleP10Degrees=val(angles,lambda x:np.percentile(x,10)),
  registeredTimeRange=[cams[0]['seconds'],cams[-1]['seconds']] if cams else None,trajectoryStepMedian=val(steps,np.median),trajectoryStepP95=val(steps,lambda x:np.percentile(x,95)),zeroPointImages=sum(c['numPoints3D']==0 for c in cams),cameras=cams)

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--source',type=Path);ap.add_argument('--segment');ap.add_argument('--source-root',type=Path,default=Path('artifacts/local-sfm-v1'));ap.add_argument('--output',type=Path);ap.add_argument('--output-root',type=Path,default=Path('artifacts/local-sfm-refined'));ap.add_argument('--focal-ratio',default=.825,type=float);ap.add_argument('--reverify',action='store_true');ap.add_argument('--resume-database',action='store_true',help='Reuse only this trial database after a pre-mapping diagnostic interruption');ap.add_argument('--refine-focal',action='store_true');ap.add_argument('--refine-radial',action='store_true');ap.add_argument('--threads',type=int,default=4);ap.add_argument('--seconds',type=int,default=120);ap.add_argument('--min-angle',type=float,default=5);ap.add_argument('--start-seconds',type=float);ap.add_argument('--end-seconds',type=float);args=ap.parse_args()
 if args.threads<1 or args.threads>4:ap.error('--threads must be between 1 and 4 for this bounded diagnostic runner')
 if not .45<=args.focal_ratio<=1.5:ap.error('Expected evidence-based focal/width between 0.45 and 1.5')
 if not args.source:
  if not args.segment:ap.error('Provide --segment immersive-003 or --source PATH')
  args.source=args.source_root/args.segment
 source=args.source.resolve()
 initial_metrics=json.loads((source/'metrics.json').read_text())
 if initial_metrics.get('status') in ['started','running','pending']:
  raise RuntimeError('Source segment has not finished; its live database must not be read')
 if not args.output:
  args.output=args.output_root/(args.segment or source.name)/(f'f{args.focal_ratio:.4f}-'+('freef' if args.refine_focal else 'fixed'))
 out=args.output.resolve();out.mkdir(parents=True,exist_ok=True);database=out/'database.db' 
 if database.exists() and not args.resume_database:raise RuntimeError('Output DB already exists; use a fresh trial directory or --resume-database after a pre-mapping interruption')
 start=time.monotonic();result=dict(source=str(source),settings=vars(args)|{'source':str(source),'output':str(out)},originalMetrics={k:initial_metrics.get(k) for k in ['status','registeredImages','keyframes','points3D','selectedModel','quality','models']},status='running',pycolmapVersion=pycolmap.__version__);json_write(out/'settings.json',result)
 # SQLite online backup reads a consistent snapshot even when the caller has a WAL connection.
 if not args.resume_database:
  src=sqlite3.connect(f'file:{source / "database.db"}?mode=ro',uri=True);dst=sqlite3.connect(database);src.backup(dst);src.close();dst.close()
 frames=json.loads((source/'keyframes.json').read_text());frames={x['image']:x for x in frames}
 if not (out/'images').exists():(out/'images').symlink_to(source/'images',target_is_directory=True)
 if not (out/'keyframes.json').exists():shutil.copy2(source/'keyframes.json',out/'keyframes.json')
 for name in ['metrics.json','job.json','keyframes.json']:
  if (source/name).exists():shutil.copy2(source/name,out/f'original-{name}')
 db=pycolmap.Database.open(str(database));cams=db.read_all_cameras()
 result['originalDatabaseCameras']=[dict(cameraId=c.camera_id,model=c.model_name,width=c.width,height=c.height,params=c.params.tolist(),hasPriorFocalLength=c.has_prior_focal_length) for c in cams]
 for cam in cams:
  params=cam.params.copy();params[0]=args.focal_ratio*cam.width
  if cam.model_name=='SIMPLE_RADIAL':params[3]=0
  else:raise RuntimeError('This controlled test expects the original shared SIMPLE_RADIAL model')
  cam.params=params;cam.has_prior_focal_length=True;db.update_camera(cam)
 result['modifiedDatabaseCameras']=[dict(cameraId=c.camera_id,model=c.model_name,width=c.width,height=c.height,params=c.params.tolist(),hasPriorFocalLength=c.has_prior_focal_length) for c in cams]
 db.close()
 c=sqlite3.connect(database);names=dict(c.execute('SELECT image_id,name FROM images'));pairs=list(c.execute('SELECT pair_id FROM matches WHERE rows >= 15'));c.close()
 if args.reverify and not args.resume_database:
  pairpath=out/'pairs.txt';pairpath.write_text(''.join(f'{names[a]} {names[b]}\n' for (pair,) in pairs for a,b in [pair_ids(pair)]))
  c=sqlite3.connect(database);c.execute('DELETE FROM two_view_geometries');c.commit();c.close()
  # verify_matches has no exposed matching-thread limit in pycolmap 4.1.1.
  # Evaluate ordinary calibrated/F/H geometry explicitly with exactly N workers instead.
  vo=pycolmap.TwoViewGeometryOptions();vo.compute_relative_pose=True;vo.ransac.num_threads=1;vo.ransac.random_seed=4281
  db=pycolmap.Database.open(str(database));images={im.image_id:im for im in db.read_all_images()};cameras={cam.camera_id:cam for cam in db.read_all_cameras()};points={iid:db.read_keypoints(iid)[:,:2].astype(np.float64) for iid in images}
  jobs=[]
  for (pair,) in pairs:
   a,b=pair_ids(pair);jobs.append((a,b,db.read_matches(a,b)))
  def verify(job):
   a,b,m=job;geo=pycolmap.estimate_two_view_geometry(cameras[images[a].camera_id],points[a],cameras[images[b].camera_id],points[b],m,vo);return a,b,geo
  with ThreadPoolExecutor(max_workers=args.threads) as pool:
   with pycolmap.DatabaseTransaction(db):
    for n,(a,b,geo) in enumerate(pool.map(verify,jobs),1):
     db.write_two_view_geometry(a,b,geo)
     if n%100==0:print(f'Reverified {n}/{len(jobs)} image pairs',flush=True)
  db.close()
 c=sqlite3.connect(database);result['verifiedPairConfigs']=[dict(config=config,pairs=count,meanInliers=mean) for config,count,mean in c.execute('SELECT config,COUNT(*),AVG(rows) FROM two_view_geometries GROUP BY config')];c.close()
 opts=pycolmap.IncrementalPipelineOptions();opts.num_threads=args.threads;opts.random_seed=4281;opts.max_runtime_seconds=args.seconds;opts.min_model_size=6;opts.max_num_models=3;opts.structure_less_registration_fallback=False
 opts.ba_refine_focal_length=args.refine_focal;opts.ba_refine_extra_params=args.refine_radial;opts.ba_refine_principal_point=False
 opts.min_focal_length_ratio=.45;opts.max_focal_length_ratio=1.5;opts.max_extra_param=.15
 opts.mapper.init_min_num_inliers=80;opts.mapper.init_min_tri_angle=args.min_angle;opts.mapper.filter_min_tri_angle=1.5;opts.mapper.filter_max_reproj_error=4;opts.mapper.num_threads=args.threads
 opts.mapper.abs_pose_refine_focal_length=args.refine_focal;opts.mapper.abs_pose_refine_extra_params=args.refine_radial
 opts.mapper.min_focal_length_ratio=.45;opts.mapper.max_focal_length_ratio=1.5;opts.mapper.max_extra_param=.15
 opts.triangulation.min_angle=1.5;opts.triangulation.min_focal_length_ratio=.45;opts.triangulation.max_focal_length_ratio=1.5;opts.triangulation.max_extra_param=.15
 opts.ba_global_max_num_iterations=50;opts.ba_global_max_refinements=3
 if args.start_seconds is not None or args.end_seconds is not None:
  opts.image_names=[name for name,fr in frames.items() if (args.start_seconds is None or fr['seconds']>=args.start_seconds) and (args.end_seconds is None or fr['seconds']<=args.end_seconds)]
 result['mappingOptions']=opts.todict();json_write(out/'settings.json',result)
 try:
  model_dir=out/'models';model_dir.mkdir(exist_ok=True);models=pycolmap.incremental_mapping(database,source/'images',model_dir,options=opts)
  result['models']=[]
  for mid,rec in models.items():
   row=stats(rec,frames);row['modelId']=mid
   if any(c['focalRatio']<.45 or c['focalRatio']>1.5 or (c['model']=='SIMPLE_RADIAL' and abs(c['params'][3])>.15) for c in row['cameraModels']):row['classification']='invalid_calibration'
   elif rec.num_reg_images()<3:row['classification']='two_view_only_unusable_for_layout'
   elif rec.num_reg_images()<6 or rec.num_points3D()<100:row['classification']='too_small_for_layout'
   elif row['zeroPointImages']:row['classification']='has_unconstrained_poses'
   elif (row['trackAtLeast3Fraction'] or 0)<.5:row['classification']='weak_multiview_tracks_review_required'
   else:row['classification']='multiview_candidate_requires_visual_geometry_review'
   result['models'].append(row);rec.write_text(model_dir/str(mid));rec.export_PLY(out/f'model-{mid}.ply')
  valid=[m for m in result['models'] if m['classification']=='multiview_candidate_requires_visual_geometry_review']
  selected=max(valid,key=lambda r:(r['registeredImages'],r['points3D'])) if valid else None
  result['selectedModel']=selected['modelId'] if selected else None
  result['status']='multiview_candidate' if selected else ('degenerate_models' if models else 'no_model')
  result['visualReviewStatus']='required; registration alone does not prove correct geometry'
  result['parameterCaveat']='focal/extra limits filter cameras; they are not optimizer box constraints. Explicit post-fit calibration checks still apply.'
 except Exception as exc:
  result['status']='error';result['error']=str(exc);result['traceback']=traceback.format_exc()
 result['elapsedSeconds']=time.monotonic()-start;json_write(out/'result.json',result)
 print(json.dumps({k:result[k] for k in ['status','selectedModel','elapsedSeconds','verifiedPairConfigs']},ensure_ascii=False))
 for r in result.get('models',[]):print(json.dumps({k:r[k] for k in ['modelId','classification','registeredImages','points3D','trackLengthMedian','trackAtLeast3Fraction','triangulationAngleMedianDegrees','registeredTimeRange','cameraModels']},ensure_ascii=False))
if __name__=='__main__':main()
