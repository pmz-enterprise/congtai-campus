#!/usr/bin/env python3
"""Read-only Blender comparison: only two pavement meshes may differ."""
from pathlib import Path
import hashlib,importlib.util,json
import bpy

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'artifacts/boxue-lane-straightening/blender'
EXPECTED={'boxue-east-service-lane','east-boundary-chaoyue-short-occluded-interface'}


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def lights_and_world(scene):
    lights=[]
    for obj in scene.objects:
        if obj.type!='LIGHT':continue
        data=obj.data
        lights.append({'name':obj.name,'matrixWorld':[list(row)for row in obj.matrix_world],
           'type':data.type,'energy':data.energy,'colour':list(data.color),
           'angle':getattr(data,'angle',None),'shape':getattr(data,'shape',None),'size':getattr(data,'size',None)})
    world=[]
    for node in scene.world.node_tree.nodes:
        values=[]
        for socket in node.inputs:
            if not hasattr(socket,'default_value'):continue
            v=socket.default_value
            if isinstance(v,(float,int,str,bool)):values.append([socket.name,v])
            else:
                try:values.append([socket.name,list(v)])
                except TypeError:values.append([socket.name,str(v)])
        world.append({'name':node.name,'type':node.bl_idname,'inputs':values})
    return {'lights':sorted(lights,key=lambda r:r['name']),'worldNodes':world,
       'worldLinks':[[l.from_node.name,l.from_socket.name,l.to_node.name,l.to_socket.name]for l in scene.world.node_tree.links],
       'viewTransform':scene.view_settings.view_transform,'look':scene.view_settings.look,
       'exposure':scene.view_settings.exposure,'gamma':scene.view_settings.gamma}


def main():
    spec=importlib.util.spec_from_file_location('road_review',ROOT/'scripts/render-road-network-blend.py')
    helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
    paths=[ROOT/'artifacts/boxue-lane-straightening/before-handan-no1-congtai.blend',ROOT/'public/models/handan-no1-congtai.blend']
    hashes=[sha(p)for p in paths];records=[]
    for path in paths:
        bpy.ops.wm.open_mainfile(filepath=str(path));bpy.context.view_layer.update()
        scene=bpy.context.scene;objects=[o for o in scene.objects if'importedSourceEntityId'in o]
        records.append({'source':str(path.relative_to(ROOT)),'sourceGlbSha256':scene.get('sourceGlbSha256'),
          'geometry':helper.geometry_fingerprint(objects),'materialHash':helper.material_fingerprint(objects),'lighting':lights_and_world(scene)})
    before,after=records
    assert before['materialHash']==after['materialHash'],'Materials changed during lane-only update'
    assert before['lighting']==after['lighting'],'Lights/world settings changed during lane-only update'
    by_name=[{r['object']:r for r in item['geometry']}for item in records]
    assert by_name[0].keys()==by_name[1].keys(),'Mesh names/count changed'
    changed=[]
    for name,original in by_name[0].items():
        new=by_name[1][name]
        if original!=new:changed.append({'object':name,'partId':new['partId'],'before':original,'after':new})
    assert {r['partId']for r in changed}==EXPECTED,changed
    assert hashes==[sha(p)for p in paths]
    report={'status':'passed','beforeBlendSha256':hashes[0],'afterBlendSha256':hashes[1],
       'beforeSourceGlbSha256':before['sourceGlbSha256'],'afterSourceGlbSha256':after['sourceGlbSha256'],
       'changedMeshCount':len(changed),'changedMeshes':changed,'allOtherMeshGeometryAndWorldTransformsUnchanged':True,
       'sameMeshNamesAndCount':True,'materialsExactlyUnchanged':True,'materialFingerprint':after['materialHash'],
       'lightsAndWorldExactlyUnchanged':True,'lightingAndWorld':after['lighting'],
       'readOnlyChecksInputFilesUnchanged':True,'noModelSaved':True,
       'qualification':'Only the Boxue east lane and its short south interface change. No building, material or lighting change.'}
    (OUT/'before-after-geometry-materials-lighting.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print('BOXUE_LANE_CHANGE_VERIFIED',json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
