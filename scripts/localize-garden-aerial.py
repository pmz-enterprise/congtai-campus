#!/usr/bin/env python3
"""Locate the omitted overhead garden shot using existing aerial 3D tracks.

This reads completed COLMAP databases without modifying either reconstruction.
The shared camera calibration is fixed. Alternate correspondences are held out
of pose fitting and reported separately; no guessed building mesh is a control.
"""
import importlib.util
import json
import os
import sqlite3
from pathlib import Path

os.environ.setdefault('OMP_NUM_THREADS', '4')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '2')
import cv2
import numpy as np
import pycolmap
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reference/spatial-layout/gardens'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location('localizer', ROOT / 'scripts/localize-campus-panorama.py')
    lib = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lib)
    rec = pycolmap.Reconstruction(ROOT / 'artifacts/group-sfm/aerial-campus-coarse/models/0')
    matcher, point_ids, observations = lib.reference_index(rec)
    query_dir = ROOT / 'artifacts/local-sfm-v1/aerial-010'
    db = sqlite3.connect(f'file:{query_dir / "database.db"}?mode=ro', uri=True)
    keys = lib.blob_table(db, 'keypoints', np.float32)
    desc = lib.blob_table(db, 'descriptors', np.uint8)
    calibration = rec.cameras[1]
    tf = json.loads((ROOT / 'src/data/reconstructed-frame.json').read_text())['transform']['rawToCampus']
    r, t, s = np.asarray(tf['rotation']), np.asarray(tf['translation']), tf['scale']
    results = []
    for qid, name in db.execute('SELECT image_id,name FROM images ORDER BY name'):
        if int(name[8:15]) not in [1404, 1428, 1452, 1472]:
            continue
        features = desc[qid].astype(np.float32)
        features /= np.maximum(np.linalg.norm(features, axis=1, keepdims=True), 1e-8)
        candidates = []
        for nn in matcher.knnMatch(features, k=12):
            best = nn[0]
            pid = point_ids[best.trainIdx]
            runner = next((v for v in nn[1:] if point_ids[v.trainIdx] != pid), None)
            if runner is not None and best.distance < .8 * runner.distance and best.distance < .8:
                candidates.append((best.distance / runner.distance, best.queryIdx, int(pid), best.trainIdx))
        unique = {}
        for row in sorted(candidates):
            unique.setdefault(row[2], row)
        rows = list(unique.values())
        uv = np.array([keys[qid][row[1], :2] for row in rows], np.float64)
        xyz = np.array([rec.points3D[row[2]].xyz for row in rows], np.float64)
        fit = np.arange(len(rows)) % 2 == 0
        item = {'image': name, 'sourceImage': str((query_dir / 'images' / name).relative_to(ROOT)),
                'seconds': int(name[8:15]) / 25, 'matches': len(rows), 'status': 'insufficient_matches'}
        results.append(item)
        if fit.sum() < 8:
            continue
        options = pycolmap.AbsolutePoseEstimationOptions()
        options.ransac.max_error = 4
        options.ransac.max_num_trials = 20000
        options.ransac.random_seed = 42
        refine = pycolmap.AbsolutePoseRefinementOptions()
        refine.refine_focal_length = False
        refine.refine_extra_params = False
        camera = pycolmap.Camera(model=calibration.model_name, width=1280, height=720, params=calibration.params.copy())
        pose = pycolmap.estimate_and_refine_absolute_pose(uv[fit], xyz[fit], camera, options, refine)
        if pose is None:
            item['status'] = 'pose_failed'
            continue
        rt = pose['cam_from_world']
        projected = camera.img_from_cam(rt * xyz)
        errors = np.linalg.norm(uv - projected, axis=1)
        inlier = errors < 4
        held = inlier & ~fit
        coverage = float(cv2.contourArea(cv2.convexHull(uv[inlier].astype(np.float32))) / (1280 * 720)) if inlier.sum() >= 3 else 0
        accepted = held.sum() >= 10 and inlier.sum() >= 30 and coverage > .04 and np.median(errors[held]) < 2
        raw_center = rt.inverse().translation
        item.update(status='held_out_validated_pose' if accepted else 'rejected_weak_pose',
                    fittedInliers=int((inlier & fit).sum()), heldOutInliers=int(held.sum()),
                    heldOutMedianPixels=float(np.median(errors[held])) if held.any() else None,
                    heldOutP95Pixels=float(np.percentile(errors[held], 95)) if held.any() else None,
                    coverage=coverage, camera= dict(model=camera.model_name, params=camera.params.tolist(), width=1280, height=720),
                    rawCamFromWorld=rt.matrix().tolist(), campusCameraCenter=(s * (r @ raw_center) + t).tolist(),
                    campusCameraToWorldRotation=(r @ rt.rotation.matrix().T).tolist(),
                    correspondences=[{'pixel': p.tolist(), 'trackId': row[2], 'inlier': bool(keep),
                      'fit': bool(was_fit), 'errorPixels': float(error) if np.isfinite(error) else None,
                      'campusPoint': (s * (r @ x) + t).tolist(), 'sourceImage': observations[row[3]][0]}
                      for row, p, x, keep, was_fit, error in zip(rows, uv, xyz, inlier, fit, errors)])
        image = Image.open(query_dir / 'images' / name).convert('RGB')
        draw = ImageDraw.Draw(image)
        for point, keep, was_fit in zip(uv, inlier, fit):
            if keep:
                x, y = point
                draw.ellipse((x-3,y-3,x+3,y+3), outline='#ffba45' if was_fit else '#45ffab', width=2)
        image.save(OUT / f'{name[:-4]}-localization.jpg', quality=93)
        print(name, item['status'], item['fittedInliers'], item['heldOutInliers'], item['heldOutMedianPixels'], item['campusCameraCenter'], flush=True)
    lib.dump(OUT / 'aerial-garden-localization.json', {'sourceModel': 'artifacts/group-sfm/aerial-campus-coarse/models/0',
       'sourceTransform': tf, 'method': 'Original COLMAP SIFT observations; fixed shared aerial calibration; interleaved independent correspondence holdout',
       'limitations': ['Only visible source tracks constrain the pose; held-out residuals do not establish unobserved garden boundaries.',
                       'Global scale is approximate (+/-15%); vegetation is not a ground control.'], 'images': results})


if __name__ == '__main__':
    main()
