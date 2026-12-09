#!/usr/bin/env python3
"""Read-only fixed-camera comparison of Boxue's boundary-side lane.

Render the frozen old .blend for before, then the updated .blend for after.
No source JSON is used to recreate geometry; materials and lights are retained.
"""
from pathlib import Path
import argparse,hashlib,importlib.util,json,sys
import bpy
from mathutils import Vector

ROOT=Path(__file__).resolve().parents[1]
CAMERAS={
  'lane-plan':{'position':[48,8,100],'target':[48,8,0],'orthoScale':80},
  'lane-walk-north':{'position':[53.4,-12,2.1],'target':[53.4,24,1.9],'lensMillimetres':24.5},
  'lane-south-interface':{'position':[82,-44,58],'target':[49,-10,0],'orthoScale':55},
}


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--blend',required=True,type=Path)
    parser.add_argument('--phase',required=True,choices=['before','after'])
    parser.add_argument('--expected-blend-sha')
    parser.add_argument('--review-dir',type=Path,default=ROOT/'artifacts/boxue-lane-straightening/blender')
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:]if'--'in sys.argv else[])
    args.blend=args.blend.resolve();args.review_dir=args.review_dir.resolve();args.review_dir.mkdir(parents=True,exist_ok=True)
    before_sha=sha(args.blend)
    if args.expected_blend_sha and before_sha!=args.expected_blend_sha:raise ValueError('Frozen blend hash differs')
    bpy.ops.wm.open_mainfile(filepath=str(args.blend));scene=bpy.context.scene
    spec=importlib.util.spec_from_file_location('road_review',ROOT/'scripts/render-road-network-blend.py')
    helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
    imported=[o for o in scene.objects if'importedSourceEntityId'in o]
    geom=helper.geometry_fingerprint(imported);materials=helper.material_fingerprint(imported)
    lights=[(o.name,tuple(o.matrix_world),o.data.energy,tuple(o.data.color))for o in scene.objects if o.type=='LIGHT']
    scene.render.engine='CYCLES';scene.cycles.device='CPU';scene.cycles.samples=32;scene.cycles.use_denoising=True
    scene.cycles.transparent_max_bounces=16
    scene.render.threads_mode='FIXED';scene.render.threads=4
    scene.render.resolution_x=1280;scene.render.resolution_y=900;scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'
    collection=bpy.data.collections.new('博学侧巷固定对比 · 临时不保存');scene.collection.children.link(collection)
    renders=[]
    for id_,setup in CAMERAS.items():
        data=bpy.data.cameras.new(f'博学侧巷固定机位 · {id_}');data.sensor_width=36;data.clip_start=.05;data.clip_end=1000
        if'orthoScale'in setup:data.type='ORTHO';data.ortho_scale=setup['orthoScale']
        else:data.lens=setup['lensMillimetres']
        camera=bpy.data.objects.new(data.name,data);collection.objects.link(camera)
        camera.location=Vector(setup['position']);camera.rotation_euler=(Vector(setup['target'])-camera.location).to_track_quat('-Z','Y').to_euler()
        camera['presentationOnly']=True;scene.camera=camera;scene.render.filepath=str(args.review_dir/f'{args.phase}-{id_}.png')
        bpy.ops.render.render(write_still=True)
        renders.append({'id':id_,'path':str(Path(scene.render.filepath).relative_to(ROOT)),**setup,'sensorWidthMillimetres':36,
           'rotationEulerRadians':list(camera.rotation_euler)})
    assert geom==helper.geometry_fingerprint(imported)
    assert materials==helper.material_fingerprint(imported)
    assert lights==[(o.name,tuple(o.matrix_world),o.data.energy,tuple(o.data.color))for o in scene.objects if o.type=='LIGHT']
    assert sha(args.blend)==before_sha
    report={'status':'passed','phase':args.phase,'sourceBlend':str(args.blend.relative_to(ROOT)),
      'sourceBlendSha256Before':before_sha,'sourceBlendSha256After':sha(args.blend),'sourceGlbSha256':scene.get('sourceGlbSha256'),
      'geometryUnchanged':True,'materialsUnchanged':True,'lightingUnchanged':True,'projectSaved':False,
      'blenderVersion':bpy.app.version_string,'cpuThreads':4,'samples':32,'resolution':[1280,900],'renders':renders,
      'policy':'Read-only frozen Blender project. Only temporary camera and render settings; identical camera setup for before/after.'}
    (args.review_dir/f'{args.phase}-render-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print('BOXUE_LANE_RENDER_REPORT',json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
