#!/usr/bin/env python3
"""Publish cropped open observed surfaces, with measured QEM preview error.

Crop requires all three original triangle vertices within the stated campus ROI.
No cutting caps, completion, Poisson surface, ICP or procedural mesh is used.
"""
import os
os.environ.setdefault('OMP_NUM_THREADS','4')
os.environ.setdefault('OPENBLAS_NUM_THREADS','2')
from pathlib import Path
import json
import hashlib
import sys
import numpy as np
import open3d as o3d

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from observed_glb import normalize_glb
OUT=ROOT/'artifacts/detailed-reconstruction/boxue'
PUBLIC=ROOT/'public/reconstruction/detailed/boxue'


def digest(path):
    h=hashlib.sha256()
    with path.open('rb')as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def stats(values):
    v=np.asarray(values)
    return {'count':len(v),'median':float(np.median(v)),'p95':float(np.percentile(v,95)),
       'p99':float(np.percentile(v,99)),'maximum':float(v.max())}


def main():
    PUBLIC.mkdir(parents=True,exist_ok=True)
    alignment=json.load(open(OUT/'alignment.json'))
    if alignment['status']!='accepted-for-local-observed-surface-review':raise ValueError('Unaccepted alignment')
    source=OUT/'observed-surfaces-campus.ply';mesh=o3d.io.read_triangle_mesh(str(source))
    xyz=np.asarray(mesh.vertices);triangles=np.asarray(mesh.triangles)
    lo=np.array([10,-1,-33]);hi=np.array([57,22,29])
    inside=((xyz>=lo)&(xyz<=hi)).all(1)
    keep=inside[triangles].all(1)
    cropped=o3d.geometry.TriangleMesh(mesh)
    cropped.remove_triangles_by_mask(~keep);cropped.remove_unreferenced_vertices()
    o3d.io.write_triangle_mesh(str(OUT/'observed-surfaces-campus-crop.ply'),cropped,write_ascii=False,write_vertex_normals=True,write_vertex_colors=True)
    print('crop',len(cropped.vertices),len(cropped.triangles),flush=True)
    # Preserve tiny disconnected observations, which an unconstrained whole
    # mesh QEM pass can delete even when its bulk p95 distance looks good.
    labels,counts,_=cropped.cluster_connected_triangles();labels=np.asarray(labels);counts=np.asarray(counts)
    tiny=counts[labels]<500
    preserved=o3d.geometry.TriangleMesh(cropped);preserved.remove_triangles_by_mask(~tiny);preserved.remove_unreferenced_vertices()
    preview=o3d.geometry.TriangleMesh(preserved)
    source_vertices=np.asarray(cropped.vertices);source_normals=np.asarray(cropped.vertex_normals);source_colors=np.asarray(cropped.vertex_colors)
    source_triangles=np.asarray(cropped.triangles)
    major_total=int((~tiny).sum())
    for label in np.flatnonzero(counts>=500):
        faces=source_triangles[labels==label]
        used,index=np.unique(faces,return_inverse=True)
        component=o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector(source_vertices[used]),o3d.utility.Vector3iVector(index.reshape(-1,3)))
        component.vertex_colors=o3d.utility.Vector3dVector(source_colors[used])
        component.vertex_normals=o3d.utility.Vector3dVector(source_normals[used])
        target=max(32,int(120000*len(faces)/major_total))
        preview+=component.simplify_quadric_decimation(target_number_of_triangles=target,maximum_error=.01,boundary_weight=10)
    print('QEM',len(preview.vertices),len(preview.triangles),flush=True)
    # Surface-to-surface validation uses original observed triangles rather than
    # another simplified result or a point-to-vertex approximation.
    o3d.utility.random.seed(42)
    checks=[]
    for name,query,target in [('original-crop-to-preview',cropped,preview),('preview-to-original-crop',preview,cropped)]:
        samples=query.sample_points_uniformly(number_of_points=60000)
        scene=o3d.t.geometry.RaycastingScene(nthreads=4)
        scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(target))
        distances=scene.compute_distance(o3d.core.Tensor(np.asarray(samples.points).astype(np.float32)),nthreads=4).numpy()
        checks.append({'direction':name,'samplePolicy':'Uniform original triangle area, seed42; point to actual target triangles',
                       'distanceMetres':stats(distances)})
    # Keep the observed original crop if simplification materially alters it.
    accepted=all(c['distanceMetres']['p95']<=.10 and c['distanceMetres']['maximum']<=.50 for c in checks)
    published=preview if accepted else cropped
    glb=PUBLIC/'observed-surfaces.glb';ply=PUBLIC/'observed-surfaces.ply'
    o3d.io.write_triangle_mesh(str(ply),published,write_ascii=False,write_vertex_normals=True,write_vertex_colors=True)
    o3d.io.write_triangle_mesh(str(glb),published,write_vertex_normals=True,write_vertex_colors=True)
    normalize_glb(glb)
    intermediate=glb.with_name(glb.stem+'-open3d-original.glb')
    if intermediate.exists():
        archived=OUT/f'web-intermediate-open3d-{digest(intermediate)[:12]}.glb'
        intermediate.replace(archived)
    packaging=glb.with_suffix('.packaging.json')
    if packaging.exists():packaging.replace(OUT/'web-preview.packaging.json')
    dense_source=OUT/'dense-consistent-campus.ply';dense=o3d.io.read_point_cloud(str(dense_source))
    points=np.asarray(dense.points);mask=((points>=lo)&(points<=hi)).all(1)
    crop_dense=dense.select_by_index(np.flatnonzero(mask))
    reduced=crop_dense.voxel_down_sample(.10)
    point_path=PUBLIC/'qualified-points.ply';o3d.io.write_point_cloud(str(point_path),reduced,write_ascii=False)
    manifest={'schemaVersion':1,'id':'boxue-local009-observed','name':'博学楼局部实景观测表面',
       'title':'博学楼 · 局部实景观测表面','frame':'campus',
       'mesh':'/reconstruction/detailed/boxue/observed-surfaces.glb',
       'bounds':[np.asarray(published.vertices).min(0).tolist(),np.asarray(published.vertices).max(0).tolist()],
       'sourceRefs':['aerial:49-55.64','aerial:50','aerial:52','aerial:54','local-sfm:aerial-009','dense-stereo:aerial-009'],
       'observations':'artifacts/detailed-reconstruction/boxue/measurement.json',
       'alignment':'artifacts/detailed-reconstruction/boxue/alignment.json',
       'sourceModel':alignment['sourceModel'],'globalModel':alignment['targetModel'],
       'sourceTransform':alignment['sourceTransform'],'localToCampus':alignment['localToCampus'],
       'alignmentStatus':alignment['status'],'coordinateSystem':'Same campus frame as reconstructed-frame.json; do not apply another transform',
       'units':'Approximate metres, uniform global scale still +/-15%',
       'sourceRawMesh':'artifacts/local-sfm-v1/aerial-009/stereo/observed-surfaces.ply',
       'sourceCampusMesh':str(source.relative_to(ROOT)),'sourceCampusMeshSha256':digest(source),
       'crop':{'minimum':lo.tolist(),'maximum':hi.tolist(),'trianglePolicy':'All three original triangle vertices inside ROI; no clipping caps',
          'originalVertices':len(mesh.vertices),'originalTriangles':len(mesh.triangles),
          'retainedVertices':len(cropped.vertices),'retainedTriangles':len(cropped.triangles)},
       'preview':{'method':'Open3D quadric edge collapse, boundary_weight10, maximum quadric error .01',
           'targetMajorTriangles':120000,'tinyComponentTriangleThreshold':500,'preservedTinyTriangles':int(tiny.sum()),
           'majorComponentsSimplifiedSeparately':int((counts>=500).sum()),
           'candidateTriangles':len(preview.triangles),'candidateVertices':len(preview.vertices),
           'accepted':accepted,'surfaceDistanceChecks':checks,'vertices':len(published.vertices),'triangles':len(published.triangles),
           'colours':'Source vertex colours averaged by QEM; not a new texture or image projection',
           'meshUrl':'/reconstruction/detailed/boxue/observed-surfaces.glb',
           'meshPlyUrl':'/reconstruction/detailed/boxue/observed-surfaces.ply','glbSha256':digest(glb),'plySha256':digest(ply)},
       'points':{'sourcePoints':len(points),'cropPoints':len(crop_dense.points),'voxelSizeMetres':.10,
           'publishedVoxelCentroids':len(reduced.points),'method':'0.10 m voxel centroid reduction, no random point sampling',
           'url':'/reconstruction/detailed/boxue/qualified-points.ply','sha256':digest(point_path)},
       'validation':{'heldOutTrack3dMetres':alignment['heldOutDifferentTrackResidualMetres'],
          'independentViews':alignment['independentSourceViewReprojection'],
          'alignmentReport':'artifacts/detailed-reconstruction/boxue/alignment.json',
          'fullMeshExportReport':'artifacts/detailed-reconstruction/boxue/export-validation.json'},
       'limitationsZh':['原观测表面开放、树后和背面缺失，裁剪与QEM不会补洞。',
          '局部点/面含被观察到的树木、地面和相邻表面，不表示完整建筑实体。',
          '全分辨率2,802,975面原campus PLY/GLB保留artifacts；web文件仅是明确ROI的观测简化。',
          '10厘米体素输出代表每体素质心，不是全部原始点，原1,313,468一致点保留。']}
    (PUBLIC/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    (OUT/'web-export.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print('published',accepted,len(published.triangles),'points',len(reduced.points),checks,flush=True)


if __name__=='__main__':main()
