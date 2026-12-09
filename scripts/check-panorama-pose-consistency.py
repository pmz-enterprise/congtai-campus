#!/usr/bin/env python3
"""Require multiple faces to agree on one panorama camera center and rotation."""
from pathlib import Path
import json
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/panorama-localization'


def main():
    original = json.loads((OUT / 'localization.json').read_text())
    groups = {}
    for face in original['faces']:
        groups.setdefault(face['sceneId'], []).append(face)
    result = []
    for scene_id, faces in groups.items():
        seeds = [face for face in faces if face.get('inlierCount', 0) >= 8]
        row = dict(sceneId=scene_id, title=faces[0]['sceneTitle'], status='not_localized', attempts=[])
        result.append(row)
        if not seeds:
            continue
        rotations = {face: Rotation.from_euler('y', angle, degrees=True).as_matrix()
                     for face, angle in dict(f=0, r=90, b=180, l=-90).items()}
        observations = [(face['face'], point) for face in faces for point in face.get('correspondences', [])]
        points = np.asarray([point['campusPoint'] for _, point in observations])
        directions = np.asarray([rotations[face] @ np.r_[(np.asarray(point['queryPixel']) - 768) / 768, 1]
                                 for face, point in observations])
        directions /= np.linalg.norm(directions, axis=1, keepdims=True)
        def residual(params, indices):
            rotation = Rotation.from_rotvec(params[:3]).as_matrix()
            bearing = (points[indices] - params[3:]) @ rotation
            bearing /= np.maximum(np.linalg.norm(bearing, axis=1, keepdims=True), 1e-9)
            return (bearing - directions[indices]).ravel()
        best = None
        for seed in seeds:
            camera_to_world = np.asarray(seed['campusCameraToWorldRotation']) @ rotations[seed['face']].T
            params = np.r_[Rotation.from_matrix(camera_to_world).as_rotvec(), seed['campusCameraCenter']]
            for _ in range(10):
                error = np.linalg.norm(residual(params, np.arange(len(points))).reshape(-1, 3), axis=1)
                use = np.flatnonzero(error < .016)
                if len(use) < 8:
                    break
                opt = least_squares(residual, params, args=(use,), loss='soft_l1', f_scale=.004, max_nfev=100)
                if np.linalg.norm(params - opt.x) < 1e-7:
                    break
                params = opt.x
            error = np.linalg.norm(residual(params, np.arange(len(points))).reshape(-1, 3), axis=1)
            use = np.flatnonzero(error < .01)
            counts = {face: sum(observations[i][0] == face for i in use) for face in rotations}
            row['attempts'].append(dict(seedFace=seed['face'], inlierCount=len(use), perFace=counts,
                center=params[3:].tolist()))
            if best is None or len(use) > len(best[1]):
                best = (params, use, counts, error)
        params, use, counts, error = best
        supported = [face for face, count in counts.items() if count >= 8]
        accepted = len(use) >= 30 and len(supported) >= 2
        row.update(status='multi_face_pose_candidate' if accepted else 'rejected_cross_face_support',
            inlierCount=len(use), supportedFaces=supported, perFaceInliers=counts,
            campusCameraCenter=params[3:].tolist(), campusCameraToWorldRotation=Rotation.from_rotvec(params[:3]).as_matrix().tolist(),
            angularResidualMedianDegrees=float(np.degrees(2 * np.arcsin(np.clip(np.median(error[use]) / 2, 0, 1)))) if len(use) else None)
        if accepted:
            rng = np.random.default_rng(73)
            track_ids = sorted({observations[i][1]['point3DId'] for i in use})
            shuffled = rng.permutation(track_ids)
            train_ids = set(map(int, shuffled[:int(len(shuffled) * .75)]))
            train = np.asarray([i for i in use if observations[i][1]['point3DId'] in train_ids])
            holdout = np.asarray([i for i in use if observations[i][1]['point3DId'] not in train_ids])
            fitted = least_squares(residual, params, args=(train,), loss='soft_l1', f_scale=.004, max_nfev=100)
            validation = np.linalg.norm(residual(fitted.x, holdout).reshape(-1, 3), axis=1)
            row['heldoutCheck'] = dict(trainCount=len(train), heldoutCount=len(holdout),
                disjointTrackIds=True, trainTrackIds=sorted(train_ids),
                heldoutTrackIds=sorted(set(track_ids) - train_ids),
                medianAngularErrorDegrees=float(np.degrees(2 * np.arcsin(np.clip(np.median(validation) / 2, 0, 1)))),
                maximumAngularErrorDegrees=float(np.degrees(2 * np.arcsin(np.clip(np.max(validation) / 2, 0, 1)))),
                centerChangeMetersApprox=float(np.linalg.norm(params[3:] - fitted.x[3:])))
            row['inliers'] = [dict(face=observations[i][0], **observations[i][1]) for i in use]
    output = dict(method='Common-center and known cube-rotation consistency across panorama faces; robust bearing refinement',
        coordinateFrame='Existing aerial video campus frame; approximate metric scale', scenes=result,
        qualification='Candidates retain stitching and cross-season uncertainty; held-out observations are disjoint tracks selected after initial matching. No geometry is moved by this check.')
    reviews = ROOT / 'reference/panorama/cm720-201998c0555be124/pose-reviews.json'
    if reviews.exists():
        by_scene = {review['sceneId']: review for review in json.loads(reviews.read_text())['reviews']}
        for row in result:
            review = by_scene.get(row['sceneId'])
            if review and row['status'] == 'multi_face_pose_candidate':
                row['independentReviewAccepted'] = review['accepted']
                row['independentReview'] = review
    (OUT / 'multi-face-consistency.json').write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps([{k: v for k, v in row.items() if k not in ['attempts', 'inliers', 'campusCameraToWorldRotation']} for row in result], ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
