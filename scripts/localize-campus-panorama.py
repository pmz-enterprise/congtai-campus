#!/usr/bin/env python3
"""Test public panorama cube faces against actual aerial 3D feature tracks.

No panorama list order, navigation link, or old parametric mesh is a metric
constraint. Original cube faces are calibrated 90-degree perspective images.
Failed/ambiguous pose attempts remain in the report and never move buildings.
"""
from pathlib import Path
import argparse
import json
import os
import sqlite3

os.environ.setdefault('OMP_NUM_THREADS', '4')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '2')
import cv2
import numpy as np
import pycolmap
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
PANO = ROOT / 'reference/panorama/cm720-201998c0555be124'
OUT = ROOT / 'artifacts/panorama-localization'


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def blob_table(connection, table, dtype):
    return {image_id: np.frombuffer(data, dtype=dtype).reshape(rows, cols)
            for image_id, rows, cols, data in connection.execute(f'SELECT image_id,rows,cols,data FROM {table}')}


def reference_index(reconstruction):
    db = sqlite3.connect(ROOT / 'artifacts/group-sfm/aerial-campus-coarse/database.db')
    keys, desc = blob_table(db, 'keypoints', np.float32), blob_table(db, 'descriptors', np.uint8)
    database_names = dict(db.execute('SELECT image_id,name FROM images'))
    descriptors, point_ids, observations = [], [], []
    for image in reconstruction.images.values():
        if database_names.get(image.image_id) != image.name:
            raise ValueError('Source image IDs/names do not agree with their original feature database')
        for index, point in enumerate(image.points2D):
            if not point.has_point3D():
                continue
            track = reconstruction.points3D[point.point3D_id]
            if track.track.length() < 3 or track.error > 1.2:
                continue
            if np.linalg.norm(keys[image.image_id][index, :2] - point.xy) > .01:
                raise ValueError('Reconstruction observation is not its source feature')
            descriptors.append(desc[image.image_id][index])
            point_ids.append(int(point.point3D_id))
            observations.append((image.name, index))
    values = np.asarray(descriptors, np.float32)
    values /= np.maximum(np.linalg.norm(values, axis=1, keepdims=True), 1e-8)
    matcher = cv2.FlannBasedMatcher(dict(algorithm=1, trees=8), dict(checks=128))
    matcher.add([values])
    matcher.train()
    return matcher, np.asarray(point_ids), observations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scene', action='append', default=[])
    parser.add_argument('--threads', type=int, default=6)
    parser.add_argument('--max-features', type=int, default=6000)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    image_dir = OUT / 'queries'
    image_dir.mkdir(exist_ok=True)
    manifest = json.loads((PANO / 'manifest.json').read_text())
    scenes = [scene for scene in manifest['scenes'] if not args.scene or scene['id'] in args.scene]
    query_metadata = {}
    for scene in scenes:
        # Keep a single resolution across the initial, reproducible localization
        # attempt even if higher-resolution copies arrive during acquisition.
        for face in ['f', 'r', 'b', 'l']:
            source = PANO / scene['levels']['vr']['faces'][face]['path']
            query_name = f"{scene['id']}_{face}.jpg"
            destination = image_dir / query_name
            if not destination.exists():
                destination.symlink_to(source.resolve())
            query_metadata[query_name] = dict(sceneId=scene['id'], sceneTitle=scene['title'], face=face,
                sourceImage=str(source.relative_to(ROOT)), sourceSha256=scene['levels']['vr']['faces'][face]['sha256'])
    feature_db = OUT / 'query-features.db'
    options = pycolmap.FeatureExtractionOptions()
    options.use_gpu = False
    options.num_threads = args.threads
    options.max_image_size = 1536
    options.sift.max_num_features = args.max_features
    reader = pycolmap.ImageReaderOptions()
    reader.camera_model = 'PINHOLE'
    reader.camera_params = '768,768,768,768'
    pycolmap.extract_features(feature_db, image_dir, list(query_metadata),
        camera_mode=pycolmap.CameraMode.SINGLE, reader_options=reader,
        extraction_options=options, device=pycolmap.Device.cpu)
    reconstruction = pycolmap.Reconstruction(ROOT / 'artifacts/group-sfm/aerial-campus-coarse/models/0')
    matcher, source_ids, source_observations = reference_index(reconstruction)
    db = sqlite3.connect(feature_db)
    keys, desc = blob_table(db, 'keypoints', np.float32), blob_table(db, 'descriptors', np.uint8)
    tf = json.loads((ROOT / 'src/data/reconstructed-frame.json').read_text())['transform']['rawToCampus']
    rotation, translation, scale = np.asarray(tf['rotation']), np.asarray(tf['translation']), tf['scale']
    camera = pycolmap.Camera(model='PINHOLE', width=1536, height=1536, params=[768, 768, 768, 768])
    estimation = pycolmap.AbsolutePoseEstimationOptions()
    estimation.ransac.max_error = 6
    estimation.ransac.max_num_trials = 15000
    estimation.ransac.min_inlier_ratio = .02
    estimation.ransac.random_seed = 42
    refinement = pycolmap.AbsolutePoseRefinementOptions()
    results = []
    for query_id, name in db.execute('SELECT image_id,name FROM images ORDER BY image_id'):
        if name not in query_metadata:
            continue
        features = desc[query_id].astype(np.float32)
        features /= np.maximum(np.linalg.norm(features, axis=1, keepdims=True), 1e-8)
        neighbors = matcher.knnMatch(features, k=12)
        candidates = []
        for nn in neighbors:
            if len(nn) < 2:
                continue
            best = nn[0]
            point_id = source_ids[best.trainIdx]
            runner = next((match for match in nn[1:] if source_ids[match.trainIdx] != point_id), None)
            if runner is None or best.distance >= .8 * runner.distance or best.distance > .8:
                continue
            candidates.append((best.distance / max(runner.distance, 1e-8), best.queryIdx, int(point_id), best.trainIdx))
        # A repeated window must not cast many votes for the same 3D point.
        unique = {}
        for entry in sorted(candidates):
            unique.setdefault(entry[2], entry)
        selected = list(unique.values())
        record = {**query_metadata[name], 'queryImage': name, 'featureCount': len(features),
            'candidateMatches': len(selected), 'status': 'insufficient_matches'}
        results.append(record)
        if len(selected) < 8:
            print(name, record['status'], len(selected), flush=True)
            continue
        uv = np.array([keys[query_id][row[1], :2] for row in selected], np.float64)
        xyz = np.array([reconstruction.points3D[row[2]].xyz for row in selected], np.float64)
        pose = pycolmap.estimate_and_refine_absolute_pose(uv, xyz, camera, estimation, refinement)
        if pose is None:
            record['status'] = 'pose_estimation_failed'
            print(name, record['status'], len(selected), flush=True)
            continue
        mask = np.asarray(pose['inlier_mask'], bool)
        transform = pose['cam_from_world']
        cam_rotation = transform.rotation.matrix()
        center_raw = -cam_rotation.T @ transform.translation
        center = scale * (rotation @ center_raw) + translation
        projected = camera.img_from_cam(xyz @ cam_rotation.T + transform.translation)
        errors = np.linalg.norm(projected - uv, axis=1)
        coverage = float(cv2.contourArea(cv2.convexHull(uv[mask].astype(np.float32))) / (1536 * 1536)) if mask.sum() >= 3 else 0
        source_names = sorted({source_observations[row[3]][0] for row, keep in zip(selected, mask) if keep})
        passed = bool(mask.sum() >= 20 and mask.mean() >= .12 and coverage > .025
            and np.median(errors[mask]) < 3 and np.percentile(errors[mask], 95) < 7)
        record.update(status='pose_candidate_requires_independent_review' if passed else 'rejected_weak_pose',
            inlierCount=int(mask.sum()), inlierRatio=float(mask.mean()), imageAreaCoverage=coverage,
            residualMedianPixels=float(np.median(errors[mask])), residualP95Pixels=float(np.percentile(errors[mask], 95)),
            rawCameraCenter=center_raw.tolist(), campusCameraCenter=center.tolist(),
            sourceCamFromWorld=transform.matrix().tolist(),
            campusCameraToWorldRotation=(rotation @ cam_rotation.T).tolist(), sourceImages=source_names,
            correspondences=[dict(queryPixel=point.tolist(), point3DId=row[2], campusPoint=(scale * (rotation @ pos) + translation).tolist(),
                sourceImage=source_observations[row[3]][0], inlier=bool(keep),
                residualPixels=float(error) if np.isfinite(error) else None)
                for row, point, pos, keep, error in zip(selected, uv, xyz, mask, errors)])
        image = Image.open(image_dir / name).convert('RGB')
        draw = ImageDraw.Draw(image)
        for point, reprojection, keep in zip(uv, projected, mask):
            if keep:
                x, y = point
                draw.ellipse((x - 4, y - 4, x + 4, y + 4), outline='#38ffaa', width=2)
                draw.line([tuple(point), tuple(reprojection)], fill='#ffcb56', width=2)
        image.save(OUT / f'{name.removesuffix(".jpg")}-inliers.jpg', quality=93)
        print(name, record['status'], record['inlierCount'], np.round(center, 2).tolist(), flush=True)
        dump(OUT / 'localization.json', dict(method='Known 90-degree cube PINHOLE + source SIFT track matches + robust absolute pose',
            coordinateFrame='campus frame with existing approximate uniform scale',
            sourceModel='artifacts/group-sfm/aerial-campus-coarse/models/0',
            limitations=['No independent held-out verification yet; a successful robust pose remains a candidate.',
                'Repetitive facade windows, vegetation and different capture seasons may yield false matches.',
                'No building or road geometry is changed by this experiment.'], faces=results))
    dump(OUT / 'localization.json', dict(method='Known 90-degree cube PINHOLE + source SIFT track matches + robust absolute pose',
        coordinateFrame='campus frame with existing approximate uniform scale', sourceModel='artifacts/group-sfm/aerial-campus-coarse/models/0',
        limitations=['Pose candidates require cross-face consistency and independent visible-feature review.',
            'Failed or weak candidates do not establish scene positions or move geometry.'], faces=results))


if __name__ == '__main__':
    main()
