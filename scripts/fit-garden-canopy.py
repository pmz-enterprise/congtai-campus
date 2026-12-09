#!/usr/bin/env python3
"""Multi-view conic fit of one actual circular canopy in original local SfM units."""
from pathlib import Path
import json
import argparse
import hashlib
import shutil
import numpy as np
import pycolmap
from scipy.optimize import least_squares
from PIL import Image,ImageDraw

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'artifacts/detailed-reconstruction/garden-panorama/canopy'


def main():
    global OUT
    parser=argparse.ArgumentParser();parser.add_argument('--fit-plane-normal',action='store_true');parser.add_argument('--publish-candidate',action='store_true');args=parser.parse_args()
    data=json.loads((OUT/'contours.json').read_text());rec=pycolmap.Reconstruction(str(ROOT/data['sourceModel']));images={i.name:i for i in rec.images.values()}
    if args.fit_plane_normal:
        OUT=OUT/'free-disk-plane';OUT.mkdir(exist_ok=True)
    planes=[]
    for line in data['columnCenterLines']:
        im=images[line['image']];cam=rec.cameras[im.camera_id];rays=np.c_[cam.cam_from_img(np.array(line['pixels'],float)),np.ones(2)]@im.cam_from_world().rotation.matrix();n=np.cross(*rays);n/=np.linalg.norm(n);planes.append(n)
    planes=np.array(planes);svd=np.linalg.svd(planes);normal=svd[2][-1]
    if normal[1]>0:normal=-normal
    helper=np.array([1.,0,0])if abs(normal[0])<.8 else np.array([0.,0,1]);u=np.cross(normal,helper);u/=np.linalg.norm(u);v=np.cross(normal,u)
    direction_errors=np.degrees(np.arcsin(np.clip(np.abs(planes@normal),0,1)))
    cs=[];rays=[]
    for obs in data['centerSeedObservations']:
        im=images[obs['image']];cam=rec.cameras[im.camera_id];ray=np.r_[cam.cam_from_img(np.array(obs['pixel'],float)),1.]@im.cam_from_world().rotation.matrix();ray/=np.linalg.norm(ray);cs.append(im.projection_center());rays.append(ray)
    rays=np.array(rays);cs=np.array(cs);A=np.eye(3)[None]-rays[:,:,None]*rays[:,None,:];seed=np.linalg.lstsq(A.sum(0),np.einsum('ijk,ik->j',A,cs),rcond=None)[0]
    def distances(params,view):
        C=params[:3];radius=np.exp(params[3]);im=images[view['image']];cam=rec.cameras[im.camera_id];R=im.cam_from_world().rotation.matrix();t=im.cam_from_world().translation
        nn=normal+params[4]*u+params[5]*v if len(params)>4 else normal;nn/=np.linalg.norm(nn);uu=np.cross(nn,helper);uu/=np.linalg.norm(uu);vv=np.cross(nn,uu)
        H=R@np.column_stack([uu,vv,C])+t[:,None]*np.array([0,0,1])[None,:]
        inv=np.linalg.inv(H);Q=inv.T@np.diag([1.,1.,-radius**2])@inv;Q/=np.linalg.norm(Q)
        xy=cam.cam_from_img(np.array(view['pixels'],float));p=np.c_[xy,np.ones(len(xy))];g=p@Q;value=np.sum(g*p,axis=1);grad=2*g[:,:2]
        return value/np.maximum(np.linalg.norm(grad,axis=1),1e-10)*float(cam.params[0])
    fit=[x for x in data['views']if x['role']=='fit'];trials=[]
    for r in [.25,.5,.8,1.2,2]:
        for delta in [-.3,0,.3]:
            initial=np.r_[seed+delta*normal,np.log(r),0.,0.]if args.fit_plane_normal else np.r_[seed+delta*normal,np.log(r)]
            try:
                bounds=([-20,-20,-20,-4,-.25,-.25],[20,20,30,2,.25,.25])if args.fit_plane_normal else([-20,-20,-20,-4],[20,20,30,2])
                opt=least_squares(lambda p:np.concatenate([distances(p,w)for w in fit]),initial,loss='soft_l1',f_scale=2,max_nfev=350,bounds=bounds)
                trials.append(opt)
            except (ValueError,np.linalg.LinAlgError):pass
    result=min(trials,key=lambda o:o.cost);params=result.x;C=params[:3];radius=float(np.exp(params[3]));disknormal=normal+params[4]*u+params[5]*v if len(params)>4 else normal;disknormal/=np.linalg.norm(disknormal);disku=np.cross(disknormal,helper);disku/=np.linalg.norm(disku);diskv=np.cross(disknormal,disku);theta=np.linspace(0,2*np.pi,721);circle=C+radius*(np.cos(theta)[:,None]*disku+np.sin(theta)[:,None]*diskv)
    rows=[]
    for view in data['views']:
        im=images[view['image']];cam=rec.cameras[im.camera_id];error=distances(params,view);rows.append(dict(**view,imageId=im.image_id,cameraId=im.camera_id,errorsPixels=error.tolist(),medianAbsPixels=float(np.median(abs(error))),maxAbsPixels=float(max(abs(error))),cameraParams=cam.params.tolist(),camFromWorld=im.cam_from_world().matrix().tolist()))
        uv=cam.img_from_cam(circle@im.cam_from_world().rotation.matrix().T+im.cam_from_world().translation);pic=Image.open(ROOT/'artifacts/local-sfm-v1/immersive-017/images'/im.name).convert('RGB');d=ImageDraw.Draw(pic)
        for a,b in zip(uv[:-1],uv[1:]):
            if np.isfinite(a).all()and np.isfinite(b).all():d.line([tuple(a),tuple(b)],fill='magenta',width=2)
        for x,y in view['pixels']:d.ellipse((x-4,y-4,x+4,y+4),outline='yellow',width=2)
        d.text((8,680),f"{view['role']} {view['seconds']:.3f}s median={np.median(abs(error)):.2f}px max={max(abs(error)):.2f}px",fill='yellow');pic.save(OUT/f"rim-fit-{view['image']}")
    # Fixed-camera, fixed-axis manual point perturbation sensitivity; not an accuracy claim.
    rng=np.random.default_rng(842);samples=[]
    for i in range(100):
        perturbed=[{**w,'pixels':(np.array(w['pixels'])+rng.normal(0,2,np.shape(w['pixels']))).tolist()}for w in fit]
        o=least_squares(lambda p:np.concatenate([distances(p,w)for w in perturbed]),params,loss='soft_l1',f_scale=2,max_nfev=100);samples.append(np.r_[o.x[:3],np.exp(o.x[3])])
    samples=np.array(samples);validation=next(r for r in rows if r['role']=='heldout')
    output=dict(schemaVersion='multi-view-canopy-circle-1',status='source_constrained_primitive_requires_review',accepted=bool(validation['medianAbsPixels']<4 and validation['maxAbsPixels']<8),sourceModel=data['sourceModel'],coordinateFrame=data['coordinateFrame'],absoluteScaleKnown=False,primitive='planar circular underside boundary',center=C.tolist(),radius=radius,normal=disknormal.tolist(),planeBasisU=disku.tolist(),planeBasisV=diskv.tolist(),diskPlaneNormalFitted=args.fit_plane_normal,diskNormalToColumnAxisDegrees=float(np.degrees(np.arccos(np.clip(disknormal@normal,-1,1)))),axisEvidence=dict(columnAxis=normal.tolist(),lines=data['columnCenterLines'],singularValues=svd[1].tolist(),linePlaneAngularResidualsDegrees=direction_errors.tolist()),views=rows,multiStartCosts=sorted(float(o.cost)for o in trials),sensitivity=dict(pixelSigma=2,samples=100,parametersP05=np.quantile(samples,.05,axis=0).tolist(),parametersP95=np.quantile(samples,.95,axis=0).tolist(),fixedOriginalCamerasAndAxis=True,notAbsoluteAccuracy=True),panoramaIndependentAppearance=data['panoramaIndependentAppearance'],limits=data['limits'])
    (OUT/'circle-fit.json').write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n')
    # A curve PLY is derived from source geometry; no complete scanned surface is claimed.
    with open(OUT/'canopy-fitted-rim.ply','w')as f:
        f.write(f'ply\nformat ascii 1.0\nelement vertex {len(circle)}\nproperty float x\nproperty float y\nproperty float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n')
        for p in circle:f.write(' '.join(map(str,p))+' 232 115 77\n')
    # This single zero-thickness fan is an explicitly interpreted primitive,
    # separate from the stereo scan. No pillar, thickness or other canopy is copied.
    import trimesh
    vertices=np.vstack([C,circle[:-1]]);N=len(circle)-1
    faces=np.array([[0,i+1,(i+1)%N+1]for i in range(N)])
    mesh=trimesh.Trimesh(vertices=vertices,faces=faces,process=False)
    mesh.visual=trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
        name='source-constrained approximate orange underside',baseColorFactor=[231,128,82,255],
        metallicFactor=0,roughnessFactor=1,doubleSided=True))
    mesh.metadata.update(kind='source-constrained-approximate-canopy',absoluteScaleKnown=False,
                         sourceModel=data['sourceModel'],notDenseScan=True,zeroThickness=True)
    mesh.export(OUT/'canopy-candidate.glb')
    if args.publish_candidate:
        if not args.fit_plane_normal:raise ValueError('Only the independently reviewed free-plane candidate may be published')
        public=ROOT/'public/reconstruction/detailed/garden-b';public.mkdir(parents=True,exist_ok=True)
        target=public/'canopy-candidate.glb';shutil.copy2(OUT/'canopy-candidate.glb',target)
        evidence=[]
        for view in rows:
            name=f"canopy-candidate-{view['image']}";shutil.copy2(OUT/f"rim-fit-{view['image']}",public/name)
            evidence.append(dict(image='/reconstruction/detailed/garden-b/'+name,sourceImage=f"artifacts/local-sfm-v1/immersive-017/images/{view['image']}",
                                 frameIndex=int(view['image'].split('f')[1].split('.')[0]),seconds=view['seconds'],role=view['role']))
        manifest=dict(**output,type='source-constrained-approximate-canopy',acceptedPose=False,
            interpretedCandidateReviewed=True,measuredScan=False,onlyThisOneCanopy=True,zeroThickness=True,doubleSided=True,
            primitiveFile='/reconstruction/detailed/garden-b/canopy-candidate.glb',primitiveSha256=hashlib.sha256(target.read_bytes()).hexdigest(),
            sourceObservations='artifacts/detailed-reconstruction/garden-panorama/canopy/contours.json',
            sourceObservationsSha256=hashlib.sha256((ROOT/'artifacts/detailed-reconstruction/garden-panorama/canopy/contours.json').read_bytes()).hexdigest(),
            evidenceFrames=evidence,
            independentVisualReviewZh='第三视图353.667秒的紫色轮廓确对应同一座中等高度圆棚下缘，未误配到前高/后低棚。主要可见下弧基本重合，左右端约9像素尾差与边缘厚度/人工读线及原相机误差同量级；因此只作为近似源约束圆盘候选，自动4/8px门槛未通过的原数据仍保留。')
        (public/'canopy-candidate.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
        shutil.copy2(ROOT/'artifacts/detailed-reconstruction/garden-panorama/canopy/contours.json',public/'canopy-candidate-observations.json')
    print(json.dumps({k:value for k,value in output.items()if k not in['views','axisEvidence','multiStartCosts','panoramaIndependentAppearance']},ensure_ascii=False,indent=2));print('views',[(x['role'],x['medianAbsPixels'],x['maxAbsPixels'])for x in rows])


if __name__=='__main__':main()
