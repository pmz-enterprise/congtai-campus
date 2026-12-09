#!/usr/bin/env python3
"""Project explicitly annotated video features into the solved campus frame.

The source pixel polygons, supporting track IDs, roof heights and rectification
displacements are retained. Roof and ground planes are never interchanged.
"""
from pathlib import Path
import argparse
import json
import numpy as np
import cv2
import pycolmap
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def load_transform(frame):
    t = frame['transform']['rawToCampus']
    scale = float(t['scale'])
    rotation = np.asarray(t['rotation'], float).reshape(3, 3)
    translation = np.asarray(t['translation'], float)
    if not np.isclose(np.linalg.det(rotation), 1, atol=1e-5):
        raise ValueError('Frame rotation must be proper, without mirror or shear')
    if not np.allclose(rotation @ rotation.T, np.eye(3), atol=1e-5):
        raise ValueError('Expected orthonormal rotation')
    return scale, rotation, translation


def polygon_mask(points, polygons):
    return np.array([any(cv2.pointPolygonTest(np.asarray(poly, np.float32), tuple(map(float, p)), False) >= 0
                         for poly in polygons) for p in points])


def rectify_rectangle(poly):
    # Keep this roof's own main direction, rather than force the campus axis.
    a = poly[1] - poly[0]
    a /= np.linalg.norm(a)
    b = np.array([-a[1], a[0]])
    basis = np.column_stack([a, b])
    origin = poly.mean(0)
    q = (poly - origin) @ basis
    lo, hi = q.min(0), q.max(0)
    corners = np.array([[lo[0], lo[1]], [hi[0], lo[1]], [hi[0], hi[1]], [lo[0], hi[1]]])
    return corners @ basis.T + origin


def project_features(frame_path, annotation_path, output):
    frame = json.loads(frame_path.read_text())
    annotations = json.loads(annotation_path.read_text())
    scale, rotation, translation = load_transform(frame)
    rec = pycolmap.Reconstruction(ROOT / annotations['sourceModel'])
    by_name = {im.name: im for im in rec.images.values()}
    out = {'schemaVersion': 1, 'coordinateSystem': frame.get('axes'),
           'sourceAnnotations': str(annotation_path.relative_to(ROOT)),
           'features': [], 'unresolved': []}
    review_dir = ROOT / 'reference/spatial-layout/landmarks'
    review_dir.mkdir(parents=True, exist_ok=True)
    for feature in annotations['features']:
        im = by_name[feature['image']]
        camera = rec.cameras[im.camera_id]
        supported = [p for p in im.points2D if p.has_point3D()]
        uv = np.array([p.xy for p in supported])
        ids = np.array([p.point3D_id for p in supported], np.int64)
        in_roi = polygon_mask(uv, feature['fitPolygons'])
        selected_ids = ids[in_roi]
        selected_ids = np.array([pid for pid in selected_ids if rec.points3D[pid].error <= 1.2], np.int64)
        raw = np.array([rec.points3D[pid].xyz for pid in selected_ids])
        if len(raw) < 3:
            out['unresolved'].append({'id': feature['id'], 'reason': 'Fewer than three actual roof tracks inside fit ROIs',
                                      'selectedTrackCount': len(raw)})
            continue
        points = scale * (raw @ rotation.T) + translation
        # Local trimming is recorded; it does not remove anything from the source reconstruction.
        median = float(np.median(points[:, 1]))
        mad = float(np.median(np.abs(points[:, 1] - median)))
        inlier = np.abs(points[:, 1] - median) <= max(.3, mad * 3)
        roof_y = float(np.median(points[inlier, 1]))
        pc = im.cam_from_world()
        cam_rotation = pc.rotation.matrix()
        center_raw = im.projection_center()
        center = scale * (rotation @ center_raw) + translation
        sections = feature.get('outlineSections', [{'image': feature['image'], 'pixels': feature.get('outlinePixels', [])}])
        traced = []
        for section in sections:
            sec_im = by_name[section['image']]
            sec_camera = rec.cameras[sec_im.camera_id]
            sec_center = scale * (rotation @ sec_im.projection_center()) + translation
            pixels = np.array(section['pixels'], dtype=float)
            rays_camera = np.column_stack([sec_camera.cam_from_img(pixels), np.ones(len(pixels))])
            rays_world = rays_camera @ sec_im.cam_from_world().rotation.matrix() @ rotation.T
            if np.any(np.abs(rays_world[:, 1]) < 1e-8):
                raise ValueError(f"A ray is parallel to the roof plane: {feature['id']}")
            distances = (roof_y - sec_center[1]) / rays_world[:, 1]
            if np.any(distances <= 0):
                raise ValueError(f"A roof intersection is behind its source camera: {feature['id']}")
            traced.extend(sec_center + distances[:, None] * rays_world)
        traced = np.asarray(traced)
        plan = traced[:, [0, 2]]
        rectified = rectify_rectangle(plan) if feature.get('rectify') == 'rectangle' else plan
        # Preserve every manually selected point and numeric uncertainty in output.
        result = {key: value for key, value in feature.items() if key not in ['fitPolygons', 'outlinePixels']}
        result.update(polygon=rectified.round(3).tolist(), height=round(roof_y, 3), baseY=0,
                      tracedPolygon=plan.round(3).tolist(),
                      heightFit={'trackIds': selected_ids.tolist(), 'trackCount': len(raw),
                                 'retainedTrackIds': selected_ids[inlier].tolist(),
                                 'heightMedianBeforeTrim': median, 'heightMAD': mad,
                                 'heightP10P90': np.percentile(points[:, 1], [10, 90]).tolist()},
                      reliability='Approximate roof outline projected vertically; ground wall/eave offsets not measured')
        out['features'].append(result)
        src = ROOT / 'artifacts/group-sfm/aerial-campus-coarse/images' / im.name
        board = Image.open(src).convert('RGB')
        dr = ImageDraw.Draw(board)
        for poly in feature['fitPolygons']:
            dr.line([tuple(p) for p in poly] + [tuple(poly[0])], fill='#58ff9c', width=3)
        if feature.get('outlinePixels'):
            dr.line([tuple(p) for p in feature['outlinePixels']] + [tuple(feature['outlinePixels'][0])], fill='#ffba55', width=3)
        for p in uv[in_roi]:
            x, y = p
            dr.ellipse((x - 2, y - 2, x + 2, y + 2), fill='#58ff9c')
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 18)
        dr.rectangle((0, 670, 1280, 720), fill='#16282a')
        dr.text((12, 680), f"{feature['id']} | {feature['seconds']}s | roof Y={roof_y:.2f} estimated m | {len(raw)} source tracks", font=font, fill='white')
        board.save(review_dir / f"{feature['id']}-source.jpg")
    # Region reviews may replace a coarse one-plane envelope with separately
    # measured stepped roofs. Their original source polygons, fitting tails,
    # and an explicit frame transform remain attached to the published parts.
    # Never combine coordinates from a different frame simply by file name.
    out['reviewedFeatureSets'] = []
    for review in annotations.get('reviewedFeatureSets', []):
        reviewed_path = ROOT / review['path']
        reviewed = json.loads(reviewed_path.read_text())
        source_transform = reviewed.get('sourceTransform')
        if source_transform is not None:
            if not np.isclose(source_transform['scale'], scale, rtol=1e-9) or not np.allclose(source_transform['rotation'], rotation, atol=1e-9) or not np.allclose(source_transform['translation'], translation, atol=1e-9):
                raise ValueError(f'Reviewed geometry uses a different campus frame: {reviewed_path}')
        selected = [p for p in reviewed['features'] if p.get('role', 'primary') == 'primary']
        if review.get('includeIds') is not None:
            selected = [p for p in selected if p['id'] in review['includeIds']]
        if not selected:
            raise ValueError(f'No reviewed primary parts available: {reviewed_path}')
        replaced_ids = review.get('replaceIds', [])
        previous = [p for p in out['features'] if p['id'] in replaced_ids]
        out['features'] = [p for p in out['features'] if p['id'] not in replaced_ids]
        out['features'].extend({**p, 'reviewedFeatureSource': review['path']} for p in selected)
        out['reviewedFeatureSets'].append({'path': review['path'], 'partIds': [p['id'] for p in selected],
            'replacedIds': replaced_ids, 'replacedGeometry': previous,
            'reasonZh': review.get('reasonZh'), 'limitations': reviewed.get('limitations', [])})
        out['unresolved'].extend(reviewed.get('unresolved', []))
        out.setdefault('entityNotes', {}).update(reviewed.get('entityNotes', {}))
        out.setdefault('relationships', []).extend(reviewed.get('relationships', []))
        out.setdefault('preservedOpenSpaces', []).extend(reviewed.get('preservedOpenSpaces', []))
    ids = [p['id'] for p in out['features']]
    if len(ids) != len(set(ids)):
        raise ValueError('A reviewed feature ID duplicates another part')
    for control in annotations.get('openSpaceControls', []):
        image = by_name[control['image']]
        camera = rec.cameras[image.camera_id]
        pixels = np.asarray(control['pixels'], float)
        rays = np.column_stack([camera.cam_from_img(pixels), np.ones(len(pixels))])
        rays = rays @ image.cam_from_world().rotation.matrix() @ rotation.T
        c = scale * (rotation @ image.projection_center()) + translation
        distances = -c[1] / rays[:, 1]
        if np.any(distances <= 0):
            raise ValueError(f"An open-space control is behind camera: {control['id']}")
        world = c + distances[:, None] * rays
        out.setdefault('preservedOpenSpaces', []).append({**control,
            'polygon': world[:, [0, 2]].round(3).tolist(), 'height': 0,
            'sourcePolicy': 'Visible outdoor ground excludes solid full-height building mass. This does not measure the complete courtyard perimeter.'})
    by_part = {p['id']: p for p in out['features']}
    for connection in annotations.get('connections', []):
        start = by_part[connection['fromPart']]
        end = by_part[connection['toPart']]
        a, b = [np.array(start['polygon'][i]) for i in connection['fromEdge']]
        c, d = [np.array(end['polygon'][i]) for i in connection['toEdge']]
        delta = d - c
        # Move the photographed low roof edge to its visible supporting wall
        # using a separate estimated low part. Neither source outline is moved.
        def perpendicular_foot(p):
            return c + delta * ((p - c) @ delta / (delta @ delta))
        roof = [a, b, perpendicular_foot(b), perpendicular_foot(a)]
        out['features'].append({**connection, 'polygon': np.asarray(roof).round(3).tolist(),
            'height': start['height'], 'baseY': 0, 'floors': 1, 'levels': [0, start['height']],
            'supportEdges': [1, 3], 'supportSpacing': 4,
            'reliability': '原片确认接墙；低屋面接缝尺寸与柱位为解释性估计',
            'derivedFrom': [connection['fromPart'], connection['toPart']],
            'sourcePolicy': 'Separate interpreted low connection; source roof polygons remain unchanged'})
    route_path = ROOT / 'reference/spatial-layout/routes/route-evidence.json'
    if route_path.exists():
        route_data = json.loads(route_path.read_text())
        out['groundFeatures'] = []
        out['unresolvedGroundFeatures'] = []
        kinds = {'road-surface': 'road', 'walkway': 'walkway', 'flowerbed': 'garden', 'hedge': 'hedge', 'gate': 'gate', 'fence': 'fence'}
        for source in route_data['frames']:
            name = source.get('registrationImageName')
            if not name or name not in by_name:
                continue
            source_im = by_name[name]
            source_camera = rec.cameras[source_im.camera_id]
            c = scale * (rotation @ source_im.projection_center()) + translation
            for annotation in source['annotations']:
                if annotation['kind'] not in kinds or annotation.get('projectionUse') == 'exclude-from-ground-projection':
                    continue
                if annotation['geometry'] != 'polygon':
                    # A visible edge alone gives neither road width nor a hedge footprint.
                    continue
                pixels = np.asarray(annotation['pixels'], float)
                rays = np.column_stack([source_camera.cam_from_img(pixels), np.ones(len(pixels))])
                rays = rays @ source_im.cam_from_world().rotation.matrix() @ rotation.T
                distances = -c[1] / rays[:, 1]
                if np.any(distances <= 0):
                    out['unresolved'].append({'id': annotation['id'], 'reason': 'Ground rays behind camera'})
                    continue
                world = c + distances[:, None] * rays
                result = {'id': annotation['id'].replace('/', '-'), 'kind': kinds[annotation['kind']],
                    'name': source['title'], 'polygon': world[:, [0, 2]].round(3).tolist(),
                    'sourceImage': name, 'sourcePixels': annotation['pixels'],
                    'evidence': [f"{source['videoId']}:{source['seconds']:g}"],
                    'notes': annotation['note'], 'reliability': '可见路面边界投至地面，遮挡处未补齐；坐标含估计',
                    'height': .35 if annotation['kind'] in ['hedge', 'flowerbed'] else 0}
                # The shaded sliver intersects the interpreted lab roof
                # projection. Ground-wall/eave offset and a possible raised
                # gallery remain unresolved. Keep the source annotation and
                # its complete projection as evidence; do not clip a road to
                # fit an assumed building footprint.
                if annotation['id'] == 'aerial-coarse-082000/fieldside-lane-shadow-patch':
                    result['kind'] = 'uncertain-ground-patch'
                    result['reliability'] = '投影与场边楼檐口包络冲突约2平方米，墙脚/抬高步道待复核'
                    result['notes'] += ' 该片暂只作证据虚线，不作为已定位道路实体。原像素与完整投影均保留，未裁边强行贴合。'
                    out['unresolvedGroundFeatures'].append(result)
                else:
                    out['groundFeatures'].append(result)
    # Actual independent views: project the traced roof levels, not a ground
    # polygon onto a roof. Occluded edges are retained for visual review.
    for seconds in [34, 114, 120, 126, 138, 142, 146, 164]:
        name = f'aerial_f{seconds * 25:07d}.jpg'
        if name not in by_name:
            continue
        check = by_name[name]
        check_camera = rec.cameras[check.camera_id]
        pose = check.cam_from_world()
        board = Image.open(ROOT / 'artifacts/group-sfm/aerial-campus-coarse/images' / name).convert('RGB')
        dr = ImageDraw.Draw(board)
        for feature in out['features']:
            xz = np.asarray(feature['polygon'])
            roof_y = feature.get('baseY', 0) + feature['height']
            world = np.column_stack([xz[:, 0], np.full(len(xz), roof_y), xz[:, 1]])
            raw = ((world - translation) @ rotation) / scale
            camera_points = raw @ pose.rotation.matrix().T + pose.translation
            if np.any(camera_points[:, 2] <= 0):
                continue
            pixels = check_camera.img_from_cam(camera_points)
            if not np.isfinite(pixels).all():
                continue
            poly = [tuple(map(float, p)) for p in pixels]
            dr.line(poly + [poly[0]], fill='#ffba55', width=3)
            text_point = pixels.mean(0)
            if 0 <= text_point[0] <= 1200 and 0 <= text_point[1] < 650:
                dr.text(tuple(text_point), feature['id'], fill='white', stroke_width=2, stroke_fill='#24352c')
        board.save(review_dir / f'projected-roofs-{seconds}s.jpg')
    dump(output, out)
    print(json.dumps({'features': [(v['id'], v['height'], v.get('heightFit', {}).get('trackCount', 'interpreted connection')) for v in out['features']],
                      'unresolved': out['unresolved']}, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frame', type=Path, default=ROOT / 'src/data/reconstructed-frame.json')
    parser.add_argument('--annotations', type=Path, default=ROOT / 'reference/spatial-layout/landmark-roof-annotations.json')
    parser.add_argument('--output', type=Path, default=ROOT / 'src/data/reconstructed-landmarks.json')
    args = parser.parse_args()
    project_features(args.frame, args.annotations, args.output)
