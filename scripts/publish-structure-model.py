#!/usr/bin/env python3
"""Publish aligned observed points and a reviewable plan beside the white model."""
from pathlib import Path
import json
import shutil
import numpy as np
import open3d as o3d
from PIL import Image, ImageDraw, ImageFont
from importlib.util import spec_from_file_location, module_from_spec
from structure_supplements import load_supplements

ROOT = Path(__file__).resolve().parents[1]
FRAME = ROOT / 'src/data/reconstructed-frame.json'
OUT = ROOT / 'public/reconstruction/structure'


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def publish_supplementary_evidence(evidence_frames, evidence_dir, manifest_relative='reference/spatial-layout/library-science-review/supplementary-evidence.json'):
    """Copy verified original frames; retain their date and identity limits."""
    manifest_path = ROOT / manifest_relative
    if not manifest_path.exists():
        return 0
    manifest = json.loads(manifest_path.read_text())
    added = 0
    for f in manifest['frames']:
        seconds = float(f['seconds'])
        key = f"{f['videoId']}:{seconds:g}"
        if key != f['id'] or not np.isfinite(seconds) or seconds < 0:
            raise ValueError(f'Invalid supplementary frame time/identity: {f["id"]}')
        if f.get('assetType') != 'original-video-frame':
            raise ValueError(f'Supplementary evidence must be an original frame: {key}')
        source = ROOT / f['sourceImage']
        if not source.is_file() or not (ROOT / f['sourceVideo']).is_file():
            raise FileNotFoundError(f'Missing original frame/video: {key}')
        if not (ROOT / f['timestampEvidence']).is_file():
            raise FileNotFoundError(f'Missing source/time record: {key}')
        with Image.open(source) as image:
            if image.size != tuple(f['imageSize']):
                raise ValueError(f'Unexpected source frame size: {key}: {image.size}')
        if key in evidence_frames:
            # Do not replace an existing camera/route frame with another extract.
            continue
        target = evidence_dir / f"extra-{f['videoId']}-{seconds:08.3f}.jpg"
        shutil.copy2(source, target)
        evidence_frames[key] = {
            'image': f'/reconstruction/structure/evidence/{target.name}',
            'title': f['title'], 'seconds': seconds, 'videoId': f['videoId'],
            **{field: f[field] for field in ['assetType', 'sourceImage', 'sourceVideo',
                'capturePeriod', 'periodLabelZh', 'noteZh', 'timestampEvidence']}}
        added += 1
    return added


def plan_image(frame, landmarks):
    groups = {}
    names = {'library': '图书馆', 'science': '科学馆', 'lab': '场边长楼（实验楼组）'}
    for part in landmarks.get('features', []):
        entity_id = part['entityId']
        group = groups.setdefault(entity_id, {'id': entity_id,
            'name': names.get(entity_id, part['name']), 'type': 'building', 'parts': []})
        group['parts'].append(part)
    extra_objects, extra_features, _ = load_supplements(frame)
    objects = frame['objects'] + list(groups.values()) + extra_objects
    network_path = ROOT / 'src/data/reconstructed-road-network.json'
    if network_path.exists():
        objects += json.loads(network_path.read_text()).get('objects', [])
    features = frame.get('features', []) + landmarks.get('groundFeatures', []) + [o for o in frame['objects'] if o.get('type') != 'building'] + extra_features
    extra_sports = ROOT / 'src/data/reconstructed-sports.json'
    if extra_sports.exists():
        features += json.loads(extra_sports.read_text())['features']
    extra_gardens = ROOT / 'src/data/reconstructed-gardens.json'
    if extra_gardens.exists():
        features = [f for f in features if f['id'] != 'aerial-coarse-068000-right-walk-visible']
        features += [f for garden in json.loads(extra_gardens.read_text())['gardens']
                     for f in garden['features'] if f.get('renderByDefault') is not False]
    for filename in ['reconstructed-garden-b.json', 'reconstructed-main-axis.json', 'reconstructed-north-axis.json', 'reconstructed-road-network.json']:
        path = ROOT / 'src/data' / filename
        if path.exists():
            data = json.loads(path.read_text())
            replaced = set(data.get('supersededGroundFeatureIds', []))
            features = [f for f in features if f['id'] not in replaced]
            features += data['features']
    allpolys = [p['polygon'] for o in objects for p in o.get('parts', []) if p.get('polygon')]
    allpolys += [f.get('polygon', f.get('polyline', f.get('innerPolygon', f.get('points', [])))) for f in features]
    allpolys += [m['points'] for f in features for m in f.get('markings', [])]
    points = np.array([p for poly in allpolys for p in poly], float)
    if not len(points):
        raise ValueError('No spatial geometry to publish')
    lo, hi = points.min(0), points.max(0)
    scale = min(1400 / (hi[0] - lo[0]), 1300 / (hi[1] - lo[1]))
    center = (lo + hi) / 2
    def xy(p):
        return ((p[0] - center[0]) * scale + 800, (p[1] - center[1]) * scale + 825)
    font = lambda size: ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', size)
    image = Image.new('RGB', (1600, 1700), '#f5f4ed')
    draw = ImageDraw.Draw(image)
    draw.text((60, 35), '丛台校区 · 结构与通道核对', font=font(36), fill='#233b36')
    draw.text((60, 91), '视频多视图坐标 / 近似米制 / 白模待核准 / 空白处未自动补道路或绿化', font=font(21), fill='#5e6860')
    for f in features:
        kind = f.get('kind', f.get('type'))
        poly = f.get('polygon')
        if poly:
            color = f.get('color') or {'road': '#b7b9b3', 'lane': '#b7b9b3', 'walkway': '#d1c5b2', 'plaza': '#d1c5b2',
                     'garden': '#a6b394', 'hedge': '#75896c', 'grass': '#a6b394',
                     'sports': '#baa89c', 'track': '#baa89c', 'athletics': '#baa89c', 'field': '#afba9d'}.get(kind, '#d2d5c7')
            draw.polygon([xy(p) for p in poly], fill=color)
            if f.get('innerPolygon'):
                draw.polygon([xy(p) for p in f['innerPolygon']], fill='#aebb9d')
        elif f.get('innerPolygon'):
            draw.polygon([xy(p) for p in f['innerPolygon']], fill='#afba9d', outline='#63735f', width=2)
        elif f.get('polyline'):
            kind = f.get('kind', f.get('type'))
            color = f.get('color') or ('#476866' if kind in ['fence', 'gate'] else '#667f57' if 'hedge' in kind else '#895658' if kind == 'paint-line' else '#b7b9b3')
            draw.line([xy(p) for p in f['polyline']], fill=color,
                      width=max(2, round(scale * (f.get('width', f.get('widthEstimate', .45)) if kind not in ['fence', 'gate'] else .4))))
        elif f.get('points'):
            draw.line([xy(p) for p in f['points']], fill=f.get('color', '#e1e0cc'), width=2)
        for marking in f.get('markings', []):
            draw.line([xy(p) for p in marking['points']], fill='#b89b89', width=3)
    label_points = []
    for o in objects:
        if o.get('type') != 'building':
            continue
        polys = []
        for p in sorted(o.get('parts', []), key=lambda part: part.get('baseY', 0) + part['height']):
            poly = p.get('polygon')
            if not poly:
                continue
            polys.extend(poly)
            kind = p.get('kind', '')
            color = '#c2c9c7' if any(t in kind for t in ['gallery', 'low', 'entrance']) else '#fdfdfa'
            draw.polygon([xy(q) for q in poly], fill=color, outline='#485954', width=2)
            for region in p.get('solidRegions', []):
                if region.get('height', p['height']) < p['height'] - .01:
                    draw.polygon([xy(q) for q in region['polygon']], fill='#bcc8c4', outline='#485954', width=2)
        if polys:
            centerpoint = np.array(polys).mean(0)
            label_points.append((o.get('name', o['id']), xy(centerpoint)))
    # Labels are intentionally small; the interactive plan offers the full evidence.
    for label, pos in label_points:
        draw.text(pos, label, anchor='mm', font=font(18), fill='#233b36', stroke_width=3, stroke_fill='#f5f4ed')
    observatory_path = ROOT / 'reference/spatial-layout/landmarks/science-observatory.json'
    if observatory_path.exists():
        dome = json.loads(observatory_path.read_text())
        center = dome['center'][:]
        foyer_layout = landmarks.get('scienceFoyerGeometry', {})
        center[0] = foyer_layout.get('observatoryDisplayCenterX', center[0])
        x, y = xy(center)
        radius = dome['geometry']['outerRingRadius'] * scale
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill='#c8d1cb', outline='#566e65', width=2)
    draw.line((1480, 280, 1480, 180), fill='#233b36', width=3)
    draw.polygon([(1480, 170), (1473, 192), (1487, 192)], fill='#233b36')
    draw.text((1480, 150), '北向参考', font=font(18), anchor='mm', fill='#233b36')
    draw.text((60, 1570), '白：主要高翼   灰：低翼 / 连廊   褐灰：可定位路面   灰绿：可见绿地边界', font=font(20), fill='#485954')
    draw.text((60, 1610), '卫星仅作宽松尺度与方位参照；楼群保留各自方向，不照抄屋顶的斜投影。', font=font(20), fill='#5e6860')
    image.save(OUT / 'campus-plan.png')
    target = ROOT / 'reference/spatial-layout/campus-plan.png'
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    frame = json.loads(FRAME.read_text())
    landmarks = json.loads((ROOT / 'src/data/reconstructed-landmarks.json').read_text())
    transform = frame['transform']['rawToCampus']
    scale, rotation, translation = float(transform['scale']), np.asarray(transform['rotation']), np.asarray(transform['translation'])
    if not np.isclose(np.linalg.det(rotation), 1, atol=1e-5):
        raise ValueError('Expected a proper rotation, never a mirrored or sheared display transform')
    cloud = o3d.io.read_point_cloud(str(ROOT / 'artifacts/group-sfm/aerial-campus-coarse/model-0-qualified.ply'))
    xyz = np.asarray(cloud.points)
    aligned = scale * (xyz @ rotation.T) + translation
    cloud.points = o3d.utility.Vector3dVector(aligned)
    o3d.io.write_point_cloud(str(OUT / 'campus-qualified.ply'), cloud, compressed=False)
    cameras = json.loads((ROOT / 'artifacts/group-sfm/aerial-campus-coarse/cameras.json').read_text())
    for c in cameras:
        c['center'] = (scale * (rotation @ np.array(c['center'])) + translation).tolist()
        c['coordinates'] = 'campus-frame'
        # Source rotation stays explicitly in the raw frame; no mixed camera pose.
        c['sourceWorldToCamera'] = c.pop('worldToCamera')
    evidence_frames = {}
    evidence_dir = OUT / 'evidence'
    evidence_dir.mkdir(exist_ok=True)
    for c in cameras:
        seconds = c['seconds']
        source = ROOT / 'artifacts/group-sfm/aerial-campus-coarse/images' / c['image']
        target = evidence_dir / f'aerial-{seconds:06.2f}.jpg'
        shutil.copy2(source, target)
        evidence_frames[f'aerial:{seconds:g}'] = {'image': f'/reconstruction/structure/evidence/{target.name}',
            'title': f'鸟瞰航拍 · {int(seconds//60):02d}:{seconds%60:05.2f}', 'seconds': seconds, 'videoId': 'aerial'}
    routes_path = ROOT / 'reference/spatial-layout/routes/route-evidence.json'
    if routes_path.exists():
        routes = json.loads(routes_path.read_text())
        for f in routes.get('frames', []):
            key = f"{f['videoId']}:{f['seconds']:g}"
            if key in evidence_frames:
                continue
            source = routes_path.parent / f['image']
            target = evidence_dir / f"{f['id']}.jpg"
            shutil.copy2(source, target)
            evidence_frames[key] = {'image': f'/reconstruction/structure/evidence/{target.name}',
                'title': f.get('title', key), 'seconds': f['seconds'], 'videoId': f['videoId']}
    supplementary_count = publish_supplementary_evidence(evidence_frames, evidence_dir)
    supplementary_count += publish_supplementary_evidence(evidence_frames, evidence_dir, 'reference/spatial-layout/avenue-review/supplementary-evidence.json')
    supplementary_count += publish_supplementary_evidence(evidence_frames, evidence_dir, 'reference/spatial-layout/entrance-detail-review/supplementary-evidence.json')
    if 'visit:40' in evidence_frames:
        evidence_frames['video-gate:40'] = {**evidence_frames['visit:40'], 'canonicalSourceId': 'visit:40'}
    extra_objects, extra_features, extra_sources = load_supplements(frame)
    frame['metadata'] = {**frame.get('metadata', {}), 'evidenceFrames': evidence_frames,
                         'supplementaryBuildings': extra_sources}
    dump(OUT / 'cameras.json', cameras)
    dump(OUT / 'frame.json', frame)
    dump(OUT / 'evidence-frames.json', evidence_frames)
    dump(OUT / 'landmarks.json', landmarks)
    teaching_facades = ROOT / 'src/data/south-teaching-facade-details.json'
    if teaching_facades.exists():
        facade_details = json.loads(teaching_facades.read_text())
        if facade_details.get('sourceTransform') != frame['transform']['rawToCampus']:
            raise ValueError('South teaching facade observations use a different campus frame')
        dump(OUT / 'south-teaching-facades.json', facade_details)
    u_teaching_facades = ROOT / 'src/data/u-teaching-facade-details.json'
    if u_teaching_facades.exists():
        facade_details = json.loads(u_teaching_facades.read_text())
        if facade_details.get('sourceTransform') != frame['transform']['rawToCampus']:
            raise ValueError('Boxue/Lizhi facade observations use a different campus frame')
        dump(OUT / 'u-teaching-facades.json', facade_details)
    boxue_stair = ROOT / 'src/data/boxue-courtyard-stair.json'
    if boxue_stair.exists():
        stair_details = json.loads(boxue_stair.read_text())
        if stair_details.get('sourceTransform') != frame['transform']['rawToCampus']:
            raise ValueError('Boxue courtyard stair uses a different campus frame')
        dump(OUT / 'boxue-courtyard-stair.json', stair_details)
    lizhi_stair = ROOT / 'src/data/lizhi-courtyard-stair.json'
    if lizhi_stair.exists():
        stair_details = json.loads(lizhi_stair.read_text())
        if stair_details.get('sourceTransform') != frame['transform']['rawToCampus']:
            raise ValueError('Lizhi courtyard stair uses a different campus frame')
        dump(OUT / 'lizhi-courtyard-stair.json', stair_details)
    court_ground = ROOT / 'src/data/teaching-court-ground.json'
    if court_ground.exists():
        ground_details = json.loads(court_ground.read_text())
        if ground_details.get('sourceTransform') != frame['transform']['rawToCampus']:
            raise ValueError('Teaching courtyard details use a different campus frame')
        dump(OUT / 'teaching-court-ground.json', ground_details)
    interior_stairs = ROOT / 'src/data/internal-teaching-stairs.json'
    if interior_stairs.exists():
        stair_details = json.loads(interior_stairs.read_text())
        if stair_details.get('sourceTransform') != frame['transform']['rawToCampus']:
            raise ValueError('Interior teaching stairs use a different campus frame')
        dump(OUT / 'internal-teaching-stairs.json', stair_details)
    teaching_exterior = ROOT / 'src/data/u-teaching-exterior.json'
    if teaching_exterior.exists():
        exterior_details = json.loads(teaching_exterior.read_text())
        if exterior_details.get('sourceTransform') != frame['transform']['rawToCampus']:
            raise ValueError('Teaching exterior details use a different campus frame')
        dump(OUT / 'u-teaching-exterior.json', exterior_details)
    classroom_junctions = ROOT / 'src/data/classroom-junctions.json'
    if classroom_junctions.exists():
        classroom_details = json.loads(classroom_junctions.read_text())
        if classroom_details.get('sourceTransform') != frame['transform']['rawToCampus']:
            raise ValueError('Classroom groups and gallery junctions use a different campus frame')
        dump(OUT / 'classroom-junctions.json', classroom_details)
    interior_policy = ROOT / 'src/data/classroom-interior-policy.json'
    if interior_policy.exists():
        dump(OUT / 'classroom-interiors.json', json.loads(interior_policy.read_text()))
    teaching_walk = ROOT / 'src/data/teaching-walking-surfaces.json'
    if teaching_walk.exists():
        dump(OUT / 'teaching-walking-surfaces.json', json.loads(teaching_walk.read_text()))
    dump(OUT / 'supplementary-buildings.json', dict(objects=extra_objects, features=extra_features, sources=extra_sources))
    observatory = ROOT / 'reference/spatial-layout/landmarks/science-observatory.json'
    if observatory.exists():
        shutil.copy2(observatory, OUT / 'science-observatory.json')
    dump(OUT / 'publication.json', {'schemaVersion': 1,
        'surfacePolicy': 'Interpreted structural white model separate from observed multi-view points',
        'pointCount': len(aligned), 'pointSource': 'aerial-campus-coarse/model-0-qualified.ply',
        'allQualifiedPointsRetained': True, 'transformSource': 'frame.json',
        'cameraCount': len(cameras), 'cameraPathsAcrossHardCuts': False,
        'evidenceFrameCount': len(evidence_frames), 'supplementaryEvidenceFrameCount': supplementary_count,
        'notSurveyGeometry': True,
        'scienceObservatoryInterpretation': {
            'measuredSource': 'science-observatory.json',
            'displayCenterX': landmarks.get('scienceFoyerGeometry', {}).get('observatoryDisplayCenterX'),
            'policy': 'Source measurements retained; editable appearance uses the reviewed avenue axis.'}})
    plan_image(frame, landmarks)
    print(json.dumps({'pointCount': len(aligned), 'cameras': len(cameras),
        'evidenceFrames': len(evidence_frames), 'supplementaryEvidenceFrames': supplementary_count,
        'plan': str(OUT / 'campus-plan.png')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
