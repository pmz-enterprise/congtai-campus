#!/usr/bin/env python3
"""Fixed-camera real Blender before/after gallery comparison, without saving."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,sys
import bpy
from mathutils import Vector

ROOT=Path(__file__).resolve().parents[1]
CAMERAS={
    'boxue':{'position':[28,10,2.2],'target':[49,9,3.9],'lensMillimetres':24.5},
    'lizhi':{'position':[-33,11,2.2],'target':[-55,11,3.9],'lensMillimetres':24.5},
    'boxue-corner':{'position':[28.8,15.3,10.0],'target':[24.0,19.4,6.884],'lensMillimetres':24.5},
}


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--blend',required=True,type=Path)
    parser.add_argument('--phase',required=True,choices=['before','after'])
    parser.add_argument('--review-dir',type=Path,default=ROOT/'artifacts/gallery-length-review/blender')
    parser.add_argument('--expected-blend-sha')
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:]if'--'in sys.argv else[])
    args.blend=args.blend.resolve();args.review_dir=args.review_dir.resolve();args.review_dir.mkdir(parents=True,exist_ok=True)
    source_sha=sha(args.blend)
    if args.expected_blend_sha and args.expected_blend_sha!=source_sha:raise ValueError('Frozen blend differs')
    bpy.ops.wm.open_mainfile(filepath=str(args.blend))
    scene=bpy.context.scene
    spec=importlib.util.spec_from_file_location('road_review',ROOT/'scripts/render-road-network-blend.py')
    helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
    imported=[o for o in scene.objects if'importedSourceEntityId'in o]
    geometry_before=helper.geometry_fingerprint(imported);materials_before=helper.material_fingerprint(imported)
    scene.render.engine='CYCLES';scene.cycles.device='CPU';scene.cycles.samples=32;scene.cycles.use_denoising=True
    scene.cycles.transparent_max_bounces=16
    scene.render.threads_mode='FIXED';scene.render.threads=4
    scene.render.resolution_x=1280;scene.render.resolution_y=900;scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'
    collection=bpy.data.collections.new('连廊固定对比镜头 · 临时不保存');scene.collection.children.link(collection)
    renders=[]
    for key,setup in CAMERAS.items():
        data=bpy.data.cameras.new(f'固定对比 · {key}');data.lens=setup['lensMillimetres'];data.sensor_width=36;data.clip_start=.05;data.clip_end=1000
        camera=bpy.data.objects.new(data.name,data);collection.objects.link(camera)
        camera.location=Vector(setup['position']);camera.rotation_euler=(Vector(setup['target'])-camera.location).to_track_quat('-Z','Y').to_euler()
        camera['presentationOnly']=True;scene.camera=camera
        scene.render.filepath=str(args.review_dir/f'{args.phase}-{key}.png')
        bpy.ops.render.render(write_still=True)
        renders.append({'id':key,'path':str(Path(scene.render.filepath).relative_to(ROOT)),**setup,'sensorWidthMillimetres':36,'rotationEulerRadians':list(camera.rotation_euler)})
    assert geometry_before==helper.geometry_fingerprint(imported)
    assert materials_before==helper.material_fingerprint(imported)
    assert sha(args.blend)==source_sha
    report={'status':'passed','phase':args.phase,'sourceBlend':str(args.blend.relative_to(ROOT)),
      'sourceBlendSha256Before':source_sha,'sourceBlendSha256After':sha(args.blend),'embeddedSourceGlbSha256':scene.get('sourceGlbSha256'),
      'sourceGeometryUnchanged':True,'sourceMaterialsUnchanged':True,'projectSaved':False,'readChangingSourceGeometry':False,
      'blenderVersion':bpy.app.version_string,'resolution':[1280,900],'cpuThreads':4,'samples':32,'renders':renders,
      'comparisonPolicy':'Identical fixed camera coordinates, lens and render resolution for before/after; only frozen .blend mesh differs.'}
    (args.review_dir/f'{args.phase}-render-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print('GALLERY_COMPARISON_REPORT',json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
