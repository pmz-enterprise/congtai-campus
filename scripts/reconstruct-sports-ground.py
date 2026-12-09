#!/usr/bin/env python3
"""Ground-painted sports details from registered views; no template dimensions."""
from pathlib import Path
import json
import numpy as np
import cv2
import pycolmap
from scipy.spatial.transform import Rotation
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / 'reference/spatial-layout/sports-review'


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def sample_circle(observations, rec, rotation, translation, scale):
    """Sample a visible paint ridge after calibrated ground rectification.

    The hand seed only selects the observed ring. Its radius is measured from
    image brightness, with no football regulation dimensions in the fit.
    """
    annotation = next(f for f in observations['features'] if f['kind'] == 'paint-circle')
    image = next(i for i in rec.images.values() if i.name == annotation['sourceImage'])
    camera = rec.cameras[image.camera_id]
    width, height = 832, 1424
    x, z = np.meshgrid(np.linspace(-172, -68, width), np.linspace(-42, 136, height))
    raw = (np.c_[x.ravel(), np.zeros(x.size), z.ravel()] - translation) @ rotation / scale
    pose = image.cam_from_world()
    cam = raw @ pose.rotation.matrix().T + pose.translation
    uv = camera.img_from_cam(cam)
    uv[cam[:, 2] <= 0] = -100
    source = cv2.imread(str(ROOT / 'artifacts/group-sfm/aerial-campus-coarse/images' / image.name))
    warped = cv2.remap(source, uv[:, 0].astype('f4').reshape(x.shape), uv[:, 1].astype('f4').reshape(x.shape), cv2.INTER_LINEAR)
    gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY).astype('f4')
    highpass = gray - cv2.GaussianBlur(gray, (0, 0), 2)
    seed = np.array([403., 680.])
    samples = []
    for angle in np.linspace(0, 2 * np.pi, 160, endpoint=False):
        if abs(np.sin(angle)) < .13:  # Exclude the crossing halfway line.
            continue
        radii = np.linspace(40, 57, 171)
        xy = seed + radii[:, None] * [np.cos(angle), np.sin(angle)]
        score = cv2.remap(highpass, xy[:, 0].astype('f4')[None], xy[:, 1].astype('f4')[None], cv2.INTER_LINEAR).ravel()
        selected = np.argmax(score)
        if score[selected] >= 2:
            samples.append(xy[selected])
    samples = np.asarray(samples)
    ground = np.c_[-172 + samples[:, 0] * 104 / (width - 1), np.zeros(len(samples)), -42 + samples[:, 1] * 178 / (height - 1)]
    raw = (ground - translation) @ rotation / scale
    pixels = camera.img_from_cam(raw @ pose.rotation.matrix().T + pose.translation)
    annotation['previousCoarseSourcePixels'] = annotation['sourcePixels']
    annotation['sourcePixels'] = pixels.tolist()
    annotation['paintSampling'] = dict(method='Ground-rectified radial brightness ridge, crossing line excluded',
        sampleCount=len(samples), seedWarpPixel=seed.tolist(), radialSearchPixels=[40, 57],
        warpSize=[width, height], warpExtentXZ=[-172, -68, -42, 136],
        sourcePixelsAre='Original registered source-image pixels recovered from each sampled ground ray')
    for point in samples:
        cv2.circle(warped, tuple(point.astype(int)), 1, (0, 255, 255), -1)
    cv2.imwrite(str(REVIEW / 'circle-ridge-review.jpg'), warped[610:750, 330:480])


def main():
    observations = json.loads((REVIEW / 'observations.json').read_text())
    frame = json.loads((ROOT / 'src/data/reconstructed-frame.json').read_text())
    transform = frame['transform']['rawToCampus']
    scale = transform['scale']
    rotation, translation = np.asarray(transform['rotation']), np.asarray(transform['translation'])
    rec = pycolmap.Reconstruction(ROOT / observations['sourceModel'])
    sample_circle(observations, rec, rotation, translation, scale)
    images = {im.name: im for im in rec.images.values()}
    features = []
    for annotation in observations['features']:
        image = images[annotation['sourceImage']]
        camera = rec.cameras[image.camera_id]
        pixels = np.asarray(annotation['sourcePixels'], float)
        rays = np.c_[camera.cam_from_img(pixels), np.ones(len(pixels))]
        rays = rays @ image.cam_from_world().rotation.matrix() @ rotation.T
        center = scale * (rotation @ image.projection_center()) + translation
        distance = -center[1] / rays[:, 1]
        if np.any(distance <= 0):
            raise ValueError('A ground ray is behind its registered source camera')
        ground = center + distance[:, None] * rays
        result = {**annotation, 'polygon' if annotation['kind'] in ['court', 'paved-apron'] else 'points': ground[:, [0, 2]].tolist(),
                  'reliability': '有注册相机的可见地面反投影，平面及手工边缘含估算', 'groundY': 0}
        if annotation['kind'] == 'paint-circle':
            plan = ground[:, [0, 2]]
            matrix = np.c_[2 * plan, np.ones(len(plan))]
            solved = np.linalg.lstsq(matrix, np.square(plan).sum(axis=1), rcond=None)[0]
            circle_center = solved[:2]
            radius = float(np.sqrt(solved[2] + circle_center @ circle_center))
            residual = np.abs(np.linalg.norm(plan - circle_center, axis=1) - radius)
            accepted = bool(np.max(residual) < .15 and len(plan) >= 30)
            result['circleFit'] = dict(center=circle_center.tolist(), radius=radius,
                medianResidual=float(np.median(residual)), maximumResidual=float(np.max(residual)),
                accepted=accepted, dimensionSource='Observed paint points only, no standard pitch radius')
            if accepted:
                angles = np.linspace(0, np.pi * 2, 161)
                result['points'] = (circle_center + radius * np.c_[np.cos(angles), np.sin(angles)]).tolist()
            result['closed'] = True
            result['evidence'].append('pano:05f1d996e63ae5bc')
        features.append(result)
    # Independent camera projections of precisely the same ground polygons.
    for seconds in [76, 80, 82, 90, 98, 100, 104, 108]:
        name = f'aerial_f{seconds * 25:07d}.jpg'
        if name not in images:
            continue
        image = images[name]
        camera = rec.cameras[image.camera_id]
        board = Image.open(ROOT / 'artifacts/group-sfm/aerial-campus-coarse/images' / name).convert('RGB')
        draw = ImageDraw.Draw(board)
        for feature in features:
            plan = np.asarray(feature.get('polygon', feature.get('points')))
            xyz = np.c_[plan[:, 0], np.zeros(len(plan)), plan[:, 1]]
            raw = ((xyz - translation) @ rotation) / scale
            cam = raw @ image.cam_from_world().rotation.matrix().T + image.cam_from_world().translation
            uv = camera.img_from_cam(cam)
            if np.any(cam[:, 2] <= 0) or not np.isfinite(uv).all():
                continue
            vertices = [tuple(point) for point in uv]
            if feature['kind'] in ['court', 'paved-apron']:
                vertices.append(vertices[0])
            draw.line(vertices, fill='#72ffcc' if feature['kind'] in ['court', 'paved-apron'] else '#ffcf65', width=2)
        board.save(REVIEW / f'reprojection-{seconds}.jpg', quality=94)
    # Reproject the observed circle to the independently sourced panorama using
    # the previously reviewed shared-center pose, without refitting that pose.
    registration = json.loads((ROOT / 'src/data/panorama-registration.json').read_text())
    station = next(s for s in registration['stations'] if s['sceneId'] == '05f1d996e63ae5bc')
    circle = next(f for f in features if f['kind'] == 'paint-circle')
    xyz = np.c_[np.asarray(circle['points'])[:, 0], np.zeros(len(circle['points'])), np.asarray(circle['points'])[:, 1]]
    for face, angle in [('f', 0), ('r', 90), ('b', 180), ('l', -90)]:
        to_world = np.asarray(station['cameraToWorld']) @ Rotation.from_euler('y', angle, degrees=True).as_matrix()
        camera_points = (xyz - station['position']) @ to_world
        projected = camera_points[:, :2] / camera_points[:, 2:] * 768 + 768
        path = ROOT / f'reference/panorama/cm720-201998c0555be124/scenes/05f1d996e63ae5bc/vr/pano_{face}.jpg'
        board = Image.open(path).convert('RGB'); draw = ImageDraw.Draw(board)
        for a, b, ca, cb in zip(projected[:-1], projected[1:], camera_points[:-1], camera_points[1:]):
            if min(ca[2], cb[2]) > 0 and np.max(np.abs(np.r_[a, b])) < 10000:
                draw.line([tuple(a), tuple(b)], fill='#ffcb43', width=3)
        board.save(REVIEW / f'panorama-circle-check-{face}.jpg', quality=94)
    result = dict(schemaVersion=1, coordinateSystem=frame['axes'], sourceTransform=transform,
        sourceObservations=str((REVIEW / 'observations.json').relative_to(ROOT)), features=features,
        limitations=observations['limitations'],
        geometryPolicy='Only visible surface patches and paint; grass boundary and unresolved campus roads remain unchanged.')
    dump(ROOT / 'src/data/reconstructed-sports.json', result)
    print(json.dumps(dict(featureCount=len(features), circleFit=circle.get('circleFit')), ensure_ascii=False))


if __name__ == '__main__':
    main()
