#!/usr/bin/env python3
"""Manual original-image triangulation and shared-center cube pose in local SfM units.

No campus model or absolute scale is assumed. Source reconstructions stay untouched.
"""
from pathlib import Path
import argparse
import json
import hashlib
import numpy as np
import cv2
import pycolmap
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'artifacts/detailed-reconstruction/garden-panorama'
PANO=ROOT/'reference/panorama/cm720-201998c0555be124'
FACES={f:Rotation.from_euler('y',a,degrees=True).as_matrix()for f,a in dict(f=0,r=90,b=180,l=-90,u=0,d=0).items()}


def dump(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--controls',type=Path,default=OUT/'manual-controls.json');ap.add_argument('--output',type=Path,default=OUT/'manual-registration');ap.add_argument('--samples',type=int,default=120);args=ap.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    data=json.loads(args.controls.read_text());base=ROOT/data['modelRoot'];metrics=json.loads((base/'metrics.json').read_text());mid=data.get('modelId',metrics['selectedModel']);rec=pycolmap.Reconstruction(str(base/'models'/str(mid)));images={im.name:im for im in rec.images.values()};size=data['panoramaSize'];focal=data['focalPixels'];K=np.array([[focal,0,size/2],[0,focal,size/2],[0,0,1.]])
    def projection(point,obs):
        im=images[obs['image']];return rec.cameras[im.camera_id].img_from_cam(im.cam_from_world()*point)
    def triangulate(row,rng=None):
        obs=[o for o in row['videoObservations']if o['role']=='fit'];centers=[];rays=[];pixels=[]
        for o in obs:
            im=images[o['image']];cam=rec.cameras[im.camera_id];uv=np.array(o['pixel'],float)
            if rng is not None:uv+=rng.normal(0,row['uncertaintyPixels']['video'],2)
            ray=np.r_[cam.cam_from_img(uv),1.]@im.cam_from_world().rotation.matrix();ray/=np.linalg.norm(ray);rays.append(ray);centers.append(im.projection_center());pixels.append(uv)
        centers=np.array(centers);rays=np.array(rays);A=np.eye(3)[None]-rays[:,:,None]*rays[:,None,:];initial=np.linalg.lstsq(A.sum(0),np.einsum('ijk,ik->j',A,centers),rcond=None)[0]
        opt=least_squares(lambda p:np.ravel([projection(p,o)-uv for o,uv in zip(obs,pixels)]),initial,max_nfev=100)
        p=opt.x;unconstrained=p.copy();surface=None
        if 'trackedSurfacePlane'in row:
            config=row['trackedSurfacePlane'];tracks=[rec.points3D[i]for i in config['trackIds']];X=np.array([q.xyz for q in tracks]);origin=X.mean(0);_,singular,vt=np.linalg.svd(X-origin);normal=vt[-1];offset=-normal@origin
            if rng is not None:offset+=rng.normal(0,config['surfaceOffsetSensitivityLocalUnits'])
            index=next(i for i,o in enumerate(obs)if o['image']==config['raySourceImage']);ray=rays[index];center=centers[index];p=center+ray*((-offset-normal@center)/(normal@ray))
            surface=dict(**config,normal=normal.tolist(),offset=float(offset),singularValues=singular.tolist(),sourceTrackResiduals=np.abs(X@normal+offset).tolist(),trackDetails=[dict(id=int(i),xyz=q.xyz.tolist(),reprojectionError=float(q.error),trackLength=q.track.length())for i,q in zip(config['trackIds'],tracks)])
        angles=[float(np.degrees(np.arccos(np.clip(rays[a]@rays[b],-1,1))))for a in range(len(rays))for b in range(a)]
        return dict(id=row['id'],object=row['object'],descriptionZh=row['descriptionZh'],role=row['role'],point=p.tolist(),geometrySource='source ray intersect actual COLMAP track-fit surface'if surface else'manual multi-view triangulation with original registered local video cameras',trackedSurfacePlane=surface,unconstrainedTwoViewPoint=unconstrained.tolist(),minimumRayAngleDegrees=min(angles),sourceRmsPixels=float(np.sqrt(np.mean(np.ravel([projection(p,o)-uv for o,uv in zip(obs,pixels)])**2))),positiveSourceDepth=bool(all((p-c)@v>0 for c,v in zip(centers,rays))),videoProjections=[dict(**o,projection=projection(p,o).tolist(),errorPixels=float(np.linalg.norm(projection(p,o)-o['pixel'])),imageIdInSourceModel=images[o['image']].image_id,cameraIdInSourceModel=images[o['image']].camera_id)for o in row['videoObservations']])
    rows=[triangulate(c)for c in data['controls']];points=np.array([r['point']for r in rows]);fit=np.array([i for i,c in enumerate(data['controls'])if c['role']=='fit']);held=np.array([i for i,c in enumerate(data['controls'])if c['role']=='heldout'])
    bearings=[]
    for c in data['controls']:
        o=c['panoramaObservation'];v=FACES[o['face']]@np.r_[(np.array(o['pixel'])-size/2)/focal,1.];bearings.append(v/np.linalg.norm(v))
    bearings=np.array(bearings)
    def residual(params,xyz,bearing,indices):
        v=(xyz[indices]-params[3:])@Rotation.from_rotvec(params[:3]).as_matrix();v/=np.maximum(np.linalg.norm(v,axis=1,keepdims=True),1e-10);return(v-bearing[indices]).ravel()
    attempts=[]
    def solve(xyz,bearing,seed=None):
        seeds=[]
        if seed is None:
            for face in 'frbl':
                ids=np.array([i for i in fit if data['controls'][i]['panoramaObservation']['face']==face]);uv=np.array([data['controls'][i]['panoramaObservation']['pixel']for i in ids],float)
                if len(ids)<4:continue
                for name,flag in [('EPNP',cv2.SOLVEPNP_EPNP),('SQPNP',cv2.SOLVEPNP_SQPNP),('ITERATIVE',cv2.SOLVEPNP_ITERATIVE)]:
                    try:
                        ok,r,t=cv2.solvePnP(xyz[ids],uv,K,None,flags=flag)
                        if ok:
                            rot=cv2.Rodrigues(r)[0];C=-rot.T@t.ravel();seeds.append((f'{face}-{name}',np.r_[Rotation.from_matrix(rot.T@FACES[face].T).as_rotvec(),C]))
                    except cv2.error as e:attempts.append(dict(seed=f'{face}-{name}',status='failed',error=str(e)))
        else:seeds=[('perturbation',seed)]
        opts=[]
        for name,p in seeds:
            o=least_squares(residual,p,args=(xyz,bearing,fit),loss='soft_l1',f_scale=.002,max_nfev=300);opts.append(o)
            if seed is None:attempts.append(dict(seed=name,status='refined',center=o.x[3:].tolist(),cost=float(o.cost)))
        if not opts:raise ValueError('No usable pinhole pose seed')
        return min(opts,key=lambda o:o.cost).x
    params=solve(points,bearings);rot=Rotation.from_rotvec(params[:3]).as_matrix();center=params[3:];prediction=(points-center)@rot;prediction/=np.linalg.norm(prediction,axis=1,keepdims=True);angles=np.degrees(np.arccos(np.clip(np.sum(prediction*bearings,axis=1),-1,1)))
    for i,c in enumerate(data['controls']):
        o=c['panoramaObservation'];v=prediction[i]@FACES[o['face']];uv=v[:2]/v[2]*focal+size/2;rows[i].update(panoramaObservation=o,projectedPanoramaPixel=uv.tolist(),panoramaResidualPixels=float(np.linalg.norm(uv-o['pixel'])),angularErrorDegrees=float(angles[i]),positivePanoramaDepth=bool(v[2]>0))
    samples=[];rng=np.random.default_rng(6392)
    for j in range(args.samples):
        xyz=np.array([triangulate(c,rng)['point']for c in data['controls']]);bs=[]
        for c in data['controls']:
            o=c['panoramaObservation'];uv=np.array(o['pixel'])+rng.normal(0,c['uncertaintyPixels']['panorama'],2);v=FACES[o['face']]@np.r_[(uv-size/2)/focal,1.];bs.append(v/np.linalg.norm(v))
        try:samples.append(solve(xyz,np.array(bs),params).tolist())
        except ValueError:pass
    samples=np.array(samples);svd=np.linalg.svd(points[fit]-points[fit].mean(0),compute_uv=False)
    output=dict(schemaVersion='local-garden-panorama-registration-1',status='manual_candidate_requires_independent_review',sceneId=data['sceneId'],sourceModel=str((base/'models'/str(mid)).relative_to(ROOT)),component=dict(selectedModelInMetrics=metrics['selectedModel'],usedModel=mid,registeredImages=rec.num_reg_images(),points3D=rec.num_points3D(),oldModel0RegisteredImages=pycolmap.Reconstruction(str(base/'models/0')).num_reg_images()),coordinateFrame=data['coordinateFrame'],absoluteScaleKnown=False,usesMeshControls=False,controls=str(args.controls.resolve().relative_to(ROOT)),controlsSha256=hashlib.sha256(args.controls.read_bytes()).hexdigest(),cameraCenterLocal=center.tolist(),panoramaToLocalRotation=rot.tolist(),rotationConvention='column local ray = panoramaToLocalRotation @ knownFaceYaw @ [(u-cx)/f,(v-cy)/f,1]',fitCount=len(fit),fitMedianAngularDegrees=float(np.median(angles[fit])),fitMaxAngularDegrees=float(angles[fit].max()),heldoutCount=len(held),heldoutMedianAngularDegrees=float(np.median(angles[held])),heldoutMaxAngularDegrees=float(angles[held].max()),controlSVD=svd.tolist(),initializationAttempts=attempts,correspondences=rows,sensitivity=dict(samples=len(samples),centerP05=np.quantile(samples[:,3:],.05,axis=0).tolist(),centerP95=np.quantile(samples[:,3:],.95,axis=0).tolist(),centerDisplacementP95LocalUnits=float(np.quantile(np.linalg.norm(samples[:,3:]-center,axis=1),.95)),caution='Only independent manual pixel perturbations; source camera calibration/geometry and panorama stitching held fixed. Arbitrary local units.'),sourceCameras=[dict(image=im.name,imageId=im.image_id,cameraId=im.camera_id,model=str(rec.cameras[im.camera_id].model),params=rec.cameras[im.camera_id].params.tolist(),camFromWorld=im.cam_from_world().matrix().tolist())for im in images.values()if im.name in {o['image']for c in data['controls']for o in c['videoObservations']}],limitations=['Local units/orientation only, never campus coordinates.','Manual corners and point identities require original-image review.','Triangulation in two views can have tiny residual but weak depth; ray angles and held-out video projections are retained.','Retain independent held-out objects; do not accept solely on fitted planar facade residual.'])
    output['poseAccepted']=False
    output['acceptancePolicy']='This experiment preserves a candidate only. Independent physical-object and multi-face review is in garden-panorama/review.json; no production pose is changed.'
    dump(args.output/'registration.json',output)
    font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',14)
    for face in sorted({c['panoramaObservation']['face']for c in data['controls']}):
        im=Image.open(PANO/f"scenes/{data['sceneId']}/l3/pano_{face}.png").convert('RGB');d=ImageDraw.Draw(im)
        for c,r in zip(data['controls'],rows):
            if c['panoramaObservation']['face']!=face:continue
            x,y=c['panoramaObservation']['pixel'];px,py=r['projectedPanoramaPixel'];color='#ffdb55'if c['role']=='fit'else'#66f0a3';d.ellipse((x-7,y-7,x+7,y+7),outline=color,width=3);d.line((px-10,py,px+10,py),fill='magenta',width=3);d.line((px,py-10,px,py+10),fill='magenta',width=3);d.text((x+10,y),c['id'],fill='red',font=font,stroke_width=1)
        im.resize((1280,1280)).save(args.output/f'panorama-{face}-controls.jpg')
    for name in sorted({o['image']for c in data['controls']for o in c['videoObservations']}):
        im=Image.open(base/'images'/name).convert('RGB');d=ImageDraw.Draw(im)
        for c,r in zip(data['controls'],rows):
            for o in r['videoProjections']:
                if o['image']!=name:continue
                x,y=o['pixel'];px,py=o['projection'];d.ellipse((x-3,y-3,x+3,y+3),outline='yellow');d.line((px-4,py,px+4,py),fill='magenta');d.line((px,py-4,px,py+4),fill='magenta');d.text((x+4,y),c['id'],fill='red',font=font)
        im.save(args.output/f'{name[:-4]}-controls.jpg')
    # Export original raw reconstruction in the same local frame for a viewer.
    rec.export_PLY(str(args.output/'source-local-sparse.ply'))
    print(json.dumps({k:v for k,v in output.items()if k not in ['correspondences','sourceCameras','panoramaToLocalRotation']},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
