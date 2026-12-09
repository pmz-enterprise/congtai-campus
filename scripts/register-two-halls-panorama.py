#!/usr/bin/env python3
"""Independent manual triangulation/cube-pose experiment; never writes production poses.

Run with /data/miniconda3/envs/da3/bin/python scripts/register-two-halls-panorama.py.
All controls are explicit original-image pixels, not intersections with the white model.
"""
from pathlib import Path
import json
import argparse
import hashlib
import numpy as np
import cv2
import pycolmap
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'reference/panorama/cm720-201998c0555be124'
DEFAULT = BASE / 'registration-review'
FACE_ROT = {f: Rotation.from_euler('y', a, degrees=True).as_matrix()
            for f, a in dict(f=0, r=90, b=180, l=-90).items()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, default=DEFAULT / 'manual-correspondences.json')
    parser.add_argument('--out', type=Path, default=DEFAULT)
    parser.add_argument('--samples', type=int, default=160)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    data = json.loads(args.input.read_text())
    rec = pycolmap.Reconstruction(str(ROOT / data['sourceModel']))
    by_name = {im.name: im for im in rec.images.values()}
    tr = json.loads((ROOT / data['frame']).read_text())['transform']['rawToCampus']
    scale, matrix, trans = tr['scale'], np.array(tr['rotation']), np.array(tr['translation'])
    to_campus = lambda p: scale * (np.asarray(p) @ matrix.T) + trans
    size = data['panoramaSize'][0]
    focal = data['cubeFocalPixels']
    K = np.array([[focal, 0, size / 2], [0, focal, size / 2], [0, 0, 1.]])

    def camera(obs):
        return by_name[f"aerial_f{int(round(obs['seconds'] * 25)):07d}.jpg"]

    def project(raw, obs):
        im = camera(obs)
        return np.asarray(rec.cameras[im.camera_id].img_from_cam(im.cam_from_world() * raw))

    def triangulate(row, rng=None):
        fit = [o for o in row['aerialObservations'] if o['role'] == 'fit']
        origins, rays, pixels = [], [], []
        for obs in fit:
            im = camera(obs)
            pixel = np.array(obs['pixel'], dtype=float)
            if rng is not None:
                pixel += rng.normal(0, row['uncertainty']['aerialPixels'], 2)
            ray = np.r_[rec.cameras[im.camera_id].cam_from_img(pixel), 1.] @ im.cam_from_world().rotation.matrix()
            ray /= np.linalg.norm(ray)
            origins.append(im.projection_center()); rays.append(ray); pixels.append(pixel)
        origins, rays = np.array(origins), np.array(rays)
        A = np.eye(3)[None] - rays[:, :, None] * rays[:, None, :]
        initial = np.linalg.lstsq(A.sum(0), np.einsum('ijk,ik->j', A, origins), rcond=None)[0]
        result = least_squares(lambda p: np.ravel([project(p, o) - xy for o, xy in zip(fit, pixels)]), initial, max_nfev=50)
        point = result.x
        errors = [dict(seconds=o['seconds'], role=o['role'], observedPixel=o['pixel'],
                       projectedPixel=project(point, o).tolist(),
                       errorPixels=float(np.linalg.norm(project(point, o) - o['pixel'])))
                  for o in row['aerialObservations']]
        angles = [np.degrees(np.arccos(np.clip(rays[a] @ rays[b], -1, 1)))
                  for a in range(len(rays)) for b in range(a)]
        return dict(id=row['id'], object=row['object'], descriptionZh=row['descriptionZh'],
                    rawPoint=point.tolist(), campusPoint=to_campus(point).tolist(),
                    minimumRayAngleDegrees=float(min(angles)), allFitPositiveDepth=bool(all((point - c) @ r > 0 for c, r in zip(origins, rays))),
                    fitRmsPixels=float(np.sqrt(np.mean(result.fun ** 2))), sourceProjections=errors,
                    geometryType=row['geometryType'], role=row['role'], uncertainty=row['uncertainty'])

    derived = [triangulate(row) for row in data['controls']]
    fit_indices = np.array([i for i, row in enumerate(data['controls']) if row['role'] == 'fit'])
    points = np.array([row['campusPoint'] for row in derived])
    directions = []
    for row in data['controls']:
        p = row['panoramaObservation']
        v = FACE_ROT[p['face']] @ np.r_[(np.array(p['pixel']) - size / 2) / focal, 1.]
        directions.append(v / np.linalg.norm(v))
    directions = np.array(directions)

    def residual(params, xyz, bearing, indices):
        rotation = Rotation.from_rotvec(params[:3]).as_matrix()
        v = (xyz[indices] - params[3:]) @ rotation
        v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-10)
        return (v - bearing[indices]).ravel()

    initialization_attempts = []

    def solve(xyz, bearing, seed=None):
        seeds = []
        if seed is None:
            # Initialize from the library face only; a mixed-face pixel set is not one pinhole image.
            seed_indices = np.array([i for i in fit_indices if data['controls'][i]['panoramaObservation']['face'] == 'b'])
            pixels = np.array([data['controls'][i]['panoramaObservation']['pixel'] for i in seed_indices], dtype=float)
            for label, method in [('EPNP', cv2.SOLVEPNP_EPNP), ('SQPNP', cv2.SOLVEPNP_SQPNP), ('ITERATIVE', cv2.SOLVEPNP_ITERATIVE)]:
                try:
                    ok, rv, tv = cv2.solvePnP(xyz[seed_indices], pixels, K, None, flags=method)
                    if ok:
                        R = cv2.Rodrigues(rv)[0]
                        center = -R.T @ tv.ravel()
                        seeds.append((label, np.r_[Rotation.from_matrix(R.T @ FACE_ROT['b'].T).as_rotvec(), center]))
                except cv2.error as error:
                    initialization_attempts.append(dict(seed=label, status='initialization_failed',
                                                        error=str(error)))
        else:
            seeds = [('perturbation-refit', seed)]
        candidates = []
        for label, initial in seeds:
            opt = least_squares(residual, initial, args=(xyz, bearing, fit_indices), loss='soft_l1', f_scale=.003, max_nfev=300)
            candidates.append(opt)
            if seed is None:
                initialization_attempts.append(dict(seed=label, status='refined', center=opt.x[3:].tolist(), robustCost=float(opt.cost),
                                                   bearingRms=float(np.sqrt(np.mean(opt.fun ** 2)))))
        if not candidates:
            raise ValueError('All independent PnP initializations failed')
        return min(candidates, key=lambda opt: opt.cost).x

    params = solve(points, directions)
    rotation = Rotation.from_rotvec(params[:3]).as_matrix()
    center = params[3:]
    predicted = (points - center) @ rotation
    predicted /= np.linalg.norm(predicted, axis=1, keepdims=True)
    errors = np.degrees(np.arccos(np.clip(np.sum(predicted * directions, axis=1), -1, 1)))
    for i, row in enumerate(derived):
        face = data['controls'][i]['panoramaObservation']['face']
        face_p = predicted[i] @ FACE_ROT[face]
        row.update(panoramaObservation=data['controls'][i]['panoramaObservation'], angularErrorDegrees=float(errors[i]),
                   predictedPanoramaPixel=(face_p[:2] / face_p[2] * focal + size / 2).tolist(), positiveFaceDepth=bool(face_p[2] > 0))

    rng = np.random.default_rng(3267)
    samples = []
    for _ in range(args.samples):
        perturbed = np.array([triangulate(row, rng)['campusPoint'] for row in data['controls']])
        bs = directions.copy()
        for i, row in enumerate(data['controls']):
            p = row['panoramaObservation']
            xy = np.array(p['pixel']) + rng.normal(0, row['uncertainty']['panoramaPixels'], 2)
            v = FACE_ROT[p['face']] @ np.r_[(xy - size / 2) / focal, 1.]
            bs[i] = v / np.linalg.norm(v)
        try:
            samples.append(solve(perturbed, bs, params).tolist())
        except (ValueError, cv2.error):
            pass
    samples = np.array(samples)
    sensitivity = dict(requestedSamples=args.samples, solvedSamples=len(samples),
                       method='Gaussian independent manual pixel perturbations; fixed SfM cameras/frame, not absolute accuracy',
                       centerP05=np.quantile(samples[:, 3:], .05, axis=0).tolist(),
                       centerP95=np.quantile(samples[:, 3:], .95, axis=0).tolist(),
                       centerDisplacementMedianMetersApprox=float(np.median(np.linalg.norm(samples[:, 3:] - center, axis=1))),
                       centerDisplacementP95MetersApprox=float(np.quantile(np.linalg.norm(samples[:, 3:] - center, axis=1), .95)))
    spread = np.linalg.svd(points[fit_indices] - points[fit_indices].mean(0), compute_uv=False)
    heldout_indices = np.array([i for i, row in enumerate(data['controls']) if row['role'] == 'object_heldout'])
    validation = dict(count=len(heldout_indices), ids=[data['controls'][i]['id'] for i in heldout_indices],
                      medianAngularDegrees=float(np.median(errors[heldout_indices])),
                      maximumAngularDegrees=float(errors[heldout_indices].max()),
                      notUsedForSeedSelection=True)
    source_checks = [dict(id=row['id'], **o) for row in derived for o in row['sourceProjections'] if o['role'] == 'heldout']
    source_cameras = []
    for sec in sorted({o['seconds'] for row in data['controls'] for o in row['aerialObservations']}):
        im = by_name[f'aerial_f{sec * 25:07d}.jpg']
        cam = rec.cameras[im.camera_id]
        source_cameras.append(dict(seconds=sec, image=im.name,
                                   cameraModel=str(cam.model), width=cam.width, height=cam.height,
                                   cameraParams=cam.params.tolist(), rawCameraFromWorld=im.cam_from_world().matrix().tolist(),
                                   rawProjectionCenter=im.projection_center().tolist()))
    output = dict(schemaVersion='manual-cube-registration-result-1', sceneId=data['sceneId'],
                  status='experimental_manual_pose_not_accepted', usesModelDerivedPoints=False,
                  input=str(args.input.resolve().relative_to(ROOT)), inputSha256=hashlib.sha256(args.input.read_bytes()).hexdigest(),
                  sourceModel=data['sourceModel'], sourceFrame=data['frame'],
                  sourceCameras=source_cameras, rawToCampusTransformSnapshot=tr,
                  rotationConvention='column vector directionCampus = cameraToWorldRotation @ directionCube; face f=0/r=90/b=180/l=-90 degrees yaw',
                  campusCameraCenter=center.tolist(), campusCameraToWorldRotation=rotation.tolist(),
                  fitCount=len(fit_indices), controlSingularValues=spread.tolist(),
                  fitAngularMedianDegrees=float(np.median(errors[fit_indices])), fitAngularMaxDegrees=float(errors[fit_indices].max()),
                  sensitivity=sensitivity, poseHeldoutCheck=validation, triangulationHeldoutChecks=source_checks,
                  initializationAttempts=initialization_attempts, correspondences=derived,
                  qualifications=['An experimental pose remains unaccepted until its independent controls and conditioning are reviewed.',
                                  'Fit/held-out/excluded roles are explicit in the input; excluded observations do not constrain the pose.',
                                  'Manual pixel perturbation holds SfM calibration/cameras and campus transform fixed; global +/-15% scale and stitching/seasonal errors are additional.',
                                  'No production model or previous automatic localization is changed.'])
    (args.out / 'manual-localization.json').write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n')
    # Preserve all explicit source clicks and projections as independently reviewable overlays.
    for sec in sorted({o['seconds'] for row in data['controls'] for o in row['aerialObservations']}):
        path = ROOT / f'artifacts/group-sfm/aerial-campus-coarse/images/aerial_f{sec * 25:07d}.jpg'
        im = Image.open(path).convert('RGB'); draw = ImageDraw.Draw(im)
        for src, der in zip(data['controls'], derived):
            for o in der['sourceProjections']:
                if o['seconds'] != sec: continue
                x, y = o['observedPixel']; px, py = o['projectedPixel']
                draw.ellipse((x-3, y-3, x+3, y+3), outline='yellow', width=1)
                draw.line((px-4, py, px+4, py), fill='magenta'); draw.line((px, py-4, px, py+4), fill='magenta')
                draw.text((x+4, y-12), src['id'].replace('library-', 'L-').replace('science-', 'S-'), fill='red')
        im.save(args.out / f'manual-projection-aerial-{sec}.jpg')
    for face in sorted({row['panoramaObservation']['face'] for row in data['controls']}):
        im = Image.open(BASE / f"scenes/{data['sceneId']}/l3/pano_{face}.png").convert('RGB'); draw = ImageDraw.Draw(im)
        for src, der in zip(data['controls'], derived):
            if src['panoramaObservation']['face'] != face: continue
            x, y = src['panoramaObservation']['pixel']; px, py = der['predictedPanoramaPixel']
            draw.ellipse((x-8, y-8, x+8, y+8), outline='yellow', width=3)
            draw.line((px-12, py, px+12, py), fill='magenta', width=3); draw.line((px, py-12, px, py+12), fill='magenta', width=3)
            draw.text((x+12, y), src['id'], fill='red', stroke_width=1)
        im.resize((1280, 1280)).save(args.out / f'manual-projection-panorama-{face}.jpg')
    print(json.dumps({k: v for k, v in output.items() if k not in ('correspondences', 'campusCameraToWorldRotation')}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
