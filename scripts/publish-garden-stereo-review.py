#!/usr/bin/env python3
"""Audit/publish original-coordinate observed garden surfaces and source views."""
from pathlib import Path
import argparse
import json
import hashlib
import os
os.environ.setdefault('OMP_NUM_THREADS','4')
os.environ.setdefault('OPENBLAS_NUM_THREADS','2')
import shutil
import cv2
import numpy as np
import open3d as o3d
import pycolmap
from PIL import Image,ImageDraw,ImageFont

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'artifacts/detailed-reconstruction/garden-b-stereo'
FOLDER=OUT/'plane-sweep-017'
PUBLIC=ROOT/'public/reconstruction/detailed/garden-b'


def main():
    global FOLDER
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder',type=Path,default=FOLDER)
    args=parser.parse_args();FOLDER=args.folder.resolve()
    PUBLIC.mkdir(parents=True,exist_ok=True)
    rec=pycolmap.Reconstruction(ROOT/'artifacts/local-sfm-v1/immersive-017/models/1')
    keyframes={k['image']:k for k in json.load(open(ROOT/'artifacts/local-sfm-v1/immersive-017/keyframes.json'))}
    metrics=json.load(open(FOLDER/'metrics.json'));mesh_metrics=json.load(open(FOLDER/'mesh-metrics.json'))
    mesh=o3d.io.read_triangle_mesh(str(FOLDER/'observed-surfaces.ply'))
    points=o3d.io.read_point_cloud(str(FOLDER/'dense-consistent.ply'))
    xyz=np.asarray(mesh.vertices);tri=np.asarray(mesh.triangles);colors=np.asarray(mesh.vertex_colors)
    assert np.isfinite(xyz).all() and len(tri)>0
    # The reused fusion implementation names its historical SGBM method in its
    # own output. Correct the new experiment's provenance, without touching the
    # original fusion script or prior stereo results.
    mesh_metrics['method']='Open3D TSDF fusion of calibrated original-camera plane-sweep depth maps with >=2 other depth-map checks'
    mesh_metrics['depthMethod']=metrics['method']
    mesh_metrics['sourceSelectedModel']=1
    (FOLDER/'mesh-metrics.json').write_text(json.dumps(mesh_metrics,ensure_ascii=False,indent=2)+'\n')
    selected_times=[340,344,349,353.33,358,362]
    images=sorted(rec.images.values(),key=lambda i:keyframes[i.name]['seconds'])
    font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',18)
    panels=[];source_cameras=[]
    for index,seconds in enumerate(selected_times):
        image=min(images,key=lambda i:abs(keyframes[i.name]['seconds']-seconds));cam=rec.cameras[image.camera_id]
        raw=cv2.imread(str(ROOT/'artifacts/local-sfm-v1/immersive-017/images'/image.name))
        pose=image.cam_from_world().matrix();p=xyz@pose[:,:3].T+pose[:,3]
        uv=cam.img_from_cam(p)
        valid=(p[:,2]>0)&np.isfinite(uv).all(axis=1)
        raster=Image.new('RGB',(cam.width,cam.height),'#e9e9df');draw=ImageDraw.Draw(raster)
        depths=p[tri,2].mean(axis=1)
        for t in np.argsort(depths)[::-1]:
            face=tri[t]
            if not valid[face].all():continue
            poly=uv[face]
            if np.any(np.abs(poly)>1e5):continue
            if np.max(poly[:,0])<0 or np.min(poly[:,0])>=cam.width or np.max(poly[:,1])<0 or np.min(poly[:,1])>=cam.height:continue
            color=tuple(np.clip(colors[face].mean(0)*255,0,255).astype(np.uint8))
            draw.polygon([tuple(q) for q in poly],fill=color)
        source=Image.fromarray(cv2.cvtColor(raw,cv2.COLOR_BGR2RGB))
        source.thumbnail((720,405));raster.thumbnail((720,405))
        panel=Image.new('RGB',(1440,455),'#f8f6ef');d=ImageDraw.Draw(panel)
        d.text((12,8),f'{keyframes[image.name]["seconds"]:.2f}s 原始视频（左） / 同一真实相机投影观测三角片（右）',font=font,fill='#263d33')
        panel.paste(source,(0,45));panel.paste(raster,(720,45));panels.append(panel)
        panel.save(OUT/f'source-surface-{index:02d}.jpg',quality=94)
        source_cameras.append({'image':image.name,'seconds':keyframes[image.name]['seconds'],
                               'cameraModel':cam.model_name,'cameraParameters':cam.params.tolist(),
                               'imageSize':[cam.width,cam.height], 'worldToCamera':pose.tolist(),
                               'center':image.projection_center().tolist()})
    sheet=Image.new('RGB',(1440,455*len(panels)),'#f8f6ef')
    for i,p in enumerate(panels):sheet.paste(p,(0,455*i))
    sheet.save(OUT/'source-surface-contact.jpg',quality=94)
    all_cameras=[{'image':im.name,'seconds':keyframes[im.name]['seconds'],
                  'cameraModel':rec.cameras[im.camera_id].model_name,'cameraParameters':rec.cameras[im.camera_id].params.tolist(),
                  'imageSize':[rec.cameras[im.camera_id].width,rec.cameras[im.camera_id].height],
                  'worldToCamera':im.cam_from_world().matrix().tolist(),'center':im.projection_center().tolist()}
                 for im in images]
    (PUBLIC/'cameras.json').write_text(json.dumps(all_cameras,indent=2)+'\n')
    assets={}
    for name in ['observed-surfaces.glb','observed-surfaces.ply','dense-consistent.ply','metrics.json','mesh-metrics.json']:
        target=PUBLIC/name;shutil.copyfile(FOLDER/name,target)
        assets[name]={'url':'/reconstruction/detailed/garden-b/'+name,'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}
    preview=OUT/'source-surface-03.jpg';shutil.copyfile(preview,PUBLIC/'source-comparison.jpg')
    # Actual images and raw cameras allow pose-linked inspection without a
    # screenshot becoming a fabricated mesh texture.
    examples=[]
    for cam in source_cameras:
        target=PUBLIC/cam['image'];shutil.copyfile(ROOT/'artifacts/local-sfm-v1/immersive-017/images'/cam['image'],target)
        examples.append({'seconds':cam['seconds'],'src':'/reconstruction/detailed/garden-b/'+target.name,'camera':cam})
    pc=np.asarray(points.points)
    reference_image=min(images,key=lambda i:abs(keyframes[i.name]['seconds']-353.333))
    reference_pose=reference_image.cam_from_world().matrix()
    robust_min,robust_max=np.percentile(pc,[2,98],axis=0)
    reference_depth=np.median((pc@reference_pose[:,:3].T+reference_pose[:,3])[:,2])
    display_camera={'sourceImage':reference_image.name,'seconds':keyframes[reference_image.name]['seconds'],
                    'position':reference_image.projection_center().tolist(),
                    'up':(-reference_pose[1,:3]).tolist(),
                    'target':(reference_image.projection_center()+reference_pose[2,:3]*reference_depth).tolist(),
                    'verticalFovDegrees':float(np.degrees(2*np.arctan(360/rec.cameras[reference_image.camera_id].params[0]))),
                    'qualificationZh':'取自原片真实相机；up沿图像上方，仅供局部查看，不是校园北向或地面。'}
    report={'version':1,'id':'garden-b-immersive017-observed-surface','status':'partial_observed_surface',
            'sourceModel':'artifacts/local-sfm-v1/immersive-017/models/1','selectedModel':1,
            'coordinateSystem':'Original immersive-017 model1 COLMAP local frame; arbitrary scale/orientation, not campus registered',
            'absoluteScaleKnown':False,'georeferenced':False,'uprightTransformApplied':False,
            'title':'庭园B地面视频 · 多视图观测表面片段',
            'method':metrics['method'],'registeredImages':len(rec.images),'sparsePoints':len(rec.points3D),
            'stereoSettings':metrics['settings'],
            'denseConsistentPoints':len(pc),'meshVertices':len(xyz),'meshTriangles':len(tri),
            'meshBounds':[xyz.min(0).tolist(),xyz.max(0).tolist()],
            'pointBounds':[pc.min(0).tolist(),pc.max(0).tolist()],
            'robustFramingBounds':[robust_min.tolist(),robust_max.tolist()],
            'robustFramingPolicy':'2–98 percentile for viewing only; all original points/triangles remain available.',
            'viewUp':display_camera['up'],'referenceCamera':display_camera,
            'sourceCameras':'/reconstruction/detailed/garden-b/cameras.json','assets':assets,'images':examples,
            'preview':'/reconstruction/detailed/garden-b/source-comparison.jpg',
            'qualityZh':'可见小片表面，远未覆盖完整庭园；不是实心校园模型或完整三圆棚/孔子像复原。',
            'limitationsZh':['多视图通过的深度像素很少，灰底区域为未重建/遮挡/纹理或基线不足，未封洞。',
                             '细花栏、树叶、栏杆、棚柱及雕像细节可能薄片破碎，源图复投联系表应与模型一并查看。',
                             '此表面仅由视频真实基线产生；全景没有被当成有平移的多台相机。全景姿态若独立通过，才可同坐标对照。',
                             '相机轨迹和原始局部尺度完整保留。未用白模楼体或估计棚柱脚作为深度真值。'],
            'unreconstructedTargetsZh':['三圆盘棚的平滑棚盖、白圆柱大部分没有可靠表面',
                                       '孔子像整体没有在当前模型中完整重建',
                                       '细花栏大量断裂，不能据残片认定完整弧线轮廓'],
            'priorFailure':{'rectifiedSgbm017':{'consistentPoints':2824,'meshVertices':11,'meshTriangles':5},
                            'rectifiedSgbm018':{'consistentPoints':60,'status':'too_sparse_for_surface_fusion'}},
            'sourceProjectionReview':'artifacts/detailed-reconstruction/garden-b-stereo/source-surface-contact.jpg'}
    validation_path=FOLDER/'sparse-depth-validation.json'
    if validation_path.exists():
        validation=json.loads(validation_path.read_text())
        shutil.copyfile(validation_path,PUBLIC/validation_path.name)
        report['depthValidation']={k:v for k,v in validation.items() if k!='perSource'}
        report['depthValidation']['url']='/reconstruction/detailed/garden-b/'+validation_path.name
    (PUBLIC/'review.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    (OUT/'delivery-review.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ['images','assets']},ensure_ascii=False))


if __name__=='__main__':main()
