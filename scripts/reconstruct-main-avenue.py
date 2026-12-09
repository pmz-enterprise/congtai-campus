#!/usr/bin/env python3
"""Interpret continuous curb lines using registered rays and reviewed route evidence."""
from pathlib import Path
import hashlib
import json
import numpy as np
import pycolmap
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reference/spatial-layout/avenue-review'


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def main():
    data = json.loads((OUT / 'main-axis-observations.json').read_text())
    frame = json.loads((ROOT / 'src/data/reconstructed-frame.json').read_text())
    tf = frame['transform']['rawToCampus']
    north_path = ROOT / 'src/data/reconstructed-north-axis.json'
    if north_path.exists():
        north_data = json.loads(north_path.read_text())
        if north_data['sourceTransform'] != tf:
            raise ValueError('North and main avenue frames differ')
        for side in ['east', 'west']:
            data['northConnection'][side + 'X'] = north_data['connectionEndpoints'][side]['point'][0]
        data['northConnection']['interfaceSource'] = str(north_path.relative_to(ROOT))
    scale, rotation, translation = tf['scale'], np.asarray(tf['rotation']), np.asarray(tf['translation'])
    rec = pycolmap.Reconstruction(ROOT / data['sourceModel'])
    images = {image.name: image for image in rec.images.values()}

    def project_ground(seconds, pixel, y=0):
        image = images[f'aerial_f{seconds * 25:07d}.jpg']
        camera = rec.cameras[image.camera_id]
        ray = np.r_[camera.cam_from_img(np.asarray(pixel, float)), 1]
        ray = ray @ image.cam_from_world().rotation.matrix() @ rotation.T
        center = scale * (rotation @ image.projection_center()) + translation
        distance = (y - center[1]) / ray[1]
        if distance <= 0:
            raise ValueError('Road control behind its original registered camera')
        return (center + distance * ray)[[0, 2]]

    for control in data['controls']:
        control['campusXZ'] = project_ground(control['seconds'], control['pixel']).tolist()
        control['sourceImage'] = f"aerial_f{control['seconds'] * 25:07d}.jpg"
        control['groundHeightSensitivity'] = {str(y): project_ground(control['seconds'], control['pixel'], y).tolist() for y in [-.25, .25]}
    source_cameras = {}
    for name in sorted({control['sourceImage'] for control in data['controls']}):
        image = images[name]
        camera = rec.cameras[image.camera_id]
        source_path = ROOT / 'artifacts/group-sfm/aerial-campus-coarse/images' / name
        source_cameras[name] = dict(imageId=int(image.image_id), cameraId=int(image.camera_id),
            model=camera.model_name, width=camera.width, height=camera.height, parameters=camera.params.tolist(),
            camFromWorld=image.cam_from_world().matrix().tolist(), sha256=hashlib.sha256(source_path.read_bytes()).hexdigest())

    def fit(controls):
        p = np.asarray([c['campusXZ'] for c in controls])
        weights = 1 / np.asarray([c['uncertaintyPixels'] for c in controls])
        # Fit each curb independently; never shear the campus frame to fit a road.
        matrix = np.c_[np.ones(len(p)), p[:, 1]]
        return np.linalg.lstsq(matrix * weights[:, None], p[:, 0] * weights, rcond=None)[0]

    fit_by_side = {side: fit([c for c in data['controls'] if c['side'] == side]) for side in ['west', 'east']}
    north, south = data['northConnection']['z'], data['interpretation']['mainRoadEndZ']
    levels = [north, north + .5, -16, 0, 16, 28, 40, 48, 56, 64, south]
    edges = {}
    for side, line in fit_by_side.items():
        points = [[float(line[0] + line[1] * z), z] for z in levels]
        points[0][0] = data['northConnection'][side + 'X']
        edges[side] = points
    widths = [e[0] - w[0] for w, e in zip(edges['west'], edges['east'])]
    if min(widths) <= 0 or max(widths) > 15:
        raise ValueError('Invalid road width: inspect curb identity, not just fit residuals')
    common = dict(evidence=['aerial:34', 'aerial:114', *data['continuityEvidence']],
        reliability='真实相机的可见路缘控制与连续全景/视频共同解释；遮挡段和尺寸含估算',
        sourceData='src/data/reconstructed-main-axis.json',
        sourceAnnotations='reference/spatial-layout/avenue-review/main-axis-observations.json')
    features = [dict(id='main-axis-continuous-carriageway', name='教学楼至科学馆主路', kind='road',
        polygon=edges['west'] + edges['east'][::-1], surfaceY=.065, materialRole='carriageway',
        notesZh='沿多视角确认的主轴连续铺设；树遮处按邻近路缘连接，不以色差切断道路。到科学馆门前截止。', **common)]
    offset = data['interpretation']['sidewalkOuterOffsetEstimate']
    for side, direction in [('west', -1), ('east', 1)]:
        curb = edges[side]
        outer = [[x + direction * offset, z] for x, z in curb]
        features.append(dict(id=f'main-axis-{side}-sidewalk', name=f"主路{'西' if side == 'west' else '东'}侧砖人行带", kind='walkway',
            polygon=curb + outer[::-1], surfaceY=.16, materialRole='paving',
            notesZh='与车道分开的抬高砖带；暂只表达靠路的连续通行带，外侧楼前铺地和种植岛未全铺满。宽度参照全景估计。', **common))
        features.append(dict(id=f'main-axis-{side}-curb', name=f"主路{'西' if side == 'west' else '东'}侧路缘", kind='curb',
            polyline=curb, width=.15, height=.12, baseY=.04,
            notesZh='路缘石截面为估计，主体方向来自原帧路缘控制。', **common))
    landmarks = json.loads((ROOT / 'src/data/reconstructed-landmarks.json').read_text())
    for space in landmarks['preservedOpenSpaces']:
        features.append(dict(id=space['id'] + '-paving', name=space['name'], kind='plaza',
            polygon=space['polygon'], surfaceY=.07, materialRole='paving', evidence=space['evidence'],
            reliability='原帧明确露天硬地的局部投影，外边界仍未补全', notesZh=space['notesZh'],
            sourceData='src/data/reconstructed-main-axis.json', sourcePixels=space['pixels'], sourceImage=space['image']))
    # A conservative pedestrian subset of each entrance forecourt is visible
    # in the panoramas. The facade midpoint and 3 m width remain modelling
    # estimates; they must not be exported as surveyed doorway coordinates.
    entry_parts = {'lizhi': 'lizhi-east-cross-wing', 'boxue': 'boxue-west-cross-wing',
                   'shiben': 'shiben-main', 'chaoyue': 'chaoyue-main'}
    for obj in frame['objects']:
        if obj['id'] not in entry_parts:
            continue
        part = next(p for p in obj['parts'] if p['id'] == entry_parts[obj['id']])
        polygon = np.asarray(part['polygon'])
        side = 'west' if polygon[:, 0].mean() < -4 else 'east'
        candidate_edges = [(a, b) for a, b in zip(polygon, np.roll(polygon, -1, axis=0)) if abs(b[1] - a[1]) > abs(b[0] - a[0])]
        a, b = (max if side == 'west' else min)(candidate_edges, key=lambda pair: (pair[0][0] + pair[1][0]) / 2)
        center_z = float((a[1] + b[1]) / 2)
        z0, z1 = center_z - 1.5, center_z + 1.5
        line = fit_by_side[side]
        direction = -1 if side == 'west' else 1
        start = lambda z: float(line[0] + line[1] * z + direction * offset)
        finish = lambda z: float(a[0] + (z - a[1]) * (b[0] - a[0]) / (b[1] - a[1]) - direction * .7)
        features.append(dict(id=f"main-axis-{obj['id']}-pedestrian-approach", name=f"{obj['name']}门前行人接近带", kind='walkway',
            polygon=[[start(z0), z0], [finish(z0), z0], [finish(z1), z1], [start(z1), z1]],
            surfaceY=.16, materialRole='paving', evidence={'lizhi': ['pano:f236a54471ba06e5', 'pano:48fdd1c6f6be0134', 'immersive:567.27'], 'boxue': ['pano:f236a54471ba06e5', 'pano:2183f449afbb737d', 'immersive:410'], 'shiben': ['pano:12e6d2e89877d04e', 'immersive:145', 'immersive:152'], 'chaoyue': ['pano:12e6d2e89877d04e', 'immersive:374', 'immersive:388']}[obj['id']],
            reliability='全景明确连续铺装关系；中心按现楼体端面估计，3米宽为示意通行子集',
            placementBasis='Existing facade midpoint with panorama-confirmed pedestrian connection, not measured doorway coordinates',
            notesZh='铺砖从沿路人行带接到门前台阶附近。只表达保守通行子集，不铺满门前广场，不生成穿楼车道；中心、宽度和台阶前截止均含估算。',
            sourceData='src/data/reconstructed-main-axis.json', sourcePartId=part['id']))
    rng = np.random.default_rng(93)
    trials = []
    for _ in range(300):
        copied = []
        for control in data['controls']:
            pixel = np.asarray(control['pixel']) + rng.normal(0, control['uncertaintyPixels'], 2)
            copied.append({**control, 'campusXZ': project_ground(control['seconds'], pixel, rng.normal(0, .15)).tolist()})
        lines = {side: fit([c for c in copied if c['side'] == side]) for side in ['west', 'east']}
        trials.append([[float(line[0] + line[1] * z) for z in [-16, 35, 70]] for line in lines.values()])
    sensitivity = dict(sampleCount=300, levelsZ=[-16, 35, 70], sides=['west', 'east'],
        xPercentile05=np.percentile(trials, 5, axis=0).tolist(), xPercentile95=np.percentile(trials, 95, axis=0).tolist(),
        qualification='Sensitivity with fixed existing cameras; excludes global scale and camera/model deformation.')
    # Independent view overlays expose tree occlusion and the interpretation.
    for seconds in [32, 34, 36, 114, 118, 146, 152, 164]:
        image = images[f'aerial_f{seconds * 25:07d}.jpg']
        camera = rec.cameras[image.camera_id]
        board = Image.open(ROOT / 'artifacts/group-sfm/aerial-campus-coarse/images' / image.name).convert('RGB')
        draw = ImageDraw.Draw(board)
        for side, points in edges.items():
            plan = np.asarray(points)
            raw = (np.c_[plan[:, 0], np.zeros(len(plan)), plan[:, 1]] - translation) @ rotation / scale
            pose = image.cam_from_world()
            cam = raw @ pose.rotation.matrix().T + pose.translation
            uv = camera.img_from_cam(cam)
            if np.all(cam[:, 2] > 0) and np.isfinite(uv).all():
                draw.line([tuple(p) for p in uv], fill='#ffcb53' if side == 'west' else '#53e5ed', width=2)
        for control in data['controls']:
            if control['seconds'] == seconds:
                x, y = control['pixel']; draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill='#ff5c73')
        board.save(OUT / f'continuous-curb-check-{seconds}.jpg', quality=94)
    result = dict(schemaVersion=1, sourceTransform=tf, coordinateSystem=frame['axes'],
        sourceModel=data['sourceModel'], sourceObservations=data, sourceCameras=source_cameras, features=features,
        fitBySide={side: line.tolist() for side, line in fit_by_side.items()}, widthRangeEstimated=[min(widths), max(widths)],
        sensitivity=sensitivity, limitationsZh=data['limitationsZh'],
        supersededGroundFeatureIds=['aerial-coarse-034000-avenue-visible-south-patch', 'aerial-coarse-034000-avenue-visible-middle-patch'],
        connectionEndpoints=dict(north={side: points[0] for side, points in edges.items()}, south={side: points[-1] for side, points in edges.items()}))
    dump(ROOT / 'src/data/reconstructed-main-axis.json', result)
    print(json.dumps(dict(featureCount=len(features), widthRange=result['widthRangeEstimated'], connectionEndpoints=result['connectionEndpoints']), ensure_ascii=False))


if __name__ == '__main__':
    main()
