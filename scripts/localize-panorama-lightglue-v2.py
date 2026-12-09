#!/usr/bin/env python3
"""Independent small-batch RootSIFT-LightGlue -> registered video-track PnP.

Outputs never modify source reconstructions, prior localization or campus mesh.
Only original image descriptors associated with real COLMAP tracks supply 3D.
"""
from pathlib import Path
import os
os.environ.setdefault('OMP_NUM_THREADS', '4')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '2')
import argparse
import hashlib
import importlib.util
import json
import sqlite3
import time
import cv2
import numpy as np
import pycolmap
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
import torch

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/panorama-localization-v2'
PANO = ROOT / 'reference/panorama/cm720-201998c0555be124'
SCENES = ['4712c49ee900a84f', '15f56832827668b7', '9461803bf8443b52', '48fdd1c6f6be0134']
SOURCE_TIMES = {
    SCENES[0]: [34, 50, 52, 54, 60, 62, 64, 66, 68],
    SCENES[1]: [60, 62, 64, 66, 68, 72, 74],
    SCENES[2]: [50, 52, 54],
    SCENES[3]: [60, 62, 64, 66, 68, 72, 74],
}


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def db_features(db, image_id):
    values = []
    for table, dtype in [('keypoints', np.float32), ('descriptors', np.uint8)]:
        rows, cols, data = db.execute(f'SELECT rows,cols,data FROM {table} WHERE image_id=?', (image_id,)).fetchone()
        values.append(np.frombuffer(data, dtype=dtype).reshape(rows, cols))
    return values


def subset(keys, desc, limit, point_ids=None):
    # Spatial quotas retain corners outside a single vegetation/wall cluster.
    scales = np.sqrt(np.maximum(1e-8, keys[:, 2] * keys[:, 5] - keys[:, 3] * keys[:, 4]))
    width, height = keys[:, :2].max(0) + 1
    cell = np.minimum(7, (keys[:, 0] / width * 8).astype(int)) + 8 * np.minimum(7, (keys[:, 1] / height * 8).astype(int))
    selected = []
    for grid in range(64):
        ids = np.flatnonzero(cell == grid)
        ranking = scales[ids] + (point_ids[ids] >= 0) * 100 if point_ids is not None else scales[ids]
        selected.extend(ids[np.argsort(ranking)[::-1]][:max(1, limit // 64)])
    selected = np.asarray(selected, dtype=int)
    return keys[selected], desc[selected], selected


def tensor_features(keys, desc, size):
    scales = np.sqrt(np.maximum(1e-8, keys[:, 2] * keys[:, 5] - keys[:, 3] * keys[:, 4]))
    # COLMAP DB defaults to L1_ROOT descriptors, quantized at 512. Only unit
    # normalization is applied; applying sqrt again would corrupt RootSIFT.
    descriptors = desc.astype(np.float32)
    descriptors /= np.maximum(np.linalg.norm(descriptors, axis=1, keepdims=True), 1e-8)
    return {k: torch.from_numpy(np.asarray(v, dtype=np.float32))[None]
            for k, v in dict(keypoints=keys[:, :2], descriptors=descriptors,
                             scales=scales, oris=np.arctan2(keys[:, 4], keys[:, 2]), image_size=size).items()}


def estimate_pose(rows, reconstruction, camera):
    if len(rows) < 8:
        return {'status': 'insufficient_real_3d_matches', 'matches': len(rows)}
    uv = np.array([row['queryPixel'] for row in rows], dtype=float)
    xyz = np.array([reconstruction.points3D[row['point3DId']].xyz for row in rows], dtype=float)
    opts = pycolmap.AbsolutePoseEstimationOptions()
    opts.ransac.max_error = 5
    opts.ransac.max_num_trials = 10000
    opts.ransac.min_inlier_ratio = .02
    opts.ransac.random_seed = 73
    pose = pycolmap.estimate_and_refine_absolute_pose(uv, xyz, camera, opts, pycolmap.AbsolutePoseRefinementOptions())
    if pose is None: return {'status': 'pnp_failed', 'matches': len(rows)}
    mask = np.asarray(pose['inlier_mask'], bool)
    tf = pose['cam_from_world']
    rotation = tf.rotation.matrix()
    center = -rotation.T @ tf.translation
    projected = camera.img_from_cam(xyz @ rotation.T + tf.translation)
    residual = np.linalg.norm(projected - uv, axis=1)
    singular = np.linalg.svd(xyz[mask] - xyz[mask].mean(0), compute_uv=False) if mask.sum() >= 3 else np.zeros(3)
    rank_ratio = float(singular[-1] / max(singular[0], 1e-9))
    coverage = float(cv2.contourArea(cv2.convexHull(uv[mask].astype(np.float32))) / 1536**2) if mask.sum() >= 3 else 0
    strong = mask.sum() >= 20 and mask.mean() >= .2 and coverage >= .035 and rank_ratio > .015
    return dict(status='single_face_candidate_requires_review' if strong else 'rejected_weak_or_planar_pose',
                matches=len(rows), inliers=int(mask.sum()), inlierRatio=float(mask.mean()), coverage=coverage,
                controlPointSvdRatio=rank_ratio, medianResidualPixels=float(np.median(residual[mask])),
                rawCenter=center.tolist(), rawCameraToWorld=rotation.T.tolist(),
                correspondences=[{**r, 'inlier': bool(keep), 'rawPoint': p.tolist(),
                                  'residualPixels': float(error) if np.isfinite(error) else None}
                                 for r, keep, p, error in zip(rows, mask, xyz, residual)])


def joint_pose(faces):
    seeds = [row for row in faces if row.get('inliers', 0) >= 8]
    if not seeds: return {'status': 'rejected_no_face_seed'}
    rotations = {face: Rotation.from_euler('y', angle, degrees=True).as_matrix() for face, angle in dict(f=0, r=90, b=180, l=-90).items()}
    all_rows = [(f['face'], c) for f in faces for c in f.get('correspondences', [])]
    points = np.array([c['rawPoint'] for _, c in all_rows])
    bearings = np.array([rotations[face] @ np.r_[(np.array(c['queryPixel']) - 768) / 768, 1] for face, c in all_rows])
    bearings /= np.linalg.norm(bearings, axis=1, keepdims=True)
    def residual(params, indices):
        predicted = (points[indices] - params[3:]) @ Rotation.from_rotvec(params[:3]).as_matrix()
        predicted /= np.maximum(np.linalg.norm(predicted, axis=1, keepdims=True), 1e-9)
        return (predicted - bearings[indices]).ravel()
    best = None
    for seed in seeds:
        orientation = np.array(seed['rawCameraToWorld']) @ rotations[seed['face']].T
        params = np.r_[Rotation.from_matrix(orientation).as_rotvec(), seed['rawCenter']]
        for _ in range(6):
            error = np.linalg.norm(residual(params, np.arange(len(points))).reshape(-1, 3), axis=1)
            use = np.flatnonzero(error < .016)
            if len(use) < 8: break
            params = least_squares(residual, params, args=(use,), loss='soft_l1', f_scale=.003, max_nfev=80).x
        error = np.linalg.norm(residual(params, np.arange(len(points))).reshape(-1, 3), axis=1)
        use = np.flatnonzero(error < .009)
        unique = len({all_rows[i][1]['point3DId'] for i in use})
        if best is None or unique > best[0]: best = (unique, params, use, error)
    unique, params, use, errors = best
    per_face = {f: sum(all_rows[i][0] == f for i in use) for f in rotations}
    supported = [f for f, count in per_face.items() if count >= 8]
    source_images = sorted({r for i in use for r in all_rows[i][1]['sourceImages']})
    singular = np.linalg.svd(points[use] - points[use].mean(0), compute_uv=False) if len(use) >= 3 else np.zeros(3)
    ratio = float(singular[-1] / max(singular[0], 1e-9))
    accepted = unique >= 30 and len(supported) >= 2 and len(source_images) >= 3 and ratio > .015
    return dict(status='joint_candidate_requires_independent_review' if accepted else 'rejected_insufficient_cross_face_or_spatial_support',
                unique3DPoints=unique, inliers=len(use), perFaceInliers=per_face, supportedFaces=supported,
                sourceImages=source_images, controlPointSvdRatio=ratio, rawCenter=params[3:].tolist(),
                rawPanoramaToWorld=Rotation.from_rotvec(params[:3]).as_matrix().tolist(),
                inlierCorrespondences=[dict(face=all_rows[i][0], **all_rows[i][1]) for i in use])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scene', action='append')
    parser.add_argument('--max-features', type=int, default=1536)
    parser.add_argument('--references-per-face', type=int, default=3)
    parser.add_argument('--model', default='aerial', help='aerial or immersive-NNN local segment')
    parser.add_argument('--model-id', type=int, help='Explicit COLMAP component; otherwise metrics.selectedModel is used for local segments')
    parser.add_argument('--name', help='Independent output label; preserves earlier pilot reports')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(4)
    cv2.setNumThreads(2)
    module_spec = importlib.util.spec_from_file_location('archived_official_lightglue', OUT / 'tools/lightglue.py')
    module = importlib.util.module_from_spec(module_spec); module_spec.loader.exec_module(module)
    matcher = module.LightGlue(features=None, input_dim=128, add_scale_ori=True, flash=False).eval()
    weights = torch.load(OUT / 'tools/sift_lightglue.pth', map_location='cpu', weights_only=True)
    for i in range(9):
        weights = {k.replace(f'self_attn.{i}', f'transformers.{i}.self_attn').replace(f'cross_attn.{i}', f'transformers.{i}.cross_attn'): v for k, v in weights.items()}
    missing = matcher.load_state_dict(weights, strict=False)
    if missing.missing_keys != ['confidence_thresholds'] or missing.unexpected_keys: raise ValueError(str(missing))
    model_root = ROOT / ('artifacts/group-sfm/aerial-campus-coarse' if args.model == 'aerial' else f'artifacts/local-sfm-v1/{args.model}')
    metrics_path = model_root / 'metrics.json'
    metrics = json.loads(metrics_path.read_text()) if metrics_path.exists() else {}
    model_id = args.model_id if args.model_id is not None else metrics.get('selectedModel', 0)
    reconstruction_path = model_root / 'models' / str(model_id)
    reconstruction = pycolmap.Reconstruction(reconstruction_path)
    ref_db = sqlite3.connect(f'file:{model_root / "database.db"}?mode=ro', uri=True)
    query_db = sqlite3.connect(f'file:{ROOT / "artifacts/panorama-localization/query-features.db"}?mode=ro', uri=True)
    reference = []
    for image in reconstruction.images.values():
        keys, desc = db_features(ref_db, image.image_id)
        point_ids = np.full(len(keys), -1, dtype=np.int64)
        for index, point in enumerate(image.points2D):
            if not point.has_point3D(): continue
            track = reconstruction.points3D[point.point3D_id]
            if track.track.length() >= 3 and track.error <= 1.2:
                if np.linalg.norm(keys[index, :2] - point.xy) > .01: raise ValueError('DB observation index mismatch')
                point_ids[index] = point.point3D_id
        sub_keys, sub_desc, indices = subset(keys, desc, args.max_features, point_ids)
        camera = reconstruction.cameras[image.camera_id]
        reference.append(dict(name=image.name, imageId=image.image_id, features=tensor_features(sub_keys, sub_desc, [camera.width, camera.height]),
                              keys=sub_keys, ids=point_ids[indices], descriptor=sub_desc.astype(np.float32) / 512,
                              originalIndices=indices))
    scenes = json.loads((PANO / 'manifest.json').read_text())['scenes']
    report = {'method': 'Official SIFT-LightGlue pretrained matcher; original RootSIFT and COLMAP track association; PnP + common-center cube bearing refinement',
              'sourceModel': str(reconstruction_path.relative_to(ROOT)),
              'sourceComponentSelection': {'modelId': model_id, 'explicitOverride': args.model_id is not None,
                    'metricsSelectedModel': metrics.get('selectedModel'), 'registeredImages': reconstruction.num_reg_images(),
                    'points3D': reconstruction.num_points3D(),
                    'correction': 'Earlier local pilot script hardcoded models/0. Correct local component is now selected explicitly/from metrics; earlier reports remain unchanged.'},
              'coordinateFrame': 'raw original aerial model; no mesh controls' if args.model == 'aerial' else f'{args.model} local arbitrary scale/orientation; not campus registered',
              'thresholds': {'minTrackLength': 3, 'maxTrackError': 1.2, 'jointMinUniquePoints': 30, 'jointMinFaces': 2, 'jointMinPointsPerFace': 8, 'minControlSvdRatio': .015},
              'limits': ['Candidates require independent physical-feature review; matches on repeated facades can be false.', 'No campus geometry is a control; no geometry or previous localization file is changed.', 'Local segment coordinates are never presented as global campus coordinates.'], 'scenes': []}
    camera = pycolmap.Camera(model='PINHOLE', width=1536, height=1536, params=[768, 768, 768, 768])
    for scene_id in args.scene or SCENES:
        title = next(s['title'] for s in scenes if s['id'] == scene_id)
        scene_result = {'sceneId': scene_id, 'title': title, 'faces': []}; report['scenes'].append(scene_result)
        for face in 'frbl':
            qname = f'{scene_id}_{face}.jpg'
            qid = query_db.execute('SELECT image_id FROM images WHERE name=?', (qname,)).fetchone()[0]
            keys, desc = db_features(query_db, qid)
            keys, desc, qindices = subset(keys, desc, args.max_features)
            query_features = tensor_features(keys, desc, [1536, 1536])
            candidates = [r for r in reference if args.model != 'aerial' or int(r['name'].split('f')[1].split('.')[0]) / 25 in SOURCE_TIMES[scene_id]]
            # Rank candidate images using original descriptor agreement only.
            # This is retrieval, never a geometric vote or a campus position.
            bf = cv2.BFMatcher(cv2.NORM_L2)
            scores = []
            for ref in candidates:
                matches = bf.knnMatch(desc.astype(np.float32), ref['descriptor'] * 512, k=2)
                scores.append((sum(m[0].distance < .82 * m[1].distance for m in matches if len(m) == 2), ref))
            selected_refs = [r for _, r in sorted(scores, key=lambda x: x[0], reverse=True)[:args.references_per_face]]
            rows, pairs = [], []
            for ref in selected_refs:
                started = time.time()
                with torch.inference_mode(): prediction = matcher({'image0': query_features, 'image1': ref['features']})
                matches = prediction['matches'][0].numpy(); confidence = prediction['scores'][0].numpy()
                if len(matches) >= 8:
                    _, geom = cv2.findFundamentalMat(keys[matches[:, 0], :2], ref['keys'][matches[:, 1], :2], cv2.USAC_MAGSAC, 3., .999, 5000)
                    use = geom.ravel().astype(bool) if geom is not None else np.zeros(len(matches), bool)
                else: use = np.zeros(len(matches), bool)
                real = 0
                for pair, score, keep in zip(matches, confidence, use):
                    qi, ri = pair
                    if not keep or ref['ids'][ri] < 0: continue
                    real += 1
                    rows.append(dict(queryPixel=keys[qi, :2].tolist(), queryFeatureIndex=int(qindices[qi]), point3DId=int(ref['ids'][ri]),
                                     sourceImages=[ref['name']], referencePixel=ref['keys'][ri, :2].tolist(), confidence=float(score)))
                pairs.append(dict(source=ref['name'], networkMatches=len(matches), epipolarInliers=int(use.sum()), real3DMatches=real, seconds=round(time.time() - started, 2)))
            # One physical 3D track and one query feature may vote only once.
            unique, query_seen = {}, set()
            for row in sorted(rows, key=lambda r: -r['confidence']):
                pid, qi = row['point3DId'], row['queryFeatureIndex']
                if pid in unique:
                    unique[pid]['sourceImages'] = sorted(set(unique[pid]['sourceImages'] + row['sourceImages']))
                elif qi not in query_seen: unique[pid] = row; query_seen.add(qi)
            result = {'face': face, 'querySource': str((PANO / 'scenes' / scene_id / 'vr' / f'pano_{face}.jpg').relative_to(ROOT)),
                      'pairs': pairs, **estimate_pose(list(unique.values()), reconstruction, camera)}
            if 'correspondences' not in result: result['correspondences'] = list(unique.values())
            if result.get('inliers', 0) < 8:
                # Weak PnP output is not a seed for common-center refinement.
                result['eligibleJointSeed'] = False
            scene_result['faces'].append(result)
            print(scene_id, face, result['status'], 'matches', result.get('matches'), 'inliers', result.get('inliers'), flush=True)
            dump(OUT / f'{args.name or args.model}-lightglue-results.json', report)
        scene_result['joint'] = joint_pose(scene_result['faces'])
        print('JOINT', scene_id, scene_result['joint']['status'], scene_result['joint'].get('perFaceInliers'), flush=True)
        dump(OUT / f'{args.name or args.model}-lightglue-results.json', report)


if __name__ == '__main__': main()
