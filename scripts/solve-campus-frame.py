#!/usr/bin/env python3
"""Solve a local orthonormal campus frame from observed COLMAP ground geometry.

No shear, old-scene coordinates, satellite roof-angle copying or exact scale.
Run with /data/miniconda3/envs/da3/bin/python; output is reviewable spatial data.
"""
from pathlib import Path
import json,math,runpy,numpy as np,pycolmap
ROOT=Path(__file__).resolve().parents[1];REF=ROOT/'reference/spatial-layout';D=ROOT/'artifacts/group-sfm/aerial-campus-coarse'
def dump(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
def main():
 runpy.run_path(str(REF/'probe-ground.py'),run_name='__main__')
 rec=pycolmap.Reconstruction(D/'models/0');ims={rec.images[i].name:rec.images[i] for i in rec.reg_image_ids()}
 g=json.loads((REF/'ground-probe.json').read_text());n=np.array(g['normal']);d=g['offset']
 def ray_plane(name,xy,height=0):
  im=ims[name];cam=rec.cameras[im.camera_id];p=np.asarray(xy,dtype=float);v=cam.cam_from_img(p);r=np.column_stack([v,np.ones(len(v))])@im.cam_from_world().matrix()[:,:3];c=im.projection_center();t=(height-d-c@n)/(r@n);return c+t[:,None]*r
 edge=ray_plane('aerial_f0002700.jpg',[[48,468],[1100,462]])
 south=edge[1]-edge[0];south-=n*(south@n);south/=np.linalg.norm(south);east=np.cross(n,south);east/=np.linalg.norm(east)
 uc=json.loads((D/'u-court-check.json').read_text());B=np.array(uc['rois'][0]['rawMedianXYZ']);L=np.array(uc['rois'][1]['rawMedianXYZ'])
 if (B-L)@east<0:south=-south;east=-east
 rotation=np.array([east,n,south]);assert np.linalg.det(rotation)>.999999
 origin=(B+L)/2;origin-=n*(origin@n+d)
 lat=36.617;meters_per_pixel=156543.03392804097*math.cos(math.radians(lat))/2**17
 sat_distance=np.linalg.norm(np.array([546,296])-np.array([467,286]))*meters_per_pixel
 raw_horizontal=np.linalg.norm((B-L)-n*((B-L)@n));scale=sat_distance/raw_horizontal
 translation=-scale*(rotation@origin)
 def campus(x):return scale*(np.asarray(x)@rotation.T)+translation
 controls={'ground':{'source':'reference/spatial-layout/ground-observations.json','planeNormalRaw':n.tolist(),'planeOffsetRaw':d,'candidatePoints':len(g['pointIds']),'inlierPoints':len(g['inlierIds']),'method':'RANSAC plane on observed ground-only image-region tracks, not roof gravity','rawResidualQuantiles':g['rawResidualQuantiles']},'horizontalAxis':{'image':'aerial_f0002700.jpg','pixels':[[48,468],[1100,462]],'kind':'visible long turf boundary on ground','rawRayPlanePoints':edge.tolist(),'rightHandedNoMirror':True,'orthogonalAxesOnly':True,'globalShearApplied':False},'scale':{'method':'Loose historical satellite inter-building separation prior after independent video ground orientation','satellitePixels':{'boxue':[546,296],'lizhi':[467,286]},'metersPerPixelApprox':meters_per_pixel,'priorSeparationMeters':sat_distance,'rawHorizontalAnchorSeparation':raw_horizontal,'uncertaintyFraction':0.15,'qualification':'Sparse visible-surface medians approximate building anchors; not measured courtyard centers. Historical roof parallax and source-date differences retained.'},'heldOut':{'status':'in_progress','qualification':'Initial frame published to unblock parallel geometry review; independent control checks and objects follow.'}}
 output={'schemaVersion':'campus-frame-1.0','status':'initial_ground_frame_review_required','sourceModel':'artifacts/group-sfm/aerial-campus-coarse/models/0','units':{'horizontal':'approximate meters','vertical':'approximate meters','scaleIsEstimated':True},'axes':{'x':'east, determined by field axis and independently identified Boxue east of Lizhi','y':'up, dominant observed ground plane normal','z':'south, orthogonal right-handed field axis','groundY':0,'origin':'ground projection of midpoint of the two U-building visible sparse anchors'},'transform':{'convention':'campus = scale * (rotation @ raw) + translation','rawToCampus':{'scale':float(scale),'rotation':rotation.tolist(),'translation':translation.tolist()}},'reliability':{'level':'review_required','groundOrientation':'observed-ground fit','scale':'loose prior, approximately +/-15%','noOldSceneCoordinates':True,'satelliteSlantCopied':False,'noGlobalShear':True,'limitations':['Ground regions contain a small number of non-ground or erroneous tracks; robust fit excludes their plane influence but raw residuals are retained.','Historical and aerial turf extents may differ; no historical turf dimension is imposed on the current video.','Initial spatial frame; object-specific ground/roof controls and held-out checks remain to be added.']},'controls':controls,'objects':[],'features':[],'debugAnchors':[{'id':'boxue-visible-anchor','raw':B.tolist(),'campus':campus(B).tolist()},{'id':'lizhi-visible-anchor','raw':L.tolist(),'campus':campus(L).tolist()}]}
 dump(ROOT/'src/data/reconstructed-frame.json',output);dump(REF/'frame-initial.json',output)
 runpy.run_path(str(REF/'check-ground-controls.py'),run_name='__main__')
 runpy.run_path(str(REF/'project-bar-buildings.py'),run_name='__main__')
 runpy.run_path(str(REF/'assemble-frame-objects.py'),run_name='__main__')
 print(json.dumps({'scale':scale,'rotation':rotation.tolist(),'translation':translation.tolist(),'determinant':float(np.linalg.det(rotation)),'anchors':output['debugAnchors']},indent=2))
if __name__=='__main__':main()
