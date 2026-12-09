#!/usr/bin/env python3
"""Calibrated CPU multiview plane sweep for forward-motion ground cameras.

Works in original selected COLMAP coordinates; no panorama pose, mesh or campus
building shape is used as a depth prior. Open gaps and failed depth are retained.
"""
from pathlib import Path
import argparse
import importlib.util
import json
import os
os.environ.setdefault('OMP_NUM_THREADS','4')
os.environ.setdefault('OPENBLAS_NUM_THREADS','2')
import cv2
import numpy as np
import pycolmap
import time

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('source_stereo',ROOT/'scripts/reconstruct-local-stereo.py')
source=importlib.util.module_from_spec(spec);spec.loader.exec_module(source)
cv2.setNumThreads(4)


def dump(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--segment',default='immersive-017')
    parser.add_argument('--output',type=Path,default=ROOT/'artifacts/detailed-reconstruction/garden-b-stereo/plane-sweep-017')
    parser.add_argument('--width',type=int,default=640)
    parser.add_argument('--views',type=int,default=12)
    parser.add_argument('--depths',type=int,default=112)
    args=parser.parse_args();started=time.monotonic();out=args.output;out.mkdir(parents=True,exist_ok=True)
    folder=ROOT/'artifacts/local-sfm-v1'/args.segment
    metrics=json.load(open(folder/'metrics.json'));model_id=metrics['selectedModel']
    rec=pycolmap.Reconstruction(folder/'models'/str(model_id))
    time_by_name={k['image']:k['seconds'] for k in json.load(open(folder/'keyframes.json'))}
    cams=sorted([source.camera_info(rec,i) for i in rec.images.values()],key=lambda c:time_by_name[c['name']])
    cache={}
    def load(cam):
        if cam['name'] in cache:return cache[cam['name']]
        factor=args.width/cam['size'][0];size=(args.width,round(cam['size'][1]*factor));K=cam['K'].copy();K[:2]*=factor
        image=cv2.resize(cv2.imread(str(folder/'images'/cam['name'])),size,interpolation=cv2.INTER_AREA)
        mx,my=cv2.initUndistortRectifyMap(K,cam['dist'],np.eye(3),K,size,cv2.CV_32FC1)
        image=cv2.remap(image,mx,my,cv2.INTER_LINEAR)
        valid=(mx>=2)&(mx<size[0]-2)&(my>=2)&(my<size[1]-2)
        mask=folder/'masks'/(cam['name']+'.png')
        if mask.exists():
            m=cv2.resize(cv2.imread(str(mask),0),size,interpolation=cv2.INTER_NEAREST)
            valid&=cv2.remap(m,mx,my,cv2.INTER_NEAREST)>0
        gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY).astype(np.float32)
        cache[cam['name']]={'image':image,'gray':gray,'valid':valid,'K':K,'size':size}
        return cache[cam['name']]
    chosen=[cams[i] for i in np.unique(np.linspace(0,len(cams)-1,args.views).round().astype(int))]
    maps=[];records=[]
    for index,cam in enumerate(chosen):
        ref=load(cam);gray=ref['gray'];h,w=gray.shape
        choices=[]
        for other in cams:
            delta=abs(time_by_name[other['name']]-time_by_name[cam['name']])
            if delta<.3 or delta>5:continue
            common=cam['points']&other['points']
            if len(common)<160:continue
            xyz=np.array([rec.points3D[i].xyz for i in common]);a=cam['center']-xyz;b=other['center']-xyz
            angle=float(np.median(np.degrees(np.arccos(np.clip(np.sum(a*b,axis=1)/(np.linalg.norm(a,axis=1)*np.linalg.norm(b,axis=1)),-1,1)))))
            R=other['R']@cam['R'].T
            rotation=float(np.degrees(np.arccos(np.clip((np.trace(R)-1)/2,-1,1))))
            if not .8<angle<10 or rotation>30:continue
            choices.append((len(common)*np.exp(-abs(angle-3)/4),other,angle,rotation,len(common)))
        selected=[]
        # Distinct source frames; retain temporal diversity within overlap.
        for choice in sorted(choices,key=lambda x:-x[0]):
            if all(abs(time_by_name[choice[1]['name']]-time_by_name[c[1]['name']])>.5 for c in selected):selected.append(choice)
            if len(selected)==3:break
        record={'source':cam['name'],'seconds':time_by_name[cam['name']],
                'neighbors':[{'image':c[1]['name'],'medianSparseRayAngleDegrees':c[2],'rotationDegrees':c[3],'sharedSparsePoints':c[4]} for c in selected]}
        records.append(record)
        if len(selected)<2:record['status']='insufficient_independent_neighbors';continue
        pts=np.array([rec.points3D[i].xyz for i in cam['points']]);z=(pts@cam['R'].T+cam['t'])[:,2];z=z[z>0]
        near,far=np.percentile(z,[3,92]);near=max(near*.8,.01);far=far*1.15
        depth_samples=1/np.linspace(1/near,1/far,args.depths)
        yy,xx=np.mgrid[:h,:w];rays=np.stack((xx,yy,np.ones_like(xx)),axis=-1)@np.linalg.inv(ref['K']).T
        mean=cv2.boxFilter(gray,-1,(7,7));var=cv2.boxFilter(gray*gray,-1,(7,7))-mean*mean
        volume=[]
        for depth in depth_samples:
            scores=[]
            refxyz=rays*depth
            for _,other,*_ in selected:
                target=load(other);R=other['R']@cam['R'].T;t=other['t']-R@cam['t']
                p=refxyz@R.T+t;uv=p@target['K'].T
                u=(uv[:,:,0]/uv[:,:,2]).astype(np.float32);v=(uv[:,:,1]/uv[:,:,2]).astype(np.float32)
                warped=cv2.remap(target['gray'],u,v,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
                good=(p[:,:,2]>0)&(u>3)&(u<w-4)&(v>3)&(v<h-4)&(cv2.remap(target['valid'].astype(np.uint8),u,v,cv2.INTER_NEAREST)>0)
                mean2=cv2.boxFilter(warped,-1,(7,7));var2=cv2.boxFilter(warped*warped,-1,(7,7))-mean2*mean2
                covariance=cv2.boxFilter(gray*warped,-1,(7,7))-mean*mean2
                ncc=np.clip(covariance/np.sqrt(np.maximum(var*var2,1e-6)),-1,1)
                good&=cv2.boxFilter(good.astype(np.float32),-1,(7,7))>.95
                ncc[~good]=-1;scores.append(ncc)
            # Each depth needs two different actual source images, not two
            # samples from one frame. Best-two mean tolerates one occlusion.
            scores=np.sort(np.stack(scores),axis=0)
            volume.append(np.mean(scores[-2:],axis=0))
        volume=np.stack(volume);best_index=np.argmax(volume,axis=0);best=np.max(volume,axis=0)
        competitor=volume.copy()
        for shift in range(-2,3):
            idx=best_index+shift;ok=(idx>=0)&(idx<args.depths);competitor[np.clip(idx,0,args.depths-1),yy,xx]=np.where(ok,-1,competitor[np.clip(idx,0,args.depths-1),yy,xx])
        second=np.max(competitor,axis=0)
        valid=ref['valid']&(var>20)&(best>.85)&(best-second>.025)&(best_index>0)&(best_index<args.depths-1)
        depth=np.where(valid,depth_samples[best_index],0).astype(np.float32)
        np.savez_compressed(out/f'view-{index:02d}.npz',depth=depth,K=ref['K'],R=cam['R'],t=cam['t'],source=cam['name'],score=best,margin=best-second)
        cv2.imwrite(str(out/f'view-{index:02d}-left.jpg'),ref['image'],[cv2.IMWRITE_JPEG_QUALITY,95])
        maps.append({'index':index,'cam':cam,'depth':depth,'rays':rays,'rgb':cv2.cvtColor(ref['image'],cv2.COLOR_BGR2RGB),'K':ref['K']})
        record.update(status='photometric_depth_candidates',depthRangeLocalUnits=[float(near),float(far)],candidatePixels=int(valid.sum()))
        print(cam['name'],record['candidatePixels'],flush=True)
    xyz_list=[];rgb_list=[];fused=[]
    for m in maps:
        depth=m['depth'];valid=depth>0;valid[1::2,:]=False;valid[:,1::2]=False;v,u=np.nonzero(valid)
        xyz_cam=m['rays'][v,u]*depth[v,u,None];cam=m['cam'];xyz=(xyz_cam-cam['t'])@cam['R']
        agreement=np.zeros(len(xyz),np.uint8)
        for other in maps:
            if other is m:continue
            tc=other['cam'];p=xyz@tc['R'].T+tc['t'];uv=p@other['K'].T
            ij=np.rint(uv[:,:2]/np.maximum(uv[:,2:],1e-8)).astype(int);h,w=other['depth'].shape
            inside=(p[:,2]>0)&(ij[:,0]>=0)&(ij[:,0]<w)&(ij[:,1]>=0)&(ij[:,1]<h)
            expected=np.zeros(len(xyz));expected[inside]=other['depth'][ij[inside,1],ij[inside,0]]
            agreement+=inside&(expected>0)&(np.abs(expected-p[:,2])<.035*p[:,2])
        good=agreement>=2;xyz_list.append(xyz[good]);rgb_list.append(m['rgb'][v[good],u[good]])
        consistent=np.zeros_like(depth);consistent[v[good],u[good]]=depth[v[good],u[good]]
        path=out/f'pair-{m["index"]:02d}-consistent.npz'
        np.savez_compressed(path,depth=consistent,K=m['K'],R=cam['R'],t=cam['t'],source=cam['name'],agreement=agreement)
        cv2.imwrite(str(out/f'pair-{m["index"]:02d}-left.jpg'),cv2.cvtColor(m['rgb'],cv2.COLOR_RGB2BGR),[cv2.IMWRITE_JPEG_QUALITY,95])
        fused.append({'source':cam['name'],'photometricCandidatePixels':int((depth>0).sum()),'crossViewConsistentPoints':int(good.sum())})
    xyz=np.concatenate(xyz_list) if xyz_list else np.empty((0,3));rgb=np.concatenate(rgb_list) if rgb_list else np.empty((0,3),np.uint8)
    if len(xyz):source.ply(out/'dense-consistent.ply',xyz,rgb)
    report={'status':'dense_observations' if len(xyz) else 'no_consistent_dense_points','segmentId':args.segment,'selectedModel':model_id,
            'method':'Original calibrated undistorted camera CPU inverse-depth plane sweep; best-two independent-view 7x7 NCC, uniqueness and >=2 other depth map consistency',
            'settings':{'width':args.width,'depthSamples':args.depths,'views':args.views,'minimumNcc':.85,'minimumNccMargin':.025,'depthRelativeTolerance':.035},
            'minimumIndependentDepthChecks':2,'depthRelativeTolerance':.035,'coordinateSystem':metrics['coordinateSystem'],'absoluteScaleKnown':False,
            'sourceModel':str((folder/'models'/str(model_id)).relative_to(ROOT)),'views':records,'crossViewResults':fused,'consistentPoints':len(xyz),
            'elapsedSeconds':time.monotonic()-started,'limitations':'Observed textured surface fragments only. No panorama depth, mesh prior, hole filling, hidden geometry or global campus alignment.'}
    dump(out/'metrics.json',report);print(json.dumps({k:v for k,v in report.items() if k not in ['views','crossViewResults']},ensure_ascii=False),flush=True)


if __name__=='__main__':main()
