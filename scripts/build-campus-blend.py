#!/usr/bin/env python3
"""Import the actual delivered GLB in Blender and save an editable review file.

Example (no mesh coordinates are edited):
 /snap/blender/7803/blender --background --factory-startup --threads 4 \
   --python scripts/build-campus-blend.py -- --input public/models/handan-no1-congtai-structure.glb \
   --output public/models/handan-no1-congtai.blend
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import struct
import sys

import bpy
from mathutils import Matrix, Vector
from bpy_extras.object_utils import world_to_camera_view
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
ENTITY_NAMES = {'science': '科学馆', 'library': '图书馆', 'boxue': '博学楼', 'lizhi': '励志楼',
                'chaoyue': '超越楼', 'shiben': '师本楼', 'dorm-male': '男生宿舍候选',
                'dorm-female': '女生宿舍候选', 'lab': '场边长楼', 'science-north-hall': '科学馆北侧大厅',
                'boxue-boundary-low': '博学东侧边界低楼'}


def plain(value):
    if hasattr(value, 'to_dict'): return {k: plain(v) for k, v in value.to_dict().items()}
    if hasattr(value, 'to_list'): return [plain(v) for v in value.to_list()]
    if isinstance(value, dict): return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)): return [plain(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None: return value
    return str(value)


def read_glb(path):
    data = path.read_bytes()
    if data[:4] != b'glTF' or struct.unpack_from('<I', data, 4)[0] != 2:
        raise ValueError('Input must be an actual glTF 2.0 binary file')
    if struct.unpack_from('<I', data, 8)[0] != len(data): raise ValueError('GLB byte length is invalid')
    offset, document, binary = 12, None, None
    while offset < len(data):
        length, kind = struct.unpack_from('<II', data, offset)
        payload = data[offset+8:offset+8+length]
        if kind == 0x4E4F534A: document = json.loads(payload)
        elif kind == 0x004E4942: binary = payload
        offset += 8 + length
    if document is None or binary is None: raise ValueError('Input GLB lacks JSON or BIN chunk')
    return data, document, binary


def node_transform(node):
    if 'matrix' in node: return np.array(node['matrix'], dtype=float).reshape(4, 4).T
    location = Vector(node.get('translation', [0, 0, 0]))
    scale = Vector(node.get('scale', [1, 1, 1]))
    x, y, z, w = node.get('rotation', [0, 0, 0, 1])
    from mathutils import Quaternion
    return np.array(Matrix.LocRotScale(location, Quaternion((w, x, y, z)), scale))


def source_summary(document, binary):
    converted_positions, all_positions, entity_positions = [], [], {}
    source_parts = set()
    node_records = []
    axis = np.array([[1., 0, 0], [0, 0, -1.], [0, 1., 0]])
    def visit(index, parent):
        node = document['nodes'][index]
        world = parent @ node_transform(node)
        extras = node.get('extras', {})
        entity, part = extras.get('entityId'), extras.get('partId')
        if part: source_parts.add(part)
        node_records.append({'index': index, 'name': node.get('name'), 'extras': extras})
        if 'mesh' in node:
            for primitive in document['meshes'][node['mesh']]['primitives']:
                attribute = primitive.get('attributes', {}).get('POSITION')
                if attribute is None: continue
                accessor = document['accessors'][attribute]
                view = document['bufferViews'][accessor['bufferView']]
                if accessor['componentType'] != 5126 or accessor['type'] != 'VEC3':
                    raise ValueError('Position accessor must be float VEC3')
                offset = view.get('byteOffset', 0) + accessor.get('byteOffset', 0)
                points = np.ndarray((accessor['count'], 3), dtype='<f4', buffer=binary,
                                    offset=offset, strides=(view.get('byteStride', 12), 4)).astype(float)
                points = points @ world[:3, :3].T + world[:3, 3]
                if not np.isfinite(points).all(): raise ValueError('Source GLB has non-finite positions')
                all_positions.append(points)
                converted = points @ axis.T
                converted_positions.append(converted)
                if entity: entity_positions.setdefault(entity, []).append(converted)
        for child in node.get('children', []): visit(child, world)
    for root in document['scenes'][document.get('scene', 0)]['nodes']:
        visit(root, np.eye(4))
    positions = np.concatenate(converted_positions)
    return {'gltfBounds': [np.concatenate(all_positions).min(0).tolist(), np.concatenate(all_positions).max(0).tolist()],
            'blenderExpectedBounds': [positions.min(0).tolist(), positions.max(0).tolist()],
            'partIds': sorted(source_parts), 'nodes': node_records,
            'entities': {key: [np.concatenate(value).min(0).tolist(), np.concatenate(value).max(0).tolist()] for key, value in entity_positions.items()},
            'positionCount': len(positions)}


def mesh_bounds(objects):
    positions = []
    for obj in objects:
        if obj.type != 'MESH': continue
        points = np.empty(len(obj.data.vertices) * 3, dtype=np.float64)
        obj.data.vertices.foreach_get('co', points)
        points = points.reshape(-1, 3)
        world = np.array(obj.matrix_world)
        positions.append(points @ world[:3, :3].T + world[:3, 3])
    values = np.concatenate(positions)
    if not np.isfinite(values).all(): raise ValueError('Imported mesh contains non-finite vertices')
    return [values.min(0).tolist(), values.max(0).tolist()]


def bounds_union(bounds):
    values = np.array(bounds)
    return [values[:, 0].min(0).tolist(), values[:, 1].max(0).tolist()]


def new_collection(name, parent):
    collection = bpy.data.collections.new(name)
    parent.children.link(collection)
    return collection


def entity_of(obj):
    current = obj
    while current:
        if current.get('entityId'): return str(current['entityId'])
        current = current.parent
    return 'site'


def organize(imported, source):
    campus = new_collection('校园原始导入 · 按源实体分组', bpy.context.scene.collection)
    campus['sourcePolicy'] = 'Imported mesh coordinates, object transforms and parent hierarchy are preserved.'
    collections = {}
    original_extras = {row['name']: row['extras'] for row in source['nodes'] if row.get('name')}
    for obj in imported:
        entity = entity_of(obj)
        if entity not in collections:
            collections[entity] = new_collection(f'{ENTITY_NAMES.get(entity, entity)} · {entity}', campus)
            collections[entity]['entityId'] = entity
        # Collection relinking does not change parentage or object transforms.
        for collection in list(obj.users_collection): collection.objects.unlink(obj)
        collections[entity].objects.link(obj)
        obj['importedSourceEntityId'] = entity
        if obj.name in original_extras:
            # A JSON copy also retains heterogeneous arrays unsupported by
            # Blender's native typed ID-property arrays.
            obj['sourceExtrasJson'] = json.dumps(original_extras[obj.name], ensure_ascii=False)
    return campus, collections


def configure_glass(imported):
    changes = []
    for obj in imported:
        detail = str(obj.get('detailMaterial', '')).lower()
        if obj.type != 'MESH' or 'glass' not in detail: continue
        for index, slot in enumerate(obj.material_slots):
            if not slot.material: continue
            mat = slot.material.copy(); mat.name = f'{obj.name} · 可编辑玻璃 {index+1}'
            slot.material = mat
            mat['presentationOnly'] = True
            mat['sourceDetailMaterial'] = detail
            if not mat.use_nodes: mat.use_nodes = True
            shader = next((node for node in mat.node_tree.nodes if node.type == 'BSDF_PRINCIPLED'), None)
            if not shader: continue
            original = {name: plain(shader.inputs[name].default_value) for name in ['Base Color', 'Metallic', 'Roughness', 'Alpha']}
            mat['sourceShaderSettingsJson'] = json.dumps(original, ensure_ascii=False)
            alpha = .43 if 'pale' in detail else .62
            shader.inputs['Alpha'].default_value = alpha
            shader.inputs['Metallic'].default_value = .08
            shader.inputs['Roughness'].default_value = .24
            if 'Transmission Weight' in shader.inputs: shader.inputs['Transmission Weight'].default_value = .32
            if 'IOR' in shader.inputs: shader.inputs['IOR'].default_value = 1.45
            if hasattr(mat, 'surface_render_method'): mat.surface_render_method = 'DITHERED'
            elif hasattr(mat, 'blend_method'): mat.blend_method = 'BLEND'
            changes.append({'object': obj.name, 'material': mat.name, 'sourceDetailMaterial': detail,
                            'alpha': alpha, 'note': 'Presentation material only; no window opening or interior geometry inferred.'})
    return changes


def configure_coplanar_rendering(imported):
    """Keep source faces; avoid trapped secondary rays at overlapping roof caps.

    Independently extruded wings/gallery slabs have coincident outer roof caps;
    separately retained road/plaza observations can also overlap coplanarly.
    Cycles can produce black rectangles at those intersections although all cap
    normals point up. Camera rays retain the complete original shader. Only a
    secondary ray encountering a backface passes through, as it would at the
    exit of a closed volume. Setting the added Value node to 0 restores the
    original material output; no faces, normals or vertices are changed.
    """
    changes = []
    for obj in imported:
        surface_kind = str(obj.get('type', obj.get('kind', '')))
        original_structure = 'polygon' in obj
        paved_surface = surface_kind in {'road', 'walkway', 'plaza', 'lane', 'curb'}
        if obj.type != 'MESH' or not obj.get('partId') or not (original_structure or paved_surface):
            continue
        for slot in obj.material_slots:
            source = slot.material
            if not source or not source.use_nodes: continue
            material = source.copy()
            material.name = f'{obj.name} · 共面光线兼容'
            slot.material = material
            nodes, links = material.node_tree.nodes, material.node_tree.links
            output = next((n for n in nodes if n.type == 'OUTPUT_MATERIAL'), None)
            if not output or not output.inputs['Surface'].is_linked: continue
            original_output = output.inputs['Surface'].links[0].from_socket
            geometry = nodes.new('ShaderNodeNewGeometry')
            geometry.label = '不改源法线；只判断光线击中哪一面'
            path = nodes.new('ShaderNodeLightPath')
            invert = nodes.new('ShaderNodeMath'); invert.operation = 'SUBTRACT'
            invert.inputs[0].default_value = 1
            links.new(path.outputs['Is Camera Ray'], invert.inputs[1])
            multiply = nodes.new('ShaderNodeMath'); multiply.operation = 'MULTIPLY'
            links.new(geometry.outputs['Backfacing'], multiply.inputs[0])
            links.new(invert.outputs[0], multiply.inputs[1])
            enable = nodes.new('ShaderNodeValue')
            enable.name = 'Compatibility strength (0 = original)'
            enable.label = '兼容强度：0恢复原始材质，1避免叠面黑片'
            enable.outputs[0].default_value = 1
            enabled_factor = nodes.new('ShaderNodeMath'); enabled_factor.operation = 'MULTIPLY'
            links.new(multiply.outputs[0], enabled_factor.inputs[0]); links.new(enable.outputs[0], enabled_factor.inputs[1])
            transparent = nodes.new('ShaderNodeBsdfTransparent')
            mix = nodes.new('ShaderNodeMixShader')
            mix.label = '相机保留完整表面，仅二次光线穿过背面'
            links.new(enabled_factor.outputs[0], mix.inputs[0])
            links.new(original_output, mix.inputs[1]); links.new(transparent.outputs[0], mix.inputs[2])
            links.new(mix.outputs[0], output.inputs['Surface'])
            material['presentationOnly'] = True
            material['sourceMaterialName'] = source.name
            material['compatibilityPolicy'] = 'Camera retains original shader. Non-camera rays pass through backfaces to prevent coincident roof-cap/road/plaza black patches. Source vertices/faces/normals unchanged; set Value node to 0 to disable.'
            changes.append({'object': obj.name, 'partId': str(obj['partId']), 'material': material.name,
                            'sourceMaterial': source.name, 'cameraSurfaceUnchanged': True,
                            'geometryChanged': False, 'disableNode': enable.name})
    return changes


def point_camera(camera, position, target):
    camera.location = Vector(position)
    camera.rotation_euler = (Vector(target) - camera.location).to_track_quat('-Z', 'Y').to_euler()


def camera_for_bounds(name, bounds, direction, collection, aspect, top=False):
    minimum, maximum = map(Vector, bounds)
    target = (minimum + maximum) / 2
    corners = [Vector((x, y, z)) for x in [minimum.x, maximum.x] for y in [minimum.y, maximum.y] for z in [minimum.z, maximum.z]]
    size = maximum - minimum
    data = bpy.data.cameras.new(name); data.type = 'ORTHO'; data.clip_end = 3000
    obj = bpy.data.objects.new(name, data); collection.objects.link(obj)
    position = target + Vector(direction).normalized() * max(size.length * 1.6, 60)
    point_camera(obj, position, target)
    rotation = obj.rotation_euler.to_matrix().transposed()
    local = [rotation @ (corner - target) for corner in corners]
    horizontal = max(p.x for p in local) - min(p.x for p in local)
    vertical = max(p.y for p in local) - min(p.y for p in local)
    # Blender's AUTO/HORIZONTAL sensor fit defines ortho_scale as frame width.
    # Use the projected union, rather than a camera distance or height guess.
    data.ortho_scale = max(horizontal, vertical * aspect) * 1.16
    obj['presentationOnly'] = True
    obj['purposeZh'] = '核对镜头；按原几何包围盒取景，不移动或缩放建筑。'
    obj['northOrientation'] = 'Blender +Y = campus north; Blender +X = east; +Z = up'
    return obj


def presentation(scene, imported_bounds, entity_bounds, resolution):
    display = new_collection('查看与渲染 · 非测绘内容', scene.collection)
    scene.unit_settings.system = 'METRIC'; scene.unit_settings.scale_length = 1
    world = bpy.data.worlds.new('柔和日光 · 仅展示')
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs['Color'].default_value = (.75, .82, .9, 1)
    world.node_tree.nodes['Background'].inputs['Strength'].default_value = .45
    scene.world = world
    sun_data = bpy.data.lights.new('日照 · 仅展示', 'SUN'); sun_data.energy = 2.2; sun_data.angle = math.radians(18)
    sun = bpy.data.objects.new(sun_data.name, sun_data); display.objects.link(sun)
    sun.rotation_euler = (math.radians(24), math.radians(-25), math.radians(-35))
    area_data = bpy.data.lights.new('北侧柔光 · 仅展示', 'AREA'); area_data.energy = 1800; area_data.shape = 'DISK'; area_data.size = 100
    area = bpy.data.objects.new(area_data.name, area_data); display.objects.link(area)
    center = (Vector(imported_bounds[0]) + Vector(imported_bounds[1])) / 2
    point_camera(area, center + Vector((-60, 70, 100)), center)
    # A neutral stage sits below imported ground and never covers a road/void.
    low, high = map(Vector, imported_bounds)
    stage = bpy.data.meshes.new('中性底面 · 非校园边界')
    margin, z = 30, low.z - .08
    stage.from_pydata([(low.x-margin, low.y-margin, z), (high.x+margin, low.y-margin, z),
                       (high.x+margin, high.y+margin, z), (low.x-margin, high.y+margin, z)], [], [(0, 1, 2, 3)])
    ground = bpy.data.objects.new(stage.name, stage); display.objects.link(ground)
    ground['presentationOnly'] = True
    material = bpy.data.materials.new('暖灰底面 · 仅展示'); material.diffuse_color = (.72, .73, .68, 1); material.use_nodes = True
    material.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (.72, .73, .68, 1)
    material.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = 1
    ground.data.materials.append(material)
    aspect = 1.5
    local = bounds_union([entity_bounds[e] for e in ['science', 'library'] if e in entity_bounds])
    cameras = {
        'library-science-north': camera_for_bounds('两馆 · 北侧斜视', local, (-.5, 1, .75), display, aspect),
        'library-science-plan': camera_for_bounds('两馆 · 北向上俯视', local, (0, 0, 1), display, aspect, True),
        'campus-plan': camera_for_bounds('全校 · 北向上俯视', imported_bounds, (0, 0, 1), display, aspect, True),
    }
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'; scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.resolution_x = resolution
    scene.render.resolution_y = round(resolution / aspect)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.film_transparent = False
    scene.view_settings.view_transform = 'AgX'
    return cameras


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=ROOT / 'public/models/handan-no1-congtai-structure.glb')
    parser.add_argument('--output', type=Path, default=ROOT / 'public/models/handan-no1-congtai.blend')
    parser.add_argument('--review-dir', type=Path, default=ROOT / 'artifacts/blender-review')
    parser.add_argument('--resolution', type=int, default=1350)
    parser.add_argument('--samples', type=int, default=24)
    parser.add_argument('--skip-render', action='store_true')
    parser.add_argument('--draft', action='store_true', help='Label a pipeline test, never the final geometry delivery')
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    source_path, output, review = args.input.resolve(), args.output.resolve(), args.review_dir.resolve()
    review.mkdir(parents=True, exist_ok=True); output.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0
    # Keep Blender's optional file-browser thumbnail cache in the allowed review
    # directory, rather than attempting to write the user's read-only home.
    os = __import__('os')
    os.environ['XDG_CACHE_HOME'] = str(review / 'cache')
    data, gltf, binary = read_glb(source_path)
    source = source_summary(gltf, binary)
    bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
    bpy.ops.import_scene.gltf(filepath=str(source_path), import_pack_images=True, merge_vertices=False)
    imported = list(bpy.context.scene.objects)
    before = {o.name: np.array(o.matrix_world).copy() for o in imported}
    actual_bounds = mesh_bounds(imported)
    discrepancy = float(np.max(np.abs(np.array(actual_bounds) - np.array(source['blenderExpectedBounds']))))
    if discrepancy > .002: raise ValueError(f'glTF-to-Blender bounds conversion differs by {discrepancy}m')
    _, collections = organize(imported, source)
    if any(not np.array_equal(before[o.name], np.array(o.matrix_world)) for o in imported):
        raise ValueError('Collection organization changed a source transform')
    parts = {str(o.get('partId')) for o in imported if o.get('partId')}
    missing = sorted(set(source['partIds']) - parts)
    if missing: raise ValueError(f'Source part identities missing after real import: {missing}')
    props = {o.name: {k: plain(v) for k, v in o.items()} for o in imported}
    glass = configure_glass(imported)
    coplanar = configure_coplanar_rendering(imported)
    scene = bpy.context.scene
    cameras = presentation(scene, actual_bounds, source['entities'], args.resolution)
    bpy.context.view_layer.update()
    local_bounds = bounds_union([source['entities'][e] for e in ['science', 'library'] if e in source['entities']])
    camera_checks = {}
    for key, camera in cameras.items():
        bounds = actual_bounds if key == 'campus-plan' else local_bounds
        corners = [Vector((x, y, z)) for x in [bounds[0][0], bounds[1][0]] for y in [bounds[0][1], bounds[1][1]] for z in [bounds[0][2], bounds[1][2]]]
        projected = [world_to_camera_view(scene, camera, point) for point in corners]
        camera_checks[key] = {'allSourceBoundsCornersVisible': all(0 <= p.x <= 1 and 0 <= p.y <= 1 and p.z > 0 for p in projected),
                              'frameCoordinates': [list(p) for p in projected]}
        if not camera_checks[key]['allSourceBoundsCornersVisible']:
            raise ValueError(f'Camera {key} crops its intended source geometry bounds')
    scene.cycles.samples = args.samples
    scene.cycles.transparent_max_bounces = 16
    scene.camera = cameras['library-science-north']
    scene['sourceGlb'] = str(source_path.relative_to(ROOT))
    scene['sourceGlbSha256'] = hashlib.sha256(data).hexdigest()
    scene['coordinatePolicy'] = 'Native glTF Y-up -> Blender Z-up: (x,y,z) -> (x,-z,y); unit scale 1. No model transforms edited.'
    scene['qualificationZh'] = '视频与全景约束的可编辑结构解释，仍含尺寸与遮挡区估计；灯光、相机和玻璃材质仅供查看。'
    scene['draftPipelineTest'] = args.draft
    readme = bpy.data.texts.new('阅读说明 · 模型来源与边界')
    readme.write(f'''邯郸一中丛台校区 · 可编辑 Blender 文件\n\n导入源：{source_path.name}\nSHA256：{scene['sourceGlbSha256']}\n\n所有原始mesh坐标、对象变换、父子结构保持；集合仅按entityId重组。原partId、entityId、evidence等glTF extras保留为自定义属性。\n坐标：Blender X东、Y北、Z上；gltf(x,y,z)映射为(x,-z,y)，没有额外缩放。米制单位沿用来源近似尺度，不是测绘。\n\n单独“查看与渲染”集合仅含镜头、日光与低于原地面的中性底面；材质透明度是展示调整，不代表已重建室内或窗洞。无树木遮挡、不补未观测校园。\n\n结构屋顶交叠的共面面片会在Cycles产生黑色二次光线路径伪影。本文件保留所有源面、顶点与法线，只在结构材质中让非相机射线穿过背面；相机仍看原始完整表面。每个新增材质节点“Compatibility strength (0 = original)”设0即可关闭兼容并恢复源shader。原材质数据也保留。\n\nSource extras完整快照保存在本文件另一Text及外部import-report.json。导入流程未连接、合并或重网格化各建筑。\n本文件为{'导入流程草稿测试，待最终GLB后重建' if args.draft else '从最终源GLB真实导入的交付文件'}。\n''')
    bpy.data.texts.new('源GLB自定义属性快照.json').write(json.dumps(props, ensure_ascii=False, indent=2))
    bpy.data.texts.new('原始GLTF节点extras完整记录.json').write(json.dumps(source['nodes'], ensure_ascii=False, indent=2))
    # Store a useful opening viewport without moving the model.
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                area.spaces.active.region_3d.view_perspective = 'CAMERA'
                area.spaces.active.shading.type = 'MATERIAL'
    bpy.ops.object.select_all(action='DESELECT')
    bpy.ops.wm.save_as_mainfile(filepath=str(output), check_existing=False)
    render_paths = {}
    if not args.skip_render:
        for key in ['library-science-north', 'library-science-plan', 'campus-plan']:
            scene.camera = cameras[key]
            path = review / f'{key}.png'
            scene.render.filepath = str(path)
            bpy.ops.render.render(write_still=True)
            render_paths[key] = str(path.relative_to(ROOT))
        scene.camera = cameras['library-science-north']
        bpy.ops.wm.save_as_mainfile(filepath=str(output), check_existing=False)
    report = {'status': 'passed', 'draft': args.draft, 'createdAt': datetime.now(timezone.utc).isoformat(),
              'blenderVersion': bpy.app.version_string, 'input': str(source_path.relative_to(ROOT)),
              'sourceSha256': hashlib.sha256(data).hexdigest(), 'sourceBytes': len(data),
              'output': str(output.relative_to(ROOT)), 'outputBytes': output.stat().st_size,
              'coordinateMapping': '(gltf x,y,z) -> (Blender x,-z,y); X east, Y north, Z up; scale 1',
              'sourceGltfBounds': source['gltfBounds'], 'expectedBlenderBounds': source['blenderExpectedBounds'],
              'actualBlenderBounds': actual_bounds, 'boundsMaxDifferenceMeters': discrepancy,
              'importedObjects': len(imported), 'meshObjects': sum(o.type == 'MESH' for o in imported),
              'vertices': sum(len(o.data.vertices) for o in imported if o.type == 'MESH'),
              'triangles': sum(sum(len(p.vertices)-2 for p in o.data.polygons) for o in imported if o.type == 'MESH'),
              'sourcePartIds': source['partIds'], 'importedPartIds': sorted(parts), 'missingPartIds': missing,
              'entityCollections': {key: {'name': value.name, 'objects': len(value.objects)} for key, value in collections.items()},
              'sourceTransformsUnchanged': True, 'originalExtrasSnapshot': props,
              'glassPresentationChanges': glass, 'renders': render_paths,
              'coplanarSecondaryRayCompatibility': coplanar,
              'cameraFramingChecks': camera_checks,
              'limitations': ['The source model remains a video/panorama-constrained interpretation, not a survey.',
                             'Cameras, lights, neutral stage and glass material settings are presentation-only.',
                             'No new reliable garden/courtyard camera pose resulted from the three saved v2 LightGlue experiments.']}
    # Reopen the saved .blend in the actual Blender application. This catches a
    # successful import followed by a broken/incomplete editable delivery.
    bpy.ops.wm.open_mainfile(filepath=str(output))
    reopened = [o for o in bpy.context.scene.objects if 'importedSourceEntityId' in o]
    reopened_parts = {str(o.get('partId')) for o in reopened if o.get('partId')}
    reopened_bounds = mesh_bounds(reopened)
    report['savedFileReopened'] = {
        'importedObjects': len(reopened), 'meshObjects': sum(o.type == 'MESH' for o in reopened),
        'allSourcePartIdsPresent': set(source['partIds']).issubset(reopened_parts),
        'boundsMaxDifferenceFromImportedMeters': float(np.max(np.abs(np.array(reopened_bounds)-np.array(actual_bounds)))),
        'embeddedSourceExtrasTextPresent': '源GLB自定义属性快照.json' in bpy.data.texts,
        'sourceSha256Matches': bpy.context.scene.get('sourceGlbSha256') == report['sourceSha256'],
    }
    reopen = report['savedFileReopened']
    if (reopen['importedObjects'] != report['importedObjects'] or not reopen['allSourcePartIdsPresent']
            or reopen['boundsMaxDifferenceFromImportedMeters'] > 1e-7 or not reopen['sourceSha256Matches']):
        raise ValueError('Saved .blend did not pass actual reopen checks')
    (review / 'import-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print('CAMPUS_BLENDER_REPORT', json.dumps({k: v for k, v in report.items() if k not in ['originalExtrasSnapshot', 'sourcePartIds', 'importedPartIds', 'entityCollections', 'glassPresentationChanges']}, ensure_ascii=False))


if __name__ == '__main__': main()
