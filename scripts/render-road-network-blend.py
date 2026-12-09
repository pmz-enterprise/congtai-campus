#!/usr/bin/env python3
"""Read-only real Blender review of the final frozen campus delivery.

Only temporary cameras and render settings are changed; the input .blend is
never saved. Geometry and material fingerprints are checked after rendering.
"""
from pathlib import Path
import argparse,hashlib,importlib.util,json,sys
import bpy
import numpy as np
from mathutils import Vector

ROOT=Path(__file__).resolve().parents[1]


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def geometry_fingerprint(objects):
    rows=[]
    for obj in objects:
        if obj.type!='MESH':continue
        mesh=obj.data
        vertices=np.empty(len(mesh.vertices)*3,np.float32);mesh.vertices.foreach_get('co',vertices)
        loops=np.empty(len(mesh.loops),np.int32);mesh.loops.foreach_get('vertex_index',loops)
        starts=np.empty(len(mesh.polygons),np.int32);mesh.polygons.foreach_get('loop_start',starts)
        counts=np.empty(len(mesh.polygons),np.int32);mesh.polygons.foreach_get('loop_total',counts)
        h=hashlib.sha256()
        for values in[vertices,loops,starts,counts,np.array(obj.matrix_world,np.float32).reshape(-1)]:h.update(values.tobytes())
        rows.append({'object':obj.name,'partId':str(obj.get('partId','')),'entityId':str(obj.get('entityId','')),
                     'vertices':len(mesh.vertices),'polygons':len(mesh.polygons),'geometrySha256':h.hexdigest()})
    return rows


def material_fingerprint(objects):
    values=[]
    for obj in objects:
        if obj.type!='MESH':continue
        for slot in obj.material_slots:
            m=slot.material
            if not m:continue
            row={'object':obj.name,'material':m.name,'diffuse':list(m.diffuse_color),'nodes':[],'links':[]}
            if m.use_nodes:
                for n in m.node_tree.nodes:
                    inputs=[]
                    for socket in n.inputs:
                        if not hasattr(socket,'default_value'):continue
                        v=socket.default_value
                        if isinstance(v,(str,int,float,bool)):inputs.append([socket.identifier,v])
                        else:
                            try:inputs.append([socket.identifier,list(v)])
                            except TypeError:inputs.append([socket.identifier,str(v)])
                    row['nodes'].append([n.name,n.bl_idname,inputs])
                row['links']=[[l.from_node.name,l.from_socket.identifier,l.to_node.name,l.to_socket.identifier]for l in m.node_tree.links]
            values.append(row)
    return hashlib.sha256(json.dumps(values,sort_keys=True).encode()).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--blend',type=Path,default=ROOT/'public/models/handan-no1-congtai.blend')
    parser.add_argument('--source',type=Path,default=ROOT/'public/models/handan-no1-congtai-structure.glb')
    parser.add_argument('--review-dir',type=Path,default=ROOT/'artifacts/road-network-review/blender')
    parser.add_argument('--expected-source-sha',required=True)
    parser.add_argument('--samples',type=int,default=32)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:]if'--'in sys.argv else[])
    args.blend=args.blend.resolve();args.source=args.source.resolve();args.review_dir=args.review_dir.resolve();args.review_dir.mkdir(parents=True,exist_ok=True)
    blend_before=sha(args.blend);source_before=sha(args.source)
    if source_before!=args.expected_source_sha:raise ValueError('Frozen source hash differs')
    bpy.ops.wm.open_mainfile(filepath=str(args.blend))
    scene=bpy.context.scene
    if scene.get('sourceGlbSha256')!=source_before:raise ValueError('Saved .blend has stale source')
    imported=[o for o in scene.objects if 'importedSourceEntityId'in o]
    before=geometry_fingerprint(imported);materials_before=material_fingerprint(imported)
    spec=importlib.util.spec_from_file_location('campus_builder',ROOT/'scripts/build-campus-blend.py')
    helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
    bounds=helper.mesh_bounds(imported)
    display=helper.new_collection('最终道路核查 · 临时不保存镜头',scene.collection)
    scene.render.engine='CYCLES';scene.cycles.device='CPU';scene.cycles.samples=args.samples;scene.cycles.use_denoising=True
    scene.cycles.transparent_max_bounces=16
    scene.render.threads_mode='FIXED';scene.render.threads=4
    scene.render.resolution_x=1400;scene.render.resolution_y=1000;scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'
    aspect=1.4
    cameras={
      'campus-overview':helper.camera_for_bounds('最终全校 · 东北高俯视约70度',bounds,(1,1.1,4.1),display,aspect),
      'campus-plan':helper.camera_for_bounds('最终全校 · 北向上正俯视',bounds,(0,0,1),display,aspect),
    }
    # Source ground opening, not the central raised grandstand aperture.
    camera_data=bpy.data.cameras.new('看台南侧通道 · 场侧水平核查');camera_data.lens=27;camera_data.clip_start=.1;camera_data.clip_end=500
    portal=bpy.data.objects.new(camera_data.name,camera_data);display.objects.link(portal)
    helper.point_camera(portal,(-84.0,-54.53134491335911,2.0),(-65.0,-54.53134491335911,1.55))
    portal['presentationOnly']=True;cameras['lab-south-passage']=portal
    local=helper.bounds_union([helper.mesh_bounds([o for o in imported if str(o.get('importedSourceEntityId'))==e])for e in['science','library']])
    cameras['library-science']=helper.camera_for_bounds('最终两馆 · 北侧斜视',local,(-.5,1,.75),display,aspect)
    scene.view_layers[0].update();depsgraph=bpy.context.evaluated_depsgraph_get()
    rays=[]
    for offset in[-.8,0,.8]:
        origin=Vector((-80.,-(54.53134491335911+offset),1.4))
        hit,location,normal,index,obj,matrix=scene.ray_cast(depsgraph,origin,Vector((1,0,0)),distance=21.)
        rays.append({'kind':'through-ground-opening','campusOffsetAlongZ':offset,'originBlender':list(origin),'distance':21.,'hit':bool(hit),'object':obj.name if hit else None})
        if hit:raise ValueError(f'Final lab passage blocked by {obj.name}')
    origin=Vector((-80.,-54.53134491335911,3.4))
    hit,location,normal,index,obj,matrix=scene.ray_cast(depsgraph,origin,Vector((1,0,0)),distance=20.)
    rays.append({'kind':'solid-head-above-opening','originBlender':list(origin),'hit':bool(hit),'object':obj.name if hit else None,'locationBlender':list(location)if hit else None})
    if not hit:raise ValueError('Lab opening has no retained upper body')
    for height in[.18,.35]:
        origin=Vector((-59.,-51.,height))
        hit,location,normal,index,obj,matrix=scene.ray_cast(depsgraph,origin,Vector((1,0,0)),distance=53.)
        rays.append({'kind':'crossroad-no-curb-block','clearanceHeight':height,'originBlender':list(origin),'hit':bool(hit),'object':obj.name if hit else None,'locationBlender':list(location)if hit else None})
        if hit:raise ValueError(f'Crossroad blocked at height {height}: {obj.name}')
    renders=[]
    for key,camera in cameras.items():
        scene.camera=camera;scene.render.filepath=str(args.review_dir/f'{key}.png')
        bpy.ops.render.render(write_still=True)
        renders.append({'id':key,'path':str(Path(scene.render.filepath).relative_to(ROOT)),
           'camera':camera.name,'locationBlender':list(camera.location),'rotationEulerRadians':list(camera.rotation_euler),
           'type':camera.data.type,'orthoScale':camera.data.ortho_scale if camera.data.type=='ORTHO'else None,
           'resolution':[1400,1000]})
    after=geometry_fingerprint(imported);materials_after=material_fingerprint(imported)
    if before!=after or materials_before!=materials_after:raise ValueError('Rendering changed imported model geometry or materials')
    if sha(args.blend)!=blend_before or sha(args.source)!=source_before:raise ValueError('Read-only render modified source')
    report={'status':'passed','blenderVersion':bpy.app.version_string,'inputBlend':str(args.blend.relative_to(ROOT)),
      'inputBlendSha256Before':blend_before,'inputBlendSha256After':sha(args.blend),
      'sourceGlb':str(args.source.relative_to(ROOT)),'sourceSha256Before':source_before,'sourceSha256After':sha(args.source),
      'sourceGeometryUnchanged':True,'sourceMaterialsUnchanged':True,'projectSavedByRenderScript':False,
      'cpuThreads':4,'samples':args.samples,'renderedGeometryMeshCount':len(before),'rayChecks':rays,'renders':renders,
      'presentationOnlyChanges':['Temporary unsaved cameras','Resolution, samples, CPU threads, render output paths'],
      'meshFingerprints':before,'materialFingerprintBeforeAndAfter':materials_before,
      'qualificationZh':'最终GLB解释性结构的真实Blender渲染，不是新测绘；建筑/道路坐标与孔洞无修改。'}
    dump(args.review_dir/'final-render-report.json',report)
    print('FINAL_ROAD_RENDER_REPORT',json.dumps({k:v for k,v in report.items()if k!='meshFingerprints'},ensure_ascii=False))


if __name__=='__main__':main()
