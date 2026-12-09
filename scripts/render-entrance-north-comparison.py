#!/usr/bin/env python3
"""Read-only, fixed-camera Blender comparison of the gate and north sports area.

Campus axes are X east/Y up/Z south; imported Blender coordinates are
(X, -Z, Y).  The before project's missing buildings remain missing.
"""
from pathlib import Path
import argparse
import hashlib
import importlib.util
import json
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
CAMERAS = {
    'gate-from-north': {
        'positionCampus': [-2, 10, -128], 'targetCampus': [-2, 4, -94],
        'lensMillimetres': 28,
    },
    'sports-north-overview': {
        'positionCampus': [-60, 50, 12], 'targetCampus': [-110, 7, -46],
        'lensMillimetres': 32,
    },
    'sports-north-front': {
        'positionCampus': [-100, 8, -8], 'targetCampus': [-101, 5, -42],
        'lensMillimetres': 24,
    },
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def blender_position(campus):
    return Vector((campus[0], -campus[2], campus[1]))


def lighting_fingerprint(scene):
    lights = [dict(name=o.name, type=o.data.type, matrixWorld=[list(row) for row in o.matrix_world],
                   energy=o.data.energy, color=list(o.data.color)) for o in scene.objects if o.type == 'LIGHT']
    world = scene.world
    nodes = []
    if world and world.use_nodes:
        for node in world.node_tree.nodes:
            inputs = []
            for socket in node.inputs:
                if not hasattr(socket, 'default_value'):
                    continue
                value = socket.default_value
                if not isinstance(value, (str, int, float, bool)):
                    try:
                        value = list(value)
                    except TypeError:
                        value = str(value)
                inputs.append([socket.identifier, value])
            nodes.append(dict(name=node.name, type=node.bl_idname, inputs=inputs))
    return dict(lights=lights, worldColor=list(world.color) if world else None, worldNodes=nodes,
                viewTransform=scene.view_settings.view_transform, look=scene.view_settings.look,
                exposure=scene.view_settings.exposure, gamma=scene.view_settings.gamma)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--blend', type=Path, required=True)
    parser.add_argument('--phase', choices=['before', 'after'], required=True)
    parser.add_argument('--expected-blend-sha')
    parser.add_argument('--review-dir', type=Path, default=ROOT / 'artifacts/entrance-north-review/blender')
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    args.blend = args.blend.resolve()
    args.review_dir = args.review_dir.resolve()
    args.review_dir.mkdir(parents=True, exist_ok=True)
    before_sha = sha(args.blend)
    if args.expected_blend_sha and before_sha != args.expected_blend_sha:
        raise ValueError('Archived Blender baseline hash differs')
    bpy.ops.wm.open_mainfile(filepath=str(args.blend))
    scene = bpy.context.scene
    spec = importlib.util.spec_from_file_location('read_only_fingerprints', ROOT / 'scripts/render-road-network-blend.py')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    meshes = [o for o in scene.objects if o.type == 'MESH']
    before_geometry = helper.geometry_fingerprint(meshes)
    before_materials = helper.material_fingerprint(meshes)
    before_lighting = lighting_fingerprint(scene)
    frozen = dict(coordinateConvention='Blender = (campus X, -campus Z, campus Y)',
                  resolution=[1280, 900], sensorWidthMillimetres=36, cameras=CAMERAS)
    frozen_path = args.review_dir / 'frozen-cameras.json'
    if frozen_path.exists() and json.loads(frozen_path.read_text()) != frozen:
        raise ValueError('Comparison camera contract differs from the existing before baseline')
    if not frozen_path.exists():
        if args.phase != 'before':
            raise ValueError('Render the frozen before cameras before the after comparison')
        dump(frozen_path, frozen)

    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 32
    scene.cycles.use_denoising = True
    scene.cycles.transparent_max_bounces = 16
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = 4
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 900
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    temporary = bpy.data.collections.new('北门与操场北侧固定对比 · 临时不保存')
    scene.collection.children.link(temporary)
    renders = []
    for name, setup in CAMERAS.items():
        data = bpy.data.cameras.new(f'北侧固定对比 · {name}')
        data.lens = setup['lensMillimetres']
        data.sensor_width = 36
        data.clip_start = .05
        data.clip_end = 1500
        camera = bpy.data.objects.new(data.name, data)
        temporary.objects.link(camera)
        camera.location = blender_position(setup['positionCampus'])
        target = blender_position(setup['targetCampus'])
        camera.rotation_euler = (target - camera.location).to_track_quat('-Z', 'Y').to_euler()
        camera['presentationOnly'] = True
        scene.camera = camera
        scene.render.filepath = str(args.review_dir / f'{args.phase}-{name}.png')
        print('NORTH_REVIEW_RENDER_START', name, flush=True)
        bpy.ops.render.render(write_still=True)
        renders.append(dict(id=name, path=str(Path(scene.render.filepath).relative_to(ROOT)), **setup,
                            positionBlender=list(camera.location), targetBlender=list(target),
                            rotationEulerRadians=list(camera.rotation_euler), sensorWidthMillimetres=36))

    if helper.geometry_fingerprint(meshes) != before_geometry:
        raise ValueError('Read-only rendering changed original geometry or transforms')
    if helper.material_fingerprint(meshes) != before_materials:
        raise ValueError('Read-only rendering changed original materials')
    if lighting_fingerprint(scene) != before_lighting:
        raise ValueError('Read-only rendering changed lighting or color management')
    if sha(args.blend) != before_sha:
        raise ValueError('Rendering changed the frozen Blender file')
    report = dict(status='passed', phase=args.phase, blenderVersion=bpy.app.version_string,
                  sourceBlend=str(args.blend.relative_to(ROOT)), sourceBlendSha256Before=before_sha,
                  sourceBlendSha256After=sha(args.blend), sourceGlbSha256=scene.get('sourceGlbSha256'),
                  geometryUnchanged=True, materialsUnchanged=True, lightingUnchanged=True,
                  projectSaved=False, samples=32, cpuThreads=4, resolution=[1280, 900],
                  meshCount=len(meshes), geometryFingerprints=before_geometry,
                  materialFingerprint=before_materials, lightingFingerprint=before_lighting,
                  renders=renders, cameraContract='frozen-cameras.json',
                  qualificationZh='仅对归档真实Blender工程换临时相机，原灯材质和模型坐标未变；before缺失的建筑如实留空。')
    dump(args.review_dir / f'{args.phase}-render-report.json', report)
    print('ENTRANCE_NORTH_RENDER_REPORT', json.dumps({k: v for k, v in report.items() if k != 'geometryFingerprints'}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
