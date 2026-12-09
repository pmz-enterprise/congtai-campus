#!/usr/bin/env python3
"""Orient an observed open mesh using explicitly selected photographed roof ROIs.

No largest-plane heuristic, metric scale, geographic placement, hole filling or
hidden geometry. Preview QEM is bounded and independently checked against raw.
"""
from pathlib import Path
import os
for var in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS']:os.environ[var]='4'
import argparse,json,math,time
import numpy as np
import cv2,open3d as o3d,pycolmap
from observed_glb import normalize_glb
from PIL import Image,ImageDraw,ImageFont

def dump(path,obj):path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=lambda x:x.item() if isinstance(x,np.generic) else str(x))+'\n')
def percentile(a):return dict(median=float(np.median(a)),p95=float(np.percentile(a,95)),p99=float(np.percentile(a,99)),maximum=float(np.max(a)))
def plane_svd(points):
 center=points.mean(0);_,_,vt=np.linalg.svd(points-center,full_matrices=False);n=vt[-1];return n,-float(n@center),center

def render_views(preview,out,font):
 # Software painter projection of the actual open triangles. These figures do not repair missing geometry.
 verts=np.asarray(preview.vertices);tris=np.asarray(preview.triangles);colors=np.asarray(preview.vertex_colors);facecolors=colors[tris].mean(1);facecenters=verts[tris].mean(1);normals=np.asarray(preview.triangle_normals);boxlow,boxhigh=np.percentile(verts,[1,99],axis=0);view_center=(boxlow+boxhigh)/2
 views=[('top',np.array([0.,1.,.001]),np.array([0.,0.,-1.])),('front-oblique',np.array([1.,.8,1.4]),np.array([0.,1.,0.])),('back-oblique',np.array([-1.,.7,-1.4]),np.array([0.,1.,0.])),('side',np.array([1.,.35,-.1]),np.array([0.,1.,0.]))]
 for name,eye,vertical in views:
  eye/=np.linalg.norm(eye);right=np.cross(vertical,eye);right/=np.linalg.norm(right);up=np.cross(eye,right);proj=(verts-view_center)@np.array([right,up,eye]).T;lo,hi=np.percentile(proj[:,:2],[.5,99.5],axis=0);wh=np.maximum(hi-lo,1e-5);scale=min(1100/wh[0],780/wh[1]);uvpix=np.empty((len(verts),2),np.int32);uvpix[:,0]=np.rint((proj[:,0]-(lo[0]+hi[0])/2)*scale+600).astype(np.int32);uvpix[:,1]=np.rint(-(proj[:,1]-(lo[1]+hi[1])/2)*scale+440).astype(np.int32);depth=proj[tris,2].mean(1);order=np.argsort(depth);canvas=np.full((900,1200,3),241,np.uint8);light=np.array([.4,.8,.35]);light/=np.linalg.norm(light);shade=.58+.42*np.abs(normals@light);fc=np.clip(facecolors*shade[:,None]*255,0,255).astype(np.uint8)
  for idx in order:
   tri=uvpix[tris[idx]]
   if tri[:,0].max()<0 or tri[:,0].min()>=1200 or tri[:,1].max()<0 or tri[:,1].min()>=900:continue
   cv2.fillConvexPoly(canvas,tri,tuple(int(x) for x in fc[idx]),lineType=cv2.LINE_AA)
  image=Image.fromarray(canvas);dr=ImageDraw.Draw(image);dr.rectangle((0,0,1200,65),fill='#15222b');dr.text((15,8),f'{name} | 观测开放网格，仅观测表面旋正；任意尺度',font=font,fill='white');image.save(out/f'mesh-{name}.png')


def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('folder',type=Path);parser.add_argument('--target-triangles',type=int,default=300000);parser.add_argument('--fit-only',action='store_true');parser.add_argument('--upright-only',action='store_true',help='Publish full-resolution rigidly oriented mesh and review images without QEM');args=parser.parse_args();o3d.utility.random.seed(4281);started=time.monotonic();folder=args.folder;stereo=folder/'stereo';out=stereo/'display-review';out.mkdir(exist_ok=True)
 spec=json.loads((stereo/'display-roof-rois.json').read_text());meshmeta=json.loads((stereo/'mesh-metrics.json').read_text());voxel=float(meshmeta['voxelLengthLocalUnits']);rec=pycolmap.Reconstruction(folder/'models/0');im=next(im for im in rec.images.values() if im.name==spec['referenceImage']);camera=rec.cameras[im.camera_id];pose=im.cam_from_world();R=pose.rotation.matrix();t=pose.translation;center=im.projection_center();cloud=o3d.io.read_point_cloud(str(stereo/'dense-consistent.ply'));points=np.asarray(cloud.points);pc=points@R.T+t;uv=camera.img_from_cam(pc);w,h=spec['imageSize'];valid=(pc[:,2]>0)&np.isfinite(uv).all(1)&(uv[:,0]>=0)&(uv[:,0]<w)&(uv[:,1]>=0)&(uv[:,1]<h);pixels=np.zeros((len(points),2),np.int64);pixels[valid]=np.floor(uv[valid]).astype(np.int64);zbuf=np.full((h,w),np.inf);np.minimum.at(zbuf,(pixels[valid,1],pixels[valid,0]),pc[valid,2]);visible=valid.copy();visible[valid]&=pc[valid,2]<=zbuf[pixels[valid,1],pixels[valid,0]]+voxel*2
 rng=np.random.default_rng(4281);patches=[];balanced=[]
 for roi in spec['rois']:
  mask=np.zeros((h,w),np.uint8);cv2.fillPoly(mask,[np.array(roi['polygonPixels'],np.int32)],1);sel=np.flatnonzero(visible&(mask[np.clip(pixels[:,1],0,h-1),np.clip(pixels[:,0],0,w-1)]>0));patches.append((roi,sel));take=rng.choice(sel,min(10000,len(sel)),replace=False);balanced.append(points[take])
 if any(len(sel)<100 for _,sel in patches):raise RuntimeError('One or more manually chosen roof ROIs have too few visible dense observations')
 balanced_points=np.concatenate(balanced);candidate=o3d.geometry.PointCloud(o3d.utility.Vector3dVector(balanced_points));_,indices=candidate.segment_plane(distance_threshold=voxel*1.5,ransac_n=3,num_iterations=3000,probability=.999);n,d,origin=plane_svd(balanced_points[indices]);
 if np.dot(n,center-origin)<0:n=-n;d=-d
 dense_normal=n.copy();dense_offset=d
 # Use tracks actually observed in this reference photo, avoiding dense points
 # that merely project through an unobserved hole into a roof polygon.
 observed=[];observed_ids=[];observed_patches=[]
 for roi in spec['rois']:
  selected=[];ids=[];poly=np.array(roi['polygonPixels'],np.float32)
  for pt in im.points2D:
   if pt.has_point3D() and cv2.pointPolygonTest(poly,tuple(pt.xy),False)>=0:
    pp=rec.points3D[pt.point3D_id]
    if pp.track.length()>=4 and pp.error<=1:
     selected.append(pp.xyz);ids.append(int(pt.point3D_id))
  if len(selected)<6:raise RuntimeError('Too few directly observed reliable roof features in a separated roof patch')
  observed.append(np.array(selected));observed_ids+=ids;observed_patches.append(dict(id=roi['id'],observedPointCount=len(selected)))
 observed_points=np.concatenate(observed);candidate=o3d.geometry.PointCloud(o3d.utility.Vector3dVector(observed_points));_,sparse_inliers=candidate.segment_plane(distance_threshold=voxel*1.5,ransac_n=3,num_iterations=5000,probability=.9999)
 weights=np.concatenate([np.full(len(pp),1/len(pp)) for pp in observed]);weights=weights[sparse_inliers];weights/=weights.sum();fitpoints=observed_points[sparse_inliers];origin=np.sum(fitpoints*weights[:,None],axis=0);_,_,vt=np.linalg.svd((fitpoints-origin)*np.sqrt(weights[:,None]),full_matrices=False);n=vt[-1];d=-float(n@origin)
 if np.dot(n,center-origin)<0:n=-n;d=-d
 dense_agreement=math.degrees(math.acos(float(np.clip(abs(n@dense_normal),-1,1))))
 for entry,pp in zip(observed_patches,observed):
  res=np.abs(pp@n+d);entry.update(inlierFraction=float(np.mean(res<voxel*1.5)),absolutePlaneResidualLocalUnits=percentile(res))
 # Rays through a deliberately chosen across-roof source-image line define display yaw.
 rays=camera.cam_from_img(np.array(spec['displayXAxisRoofLinePixels'],dtype=np.float64));rays=np.c_[rays,np.ones(len(rays))] if rays.shape[1]==2 else rays;rays=rays@R;dist=-(n@center+d)/(rays@n);roof_line=center+rays*dist[:,None];x=roof_line[1]-roof_line[0];x-=n*np.dot(x,n);x/=np.linalg.norm(x);z=np.cross(x,n);z/=np.linalg.norm(z);rotation=np.array([x,n,z]);translation=-rotation@origin;matrix=np.eye(4);matrix[:3,:3]=rotation;matrix[:3,3]=translation
 per=[]
 for roi,sel in patches:
  resid=np.abs(points[sel]@n+d);pc_roi=o3d.geometry.PointCloud(o3d.utility.Vector3dVector(points[sel]));_,local_idx=pc_roi.segment_plane(voxel*1.5,3,2000);pn,pd,po=plane_svd(points[sel][local_idx]);angle=math.degrees(math.acos(float(np.clip(abs(pn@n),-1,1))));per.append(dict(id=roi['id'],selectedDensePoints=len(sel),fitInlierFraction=float(np.mean(resid<voxel*1.5)),absolutePlaneResidualLocalUnits=percentile(resid),independentPatchNormalAngleDegrees=angle))
 report=dict(method='Manual visible white roof ROI projection + depth visibility + balanced RANSAC/SVD; camera-above sign; proper rigid display transform',referenceImage=spec['referenceImage'],referenceSeconds=spec['seconds'],roofROIs=spec['rois'],roofFit=dict(normalSource=n.tolist(),offsetSource=d,centroidSource=origin.tolist(),fitSource=f'Actual {spec["seconds"]:g}s reference-image multiview SIFT tracks inside manually selected white roof ROIs; track>=4, mean reprojection<=1px',observedSparseCandidates=len(observed_points),observedSparseInliers=len(sparse_inliers),observedPointIds=observed_ids,observedInlierPointIds=[observed_ids[i] for i in sparse_inliers],observedPatchDiagnostics=observed_patches,denseCrossCheckNormalAgreementDegrees=dense_agreement,denseBalancedCandidateCount=len(balanced_points),denseInlierCount=len(indices),distanceThresholdLocalUnits=voxel*1.5,cameraSignedHeightAboveRoofLocalUnits=float(n@center+d),patches=per),transformConvention='display_point = displayFromColmap[:3,:3] @ source_point + displayFromColmap[:3,3]',displayFromColmap=matrix.tolist(),rotationDeterminant=float(np.linalg.det(rotation)),scale=1,absoluteScaleKnown=False,georeferenced=False,yUp=True,originPolicy='Fitted roof centroid, roof Y=0; not ground level',yawPolicy='Across-roof photographed line, not north or any campus bearing',sourceMesh='observed-surfaces.ply',sourceMeshVertices=meshmeta['vertices'],sourceMeshTriangles=meshmeta['triangles'],sourceSurfacePolicy=meshmeta['surfacePolicy'])
 report['roofFit']['denseDiagnosticWarning']='Dense points merely projecting into a roof ROI can include occluded/incorrect-depth surfaces. Off-plane long tails are retained; no roof points or mesh surfaces have been corrected.'
 dump(stereo/'display-transform.json',report)
 photo=Image.open(folder/'images'/spec['referenceImage']).convert('RGB');draw=ImageDraw.Draw(photo);font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',26);colors=['#ffbc55','#55dfff','#b9ff5a']
 for (roi,sel),color in zip(patches,colors):
  draw.polygon([tuple(p) for p in roi['polygonPixels']],outline=color,width=5);draw.text(tuple(roi['polygonPixels'][0]),roi['id'],fill=color,font=font)
  for idx in sel[::max(1,len(sel)//500)]:
   if abs(points[idx]@n+d)<voxel*1.5:
    xx,yy=uv[idx];draw.ellipse((xx-1,yy-1,xx+1,yy+1),fill=color)
 draw.rectangle((0,h-65,w,h),fill='#15222b');draw.text((16,h-56),f'{spec["seconds"]:g}秒白屋面手选ROI拟合显示水平面；不含地理方向和米制尺度',font=font,fill='white');photo.save(out/'roof-roi-fit.jpg',quality=95)
 print(json.dumps(report['roofFit'],ensure_ascii=False,default=float),flush=True)
 if args.fit_only:return
 mesh=o3d.io.read_triangle_mesh(str(stereo/'observed-surfaces.ply'));mesh.transform(matrix);mesh.compute_vertex_normals()
 full_written=o3d.io.write_triangle_mesh(str(stereo/'observed-surfaces-upright.glb'),mesh,write_vertex_normals=True,write_vertex_colors=True)
 if full_written:normalize_glb(stereo/'observed-surfaces-upright.glb')
 report['uprightGLB']=dict(path='observed-surfaces-upright.glb',written=bool(full_written),vertices=len(mesh.vertices),triangles=len(mesh.triangles),geometryChanged=False,transformBaked=True)
 dump(stereo/'display-transform.json',report);print('Full upright GLB published',flush=True)
 if args.upright_only:
  render_views(mesh,out,font);return
 maximum_error=voxel*voxel
 # Global QEM can entirely erase tiny open islands at zero quadric cost.
 # Keep every component <=250 triangles unchanged, and decimate larger
 # connected surfaces independently so no component can disappear.
 labels,counts,_=mesh.cluster_connected_triangles();labels=np.asarray(labels);counts=np.asarray(counts);rawv=np.asarray(mesh.vertices);rawt=np.asarray(mesh.triangles);rawc=np.asarray(mesh.vertex_colors);small=counts<=250;preserved_small=int(counts[small].sum());big_total=int(counts[~small].sum());budget=max(int(args.target_triangles)-preserved_small,int((~small).sum())*4);boundary_weight=1e8
 def submesh(triangle_indices):
  vertex_ids,remap=np.unique(rawt[triangle_indices].reshape(-1),return_inverse=True);part=o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector(rawv[vertex_ids]),o3d.utility.Vector3iVector(remap.reshape(-1,3)));part.vertex_colors=o3d.utility.Vector3dVector(rawc[vertex_ids]);return part
 preview=submesh(np.flatnonzero(small[labels]))
 for label in np.flatnonzero(~small):
  part=submesh(np.flatnonzero(labels==label));target=max(4,round(budget*counts[label]/big_total));reduced=part.simplify_quadric_decimation(target,maximum_error=maximum_error,boundary_weight=boundary_weight);preview+=reduced
 preview.remove_duplicated_triangles();preview.remove_degenerate_triangles();preview.remove_unreferenced_vertices();preview.compute_vertex_normals()
 # Bidirectional vertex-to-surface distances; raw mesh is untouched.
 def distances(source_vertices,target_mesh):
  scene=o3d.t.geometry.RaycastingScene(nthreads=4);scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(target_mesh));return scene.compute_distance(o3d.core.Tensor(np.asarray(source_vertices,dtype=np.float32))).numpy()
 forward=distances(mesh.vertices,preview);backward=distances(preview.vertices,mesh)
 def boundary_points(m):
  tri=np.asarray(m.triangles);edges=np.concatenate([tri[:,[0,1]],tri[:,[1,2]],tri[:,[2,0]]]);edges.sort(1);edges,counts=np.unique(edges,axis=0,return_counts=True);edge=edges[counts==1];v=np.asarray(m.vertices);delta=v[edge[:,1]]-v[edge[:,0]];lengths=np.linalg.norm(delta,axis=1);counts=np.maximum(1,np.ceil(lengths/(voxel*.25)).astype(np.int64));which=np.repeat(np.arange(len(edge)),counts);starts=np.repeat(np.cumsum(counts)-counts,counts);fractions=(np.arange(counts.sum())-starts+.5)/counts[which];samples=v[edge[which,0]]+delta[which]*fractions[:,None];return np.concatenate([v[np.unique(edge)],samples]),len(edge)
 bp,be=boundary_points(mesh);sp,se=boundary_points(preview)
 from scipy.spatial import cKDTree
 bd=cKDTree(sp).query(bp,workers=4)[0];bd_back=cKDTree(bp).query(sp,workers=4)[0];boundary_upper=max(float(bd.max()),float(bd_back.max()))+voxel*.125
 result=dict(method='Component-preserving QEM preview; all <=250-triangle components unchanged; large components independently decimated with max quadric error voxel^2 and boundary weight 1e8; no hole filling',targetTriangles=args.target_triangles,vertices=len(preview.vertices),triangles=len(preview.triangles),maximumQuadricError=maximum_error,boundaryWeight=boundary_weight,sourceConnectedComponents=len(counts),unchangedSmallComponents=int(small.sum()),unchangedSmallComponentTriangles=preserved_small,sourceBoundaryEdges=be,previewBoundaryEdges=se,sourceVertexToPreviewSurfaceLocalUnits=percentile(forward),previewVertexToSourceSurfaceLocalUnits=percentile(backward),sourceBoundaryToSampledPreviewBoundaryLocalUnits=percentile(bd),previewBoundaryToSampledSourceBoundaryLocalUnits=percentile(bd_back),boundarySampleMaximumSpacingLocalUnits=voxel*.25,continuousBoundaryHausdorffUpperBoundLocalUnits=boundary_upper,voxelLengthLocalUnits=voxel,maximumSourceVertexDeviationInVoxels=float(forward.max()/voxel),p99SourceVertexDeviationInVoxels=float(np.percentile(forward,99)/voxel),absoluteScaleKnown=False,distanceQualification='Exhaustive vertex-to-surface distances plus uniformly sampled bidirectional boundary checks; not a proof of complete triangle-interior Hausdorff distance.',surfacePolicy='Simplifies only observed open triangles. No Poisson, hidden surfaces, filled missing walls or campus placement.')
 # Do not publish a preview whose geometric deviation exceeds two original fusion voxels.
 result['deviationGatePassed']=bool(forward.max()<=voxel*2 and backward.max()<=voxel*2 and boundary_upper<=voxel*2)
 if not result['deviationGatePassed']:
  dump(stereo/'preview-metrics.json',result);raise RuntimeError('QEM preview did not pass strict observed-surface/boundary deviation checks; original mesh retained')
 glb=stereo/'observed-surfaces-upright-preview.glb';o3d.io.write_triangle_mesh(str(glb),preview,write_vertex_normals=True,write_vertex_colors=True);normalize_glb(glb);o3d.io.write_triangle_mesh(str(stereo/'observed-surfaces-upright-preview.ply'),preview,write_ascii=False,write_vertex_normals=True,write_vertex_colors=True);result['previewGLB']=glb.name;result['elapsedSeconds']=time.monotonic()-started;dump(stereo/'preview-metrics.json',result)
 render_views(preview,out,font)
 print(json.dumps(result,ensure_ascii=False),flush=True)
if __name__=='__main__':main()
