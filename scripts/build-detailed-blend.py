#!/usr/bin/env python3
"""Actual Blender delivery of two independent, genuinely observed local surfaces.

 /snap/blender/7803/blender --background --factory-startup --threads 4 \
   --python scripts/build-detailed-blend.py -- --output public/models/handan-no1-congtai-detailed.blend

Scene 1 retains Boxue's accepted campus frame. Scene 2 retains garden B's
unregistered original COLMAP local frame. Camera presentation never rotates,
rescales, translates, joins, closes or hides the observed geometry.
"""
from pathlib import Path
import argparse
import hashlib
import json
import math
import os
import struct
import sys

import bpy
from mathutils import Matrix,Vector,Quaternion
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
AXIS=np.array([[1.,0,0],[0,0,-1.],[0,1.,0]])


def sha(path):
    h=hashlib.sha256()
    with path.open('rb')as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def dump(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def read_glb(path):
    data=path.read_bytes();magic,version,total=struct.unpack_from('<III',data)
    if magic!=0x46546c67 or version!=2 or total!=len(data):raise ValueError('Invalid GLB')
    offset=12;document=None;binary=None
    while offset<len(data):
        n,kind=struct.unpack_from('<II',data,offset);payload=data[offset+8:offset+8+n]
        if kind==0x4e4f534a:document=json.loads(payload)
        elif kind==0x004e4942:binary=payload
        offset+=8+n
    if document is None or binary is None:raise ValueError('No standard JSON/BIN GLB')
    return document,binary


def accessor(document,binary,index):
    a=document['accessors'][index];v=document['bufferViews'][a['bufferView']]
    count={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']]
    dtype=np.dtype({5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}[a['componentType']])
    start=v.get('byteOffset',0)+a.get('byteOffset',0)
    arr=np.ndarray((a['count'],count),dtype=dtype,buffer=binary,offset=start,
      strides=(v.get('byteStride',dtype.itemsize*count),dtype.itemsize)).copy()
    if a.get('normalized')and dtype.kind=='u':arr=arr.astype(float)/np.iinfo(dtype).max
    return arr


def transform(node):
    if'matrix'in node:return np.array(node['matrix'],float).reshape(4,4).T
    x,y,z,w=node.get('rotation',[0,0,0,1])
    return np.array(Matrix.LocRotScale(Vector(node.get('translation',[0,0,0])),Quaternion((w,x,y,z)),Vector(node.get('scale',[1,1,1]))))


def source_mesh(path):
    doc,bin=read_glb(path);primitives=[]
    def visit(index,parent):
        node=doc['nodes'][index];world=parent@transform(node)
        if'mesh'in node:
            for p in doc['meshes'][node['mesh']]['primitives']:
                raw=accessor(doc,bin,p['attributes']['POSITION'])
                xyz=raw@world[:3,:3].T+world[:3,3]
                colour=accessor(doc,bin,p['attributes']['COLOR_0'])if'COLOR_0'in p['attributes']else None
                normals=accessor(doc,bin,p['attributes']['NORMAL'])if'NORMAL'in p['attributes']else None
                indices=accessor(doc,bin,p['indices']).reshape(-1,3)
                primitives.append({'positions':xyz@AXIS.T,'indices':indices,'colours':colour,
                   'normals':normals@world[:3,:3].T@AXIS.T if normals is not None else None})
        for child in node.get('children',[]):visit(child,world)
    for root in doc['scenes'][doc.get('scene',0)]['nodes']:visit(root,np.eye(4))
    if len(primitives)!=1:raise ValueError('Expected one observed primitive per dataset')
    return primitives[0]


def canonical_faces(tris):
    tris=np.array(tris,dtype=np.int64)
    order=np.argmin(tris,axis=1)
    result=np.take_along_axis(tris,(np.arange(3)[None,:]+order[:,None])%3,axis=1)
    return result[np.lexsort((result[:,2],result[:,1],result[:,0]))]


def verify_observed(scene,source_path,dataset_id):
    objects=[o for o in scene.objects if o.type=='MESH'and o.get('datasetId')==dataset_id]
    if len(objects)!=1:raise ValueError(f'{dataset_id}: expected exactly one real source mesh')
    obj=objects[0];mesh=obj.data;expected=source_mesh(source_path)
    xyz=np.empty(len(mesh.vertices)*3);mesh.vertices.foreach_get('co',xyz);xyz=xyz.reshape(-1,3)
    world=np.array(obj.matrix_world);actual=xyz@world[:3,:3].T+world[:3,3]
    mesh.calc_loop_triangles();indices=np.empty(len(mesh.loop_triangles)*3,np.int32)
    mesh.loop_triangles.foreach_get('vertices',indices);indices=indices.reshape(-1,3)
    if len(actual)!=len(expected['positions'])or len(indices)!=len(expected['indices']):
        raise ValueError(f'Imported topology count differs: actual V/F {len(actual)}/{len(indices)}, source {len(expected["positions"])}/{len(expected["indices"])}')
    delta=np.linalg.norm(actual-expected['positions'],axis=1)
    exact_faces=bool(np.array_equal(indices,expected['indices']))
    equivalent_faces=bool(np.array_equal(canonical_faces(indices),canonical_faces(expected['indices'])))
    colour_report={'sourceHasVertexColours':expected['colours']is not None,'attributes':[]}
    if expected['colours']is not None:
        best_error=float('inf')
        for attr in mesh.color_attributes:
            values=np.empty(len(attr.data)*4,np.float32);attr.data.foreach_get('color',values);values=values.reshape(-1,4)[:,:3]
            if attr.domain=='POINT':target=expected['colours'][:,:3]
            elif attr.domain=='CORNER':
                loop_ids=np.empty(len(mesh.loops),np.int32);mesh.loops.foreach_get('vertex_index',loop_ids)
                target=expected['colours'][loop_ids,:3]
            else:continue
            error=float(np.max(np.abs(values-target)));best_error=min(best_error,error)
            colour_report['attributes'].append({'name':attr.name,'domain':attr.domain,'linearColourMaxDifference':error})
        colour_report['maximumLinearColourDifference']=best_error
        if not np.isfinite(best_error)or best_error>2e-5:raise ValueError(f'Vertex colours changed: {best_error}')
    if delta.max()>2e-4 or not equivalent_faces:raise ValueError(f'{dataset_id}: geometry changed')
    return {'datasetId':dataset_id,'sourcePath':str(source_path.relative_to(ROOT)),'sourceSha256':sha(source_path),
       'object':obj.name,'vertices':len(actual),'triangles':len(indices),'maximumWorldVertexDifference':float(delta.max()),
       'sameVertexOrder':True,'sameTriangleIndexOrder':exact_faces,'sameOrientedTriangleIndexMultiset':equivalent_faces,
       'axisConversion':'glTF(x,y,z) -> Blender(x,-z,y), proper determinant +1, no extra data transform',
       'blenderWorldBounds':[actual.min(0).tolist(),actual.max(0).tolist()],
       'vertexColours':colour_report,'modifiers':len(obj.modifiers),'meshDataUnchangedByPresentation':True}


def collection(scene,name):
    c=bpy.data.collections.new(name);scene.collection.children.link(c);return c


def import_surface(scene,path,dataset_id):
    bpy.context.window.scene=scene
    # Blender's glTF operator implicitly removes unreferenced vertices and a
    # few degenerate/duplicate triangles. Preserve exact source buffers instead
    # of silently calling the cleaned mesh "unchanged". No mesh.validate here.
    source=source_mesh(path)
    mesh=bpy.data.meshes.new(f'{dataset_id} source GLB buffers · exact')
    xyz=source['positions'];triangles=source['indices'].astype(np.int32)
    mesh.vertices.add(len(xyz));mesh.vertices.foreach_set('co',xyz.astype(np.float32).reshape(-1))
    mesh.loops.add(triangles.size);mesh.loops.foreach_set('vertex_index',triangles.reshape(-1))
    mesh.polygons.add(len(triangles));mesh.polygons.foreach_set('loop_start',np.arange(len(triangles),dtype=np.int32)*3)
    mesh.polygons.foreach_set('loop_total',np.full(len(triangles),3,dtype=np.int32))
    mesh.update(calc_edges=True)
    obj=bpy.data.objects.new(f'{dataset_id} · 真实顶点色开放表面',mesh)
    objects=[obj]
    if source['colours']is not None:
        colours=mesh.color_attributes.new(name='Source_COLOR_0',type='FLOAT_COLOR',domain='POINT')
        values=np.ones((len(xyz),4),np.float32);values[:,:3]=source['colours'][:,:3]
        colours.data.foreach_set('color',values.reshape(-1));mesh.color_attributes.active_color=colours
    if source['normals']is not None:
        normals=mesh.attributes.new(name='Source_NORMAL',type='FLOAT_VECTOR',domain='POINT')
        normals.data.foreach_set('vector',source['normals'].astype(np.float32).reshape(-1))
    material=bpy.data.materials.new(f'{dataset_id} 原始顶点色 · 非金属双面');material.use_nodes=True
    shader=material.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Metallic'].default_value=0;shader.inputs['Roughness'].default_value=.95
    colour_node=material.node_tree.nodes.new('ShaderNodeVertexColor');colour_node.layer_name='Source_COLOR_0'
    material.node_tree.links.new(colour_node.outputs['Color'],shader.inputs['Base Color'])
    mesh.materials.append(material)
    group=collection(scene,'01 真实观测表面 · 不补洞不封闭')
    group['geometrySource']=str(path.relative_to(ROOT));group['sourceSha256']=sha(path)
    for obj in objects:
        for c in list(obj.users_collection):c.objects.unlink(obj)
        group.objects.link(obj);obj['datasetId']=dataset_id;obj['observedSurface']=True
        obj['sourceGlb']=str(path.relative_to(ROOT));obj['sourceGlbSha256']=sha(path)
        if obj.type=='MESH':
            obj.name=f'{dataset_id} · 真实顶点色开放表面'
            obj['geometryPolicy']='Exact standard GLB buffer transcode in real Blender; no native importer cleanup, joining, remesh, hole filling, displacement or vertex movement'
    return group,objects


def camera(scene,name,position,rotation=None,target=None,ortho=None):
    data=bpy.data.cameras.new(name);obj=bpy.data.objects.new(name,data)
    display=next(c for c in scene.collection.children if c.get('presentationOnly'))
    display.objects.link(obj)
    if rotation is not None:
        matrix=np.eye(4);matrix[:3,:3]=rotation;matrix[:3,3]=position;obj.matrix_world=Matrix(matrix.tolist())
    else:
        obj.location=Vector(position);obj.rotation_euler=(Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()
    data.clip_start=.01;data.clip_end=3000
    if ortho is not None:data.type='ORTHO';data.ortho_scale=ortho
    obj['presentationOnly']=True;return obj


def rotation_look(position,target,up):
    forward=Vector(target)-Vector(position);forward.normalize();right=forward.cross(Vector(up));right.normalize()
    actual_up=right.cross(forward);actual_up.normalize()
    return np.column_stack([right,actual_up,-forward])


def configure_scene(scene,dataset_id,bounds,args):
    display=collection(scene,'99 镜头与照明 · 仅展示不改模型');display['presentationOnly']=True
    scene.render.engine='CYCLES';scene.cycles.device='CPU';scene.cycles.samples=args.samples;scene.cycles.use_denoising=True
    scene.render.resolution_x=args.resolution;scene.render.resolution_y=round(args.resolution*9/16);scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG';scene.render.film_transparent=False
    scene.view_settings.view_transform='Standard';scene.view_settings.look='Medium High Contrast'
    scene.world=bpy.data.worlds.new(f'{dataset_id} 环境光');scene.world.use_nodes=True
    scene.world.node_tree.nodes['Background'].inputs['Color'].default_value=(.75,.8,.88,1)
    scene.world.node_tree.nodes['Background'].inputs['Strength'].default_value=.7
    data=bpy.data.lights.new(f'{dataset_id} 柔日光','SUN');data.energy=1.8;data.angle=math.radians(35)
    obj=bpy.data.objects.new(data.name,data);display.objects.link(obj);obj.rotation_euler=(.4,-.5,-.8)
    obj['presentationOnly']=True
    scene['datasetId']=dataset_id;scene['geometryTransformPolicy']='Only native proper glTF to Blender axis conversion (x,-z,y); original mesh world frame retained'
    # No floor/stage is added: hidden geometry and all observed openings remain
    # visible against the world background in both independent scenes.
    if dataset_id=='boxue':
        scene.unit_settings.system='METRIC';scene.unit_settings.scale_length=1
        alignment=json.load(open(ROOT/'artifacts/detailed-reconstruction/boxue/alignment.json'))
        tf=alignment['localToCampus'];s,R,t=tf['scale'],np.array(tf['rotation']),np.array(tf['translation'])
        cameras=json.load(open(ROOT/'artifacts/local-sfm-v1/aerial-009/cameras.json'))
        source=next(c for c in cameras if c['image']=='aerial_f0001300.jpg')
        center=s*(R@source['center'])+t;world_from_cam=R@np.array(source['worldToCamera'])[:,:3].T
        cam=camera(scene,'原航拍52秒 · 真实相机',AXIS@center,AXIS@world_from_cam@np.diag([1,-1,-1]))
        cam.data.lens=source['cameraParameters'][0]*36/1280;cam.data.sensor_width=36
        cam['sourceImage']=source['image'];cam['sourceSeconds']=52
        # Camera only; no geometry centering, scaling or campus-position change.
        view=camera(scene,'博学观测 · 近侧斜视',position=[65,-63,47],target=[33,8,7],ortho=72)
        scene.camera=view
        scene['coordinateFrame']='Accepted campus frame; Blender X east, Y north, Z up; approximate global scale +/-15%'
        scene['realCamera52']=cam.name
    else:
        scene.unit_settings.system='NONE';scene.unit_settings.scale_length=1
        review=json.load(open(ROOT/'public/reconstruction/detailed/garden-b/review.json'))
        ref=review['referenceCamera'];cameras=json.load(open(ROOT/'public/reconstruction/detailed/garden-b/cameras.json'))
        source=next(c for c in cameras if c['image']==ref['sourceImage'])
        rt=np.array(source['worldToCamera']);center=np.array(source['center'])
        cam=camera(scene,'原地面视频353.33秒 · 真实局部相机',AXIS@center,AXIS@rt[:,:3].T@np.diag([1,-1,-1]))
        cam.data.lens=source['cameraParameters'][0]*36/1280;cam.data.sensor_width=36
        cam['sourceImage']=source['image'];cam['sourceSeconds']=source['seconds']
        low,high=np.array(bounds);centre=(low+high)/2;extent=float(np.linalg.norm(high-low))
        up=AXIS@np.array(review['viewUp']);up/=np.linalg.norm(up)
        source_forward=AXIS@rt[:,:3].T@np.array([0,0,1.])
        horizontal=source_forward-up*np.dot(source_forward,up);horizontal/=np.linalg.norm(horizontal)
        position=centre+up*extent*.8-horizontal*extent*.8
        view=camera(scene,'庭园原局部坐标 · 观测片段总览',position,rotation_look(position,centre,up),ortho=extent*1.06)
        view['sourceUpReference']=review['viewUp'];view['viewPolicy']='Camera only uses source image up for presentation; all observed geometry stays in original local frame'
        inspection=next(c for c in cameras if c['image']=='immersive_f0010740.jpg')
        irt=np.array(inspection['worldToCamera'])
        inspected=camera(scene,'原地面视频358秒 · 真实局部核查镜头',AXIS@np.array(inspection['center']),AXIS@irt[:,:3].T@np.diag([1,-1,-1]))
        inspected.data.lens=inspection['cameraParameters'][0]*36/1280;inspected.data.sensor_width=36
        inspected['sourceImage']=inspection['image'];inspected['sourceSeconds']=inspection['seconds']
        scene.camera=inspected
        scene['coordinateFrame']='Original immersive017 model1 COLMAP arbitrary local frame; NOT campus placed, NOT metre calibrated'
        scene['notCampusRegistered']=True
    for area in bpy.context.screen.areas if bpy.context.screen else []:
        if area.type=='VIEW_3D':
            area.spaces.active.region_3d.view_perspective='CAMERA'
            area.spaces.active.shading.type='MATERIAL'
    return scene.camera


def add_structure_comparison(scene,path):
    if path is None:return None
    bpy.context.window.scene=scene;before=set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path),import_pack_images=True,merge_vertices=False)
    objects=[o for o in bpy.data.objects if o not in before]
    c=collection(scene,'02 全校结构对照 · 解释性白模 · 默认不渲染')
    c['sourceGlb']=str(path.relative_to(ROOT));c['sourceSha256']=sha(path);c['interpretedComparison']=True
    for obj in objects:
        for old in list(obj.users_collection):old.objects.unlink(obj)
        c.objects.link(obj);obj['structuralComparison']=True
    c.hide_render=True;c.hide_viewport=True
    return {'sourcePath':str(path.relative_to(ROOT)),'sourceSha256':sha(path),'objects':len(objects),'meshes':sum(o.type=='MESH'for o in objects),
            'visibility':'Separate explicitly interpreted comparison collection; default hidden, original transforms retained'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'public/models/handan-no1-congtai-detailed.blend')
    parser.add_argument('--review-dir',type=Path,default=ROOT/'artifacts/detailed-blender-review')
    parser.add_argument('--structure',type=Path)
    parser.add_argument('--resolution',type=int,default=1280)
    parser.add_argument('--samples',type=int,default=20)
    parser.add_argument('--skip-render',action='store_true')
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:]if'--'in sys.argv else[])
    args.output=args.output.resolve();args.review_dir=args.review_dir.resolve();args.review_dir.mkdir(parents=True,exist_ok=True)
    bpy.context.preferences.filepaths.save_version=0
    os.environ['XDG_CACHE_HOME']=str(args.review_dir/'cache')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version=0
    default=bpy.context.scene;default.name='01 博学楼 · 实景表面与全校坐标'
    garden=bpy.data.scenes.new('02 庭园B · 原始局部坐标 · 未全校定位')
    datasets=[('boxue',default),('garden-b',garden)];reports=[]
    for dataset_id,scene in datasets:
        source=ROOT/f'public/reconstruction/detailed/{dataset_id}/observed-surfaces.glb'
        _,objects=import_surface(scene,source,dataset_id);bpy.context.view_layer.update()
        verification=verify_observed(scene,source,dataset_id)
        scene['sourceGlb']=str(source.relative_to(ROOT));scene['sourceGlbSha256']=sha(source)
        view=configure_scene(scene,dataset_id,verification['blenderWorldBounds'],args)
        report={'sceneName':scene.name,'datasetId':dataset_id,'geometry':verification,'camera':view.name}
        if dataset_id=='boxue':report['structureComparison']=add_structure_comparison(scene,args.structure.resolve()if args.structure else None)
        reports.append(report)
    text=bpy.data.texts.new('阅读说明 · 两个独立坐标场景')
    text.write('''邯郸一中丛台校区 · 真正局部观测 Blender 工程\n\n场景01：博学楼观测表面已按真实轨迹Sim3进入全校视频frame；米制仍约±15%，不是测绘。\n场景02：庭园B实景片段严格保留immersive017 model1原始COLMAP局部坐标；没有全校定位，不与博学场景拼在一起。\n\n所有顶点/三角形/顶点色来自对应webGLB，唯一轴映射为gltf(x,y,z)到Blender(x,-z,y)，无整体居中、缩放、ICP、补洞或封背面。\n\n场景内“99镜头与照明”仅供展示，不改变原观测mesh。无底板填空，无新增树木遮挡孔洞。庭园原视频相机保留；局部坐标可任意倾斜，其镜头朝上不是校园北向。\n\n如有02结构对照集合，它是独立的解释性白模，默认隐藏；不与扫描观测集合混为同一来源。\n''')
    bpy.data.texts.new('几何来源与初次核验.json').write(json.dumps(reports,ensure_ascii=False,indent=2))
    # Render the ACTUAL observed meshes, no image cards or procedural substitute.
    renders=[]
    if not args.skip_render:
        for dataset_id,scene in datasets:
            bpy.context.window.scene=scene
            path=args.review_dir/f'{dataset_id}-actual-mesh.png';scene.render.filepath=str(path)
            bpy.ops.render.render(write_still=True,scene=scene.name)
            renders.append({'datasetId':dataset_id,'path':str(path.relative_to(ROOT)),'camera':scene.camera.name})
    bpy.context.window.scene=default
    args.output.parent.mkdir(parents=True,exist_ok=True);bpy.ops.wm.save_as_mainfile(filepath=str(args.output))
    # Real saved-file round trip, not merely a successful initial import.
    bpy.ops.wm.open_mainfile(filepath=str(args.output))
    reopened=[]
    for dataset_id,_ in datasets:
        scene=next(s for s in bpy.data.scenes if s.get('datasetId')==dataset_id)
        source=ROOT/f'public/reconstruction/detailed/{dataset_id}/observed-surfaces.glb'
        reopened.append({'sceneName':scene.name,'geometry':verify_observed(scene,source,dataset_id),
            'coordinateFrame':scene.get('coordinateFrame'),'sourceHashMatches':scene.get('sourceGlbSha256')==sha(source)})
    report={'status':'passed','blendPath':str(args.output.relative_to(ROOT)),'blendSha256':sha(args.output),
       'blenderVersion':bpy.app.version_string,'sceneCount':len(bpy.data.scenes),'initialImport':reports,'savedFileReopened':reopened,
       'renders':renders,'geometryPolicy':'Exact standard GLB accessor-buffer transcode in real Blender; two independent source frames; positions, oriented index topology and vertex colours checked after actual Blender reopen. Native importer cleanup is bypassed and not claimed equivalent.',
       'interpretedCanopyCollectionIncluded':False,'oldBlenderProjectModified':False}
    dump(args.review_dir/'report.json',report)
    print('DETAILED_BLEND_REPORT',json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
