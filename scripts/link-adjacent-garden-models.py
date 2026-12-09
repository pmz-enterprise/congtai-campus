#!/usr/bin/env python3
"""Link adjacent local garden models by original image features and real 3D tracks.

Unlike the earlier identical-frame audit, this explicitly matches *different*
source frames. No ICP, mesh control, frame-time substitution or image-ID merge.
"""
from pathlib import Path
import os
os.environ.setdefault('OMP_NUM_THREADS', '3')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '2')
import importlib.util
import json
import sqlite3
import numpy as np
import cv2
import pycolmap

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/detailed-reconstruction/garden-links'
spec = importlib.util.spec_from_file_location('align_audit', ROOT / 'scripts/align-local-reconstructions.py')
audit = importlib.util.module_from_spec(spec); spec.loader.exec_module(audit)


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def load(name):
    folder = ROOT / 'artifacts/local-sfm-v1' / name
    metric = json.loads((folder / 'metrics.json').read_text())
    model_id = metric['selectedModel']
    rec = pycolmap.Reconstruction(folder / 'models' / str(model_id))
    times = {row['image']: row['seconds'] for row in json.loads((folder / 'keyframes.json').read_text())}
    db = sqlite3.connect(f'file:{folder / "database.db"}?mode=ro', uri=True)
    names = dict(db.execute('SELECT image_id,name FROM images'))
    features = {}
    for image in rec.images.values():
        if names[image.image_id] != image.name:
            raise ValueError('Image ID/name mismatch inside its original database')
        rows, cols, blob = db.execute('SELECT rows,cols,data FROM keypoints WHERE image_id=?', (image.image_id,)).fetchone()
        keys = np.frombuffer(blob, np.float32).reshape(rows, cols)
        rows, cols, blob = db.execute('SELECT rows,cols,data FROM descriptors WHERE image_id=?', (image.image_id,)).fetchone()
        descriptors = np.frombuffer(blob, np.uint8).reshape(rows, cols).astype('f4')
        selected, point_ids = [], []
        for index, obs in enumerate(image.points2D):
            if not obs.has_point3D(): continue
            point = rec.points3D[obs.point3D_id]
            if point.track.length() < 4 or point.error > 1: continue
            if np.linalg.norm(obs.xy - keys[index, :2]) > .01:
                raise ValueError('Feature index does not refer to its original source pixel')
            selected.append(index); point_ids.append(int(obs.point3D_id))
        selected = np.asarray(selected, int)
        desc = descriptors[selected]
        desc /= np.maximum(np.linalg.norm(desc, axis=1, keepdims=True), 1e-8)
        features[image.name] = dict(pixel=keys[selected, :2], desc=desc,
            pointIds=np.asarray(point_ids, np.int64), seconds=times[image.name])
    return dict(name=name, folder=folder, modelId=model_id, rec=rec, features=features)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cv2.setNumThreads(2)
    source, target = load('immersive-017'), load('immersive-016')
    source_names = sorted(source['features'], key=lambda n: source['features'][n]['seconds'])
    target_names = sorted(target['features'], key=lambda n: target['features'][n]['seconds'])
    query_names = source_names[:8]
    reference_names = target_names[-8:]
    paired, pair_stats = {}, []
    for query_name in query_names:
        q = source['features'][query_name]
        for ref_name in reference_names:
            ref = target['features'][ref_name]
            matcher = cv2.FlannBasedMatcher(dict(algorithm=1, trees=5), dict(checks=96))
            matches = matcher.knnMatch(q['desc'], ref['desc'], k=2)
            good = [a for a, b in matches if a.distance < .72 * b.distance]
            if len(good) < 12: continue
            uv0 = np.asarray([q['pixel'][m.queryIdx] for m in good])
            uv1 = np.asarray([ref['pixel'][m.trainIdx] for m in good])
            _, mask = cv2.findFundamentalMat(uv0, uv1, cv2.USAC_MAGSAC, 1.5, .999, 10000)
            if mask is None: continue
            count = 0
            for m, inlier in zip(good, mask.ravel()):
                if not inlier: continue
                key = (int(q['pointIds'][m.queryIdx]), int(ref['pointIds'][m.trainIdx]))
                paired.setdefault(key, []).append(dict(sourceImage=query_name, targetImage=ref_name,
                    sourcePixel=q['pixel'][m.queryIdx].tolist(), targetPixel=ref['pixel'][m.trainIdx].tolist(),
                    descriptorDistance=float(m.distance)))
                count += 1
            pair_stats.append(dict(sourceImage=query_name, targetImage=ref_name, epipolarInliers=count))
    # Distinct image-pair votes reject ambiguous repeated-window associations.
    candidates = [(key, obs) for key, obs in paired.items()
                  if len({o['sourceImage'] for o in obs}) >= 2 and len({o['targetImage'] for o in obs}) >= 2]
    by_source, by_target = {}, {}
    for key, obs in sorted(candidates, key=lambda item: -len(item[1])):
        by_source.setdefault(key[0], key); by_target.setdefault(key[1], key)
    selected = [(key, obs) for key, obs in candidates if by_source[key[0]] == key and by_target[key[1]] == key]
    x = np.asarray([source['rec'].points3D[key[0]].xyz for key, _ in selected])
    y = np.asarray([target['rec'].points3D[key[1]].xyz for key, _ in selected])
    if len(x) < 30:
        write(OUT / 'adjacent-link.json', dict(status='insufficient_repeat_supported_real_3d_pairs', count=len(x), pairStats=pair_stats)); return
    radius = audit.scene_radius(y)
    rng = np.random.default_rng(836)
    permutation = rng.permutation(len(x)); train = permutation[:int(len(x) * .7)]; heldout = permutation[int(len(x) * .7):]
    threshold = radius * .012
    model, inlier, errors = audit.ransac(x[train], y[train], threshold, 3000, 284)
    if model is None: raise ValueError('No proper 3D similarity')
    full_errors = np.linalg.norm(audit.transform(x, model) - y, axis=1)
    held = full_errors[heldout]
    accepted = bool(inlier.mean() >= .8 and np.mean(held < threshold) >= .8 and np.median(held) < radius * .006)
    result = dict(status='shared_features_sim3_candidate' if accepted else 'rejected_alignment_validation',
        source=f'artifacts/local-sfm-v1/{source["name"]}/models/{source["modelId"]}',
        target=f'artifacts/local-sfm-v1/{target["name"]}/models/{target["modelId"]}',
        method='Original source-image SIFT with pairwise epipolar checks, repeated 3D pair voting, proper Sim3 train/heldout tracks',
        absoluteScaleKnown=False, sourceCoordinateFrame='Original immersive-017 selected component',
        targetCoordinateFrame='Original immersive-016 selected component',
        differentFrameIdentitiesPreserved=True, pairStats=pair_stats,
        scale=float(model[0]), rotation=model[1].tolist(), translation=model[2].tolist(),
        pairCount=len(x), trainCount=len(train), heldoutCount=len(heldout),
        sourceSpatialSingularRatio=audit.spread_singular_ratio(x), targetSpatialSingularRatio=audit.spread_singular_ratio(y),
        thresholdTargetUnits=threshold, targetSceneRadius=radius,
        trainInlierFraction=float(inlier.mean()), heldoutInlierFraction=float(np.mean(held < threshold)),
        heldoutErrorsTargetUnits=audit.stats(held),
        matches=[dict(sourcePointId=key[0], targetPointId=key[1], sourcePoint=x[i].tolist(), targetPoint=y[i].tolist(),
            observations=obs, errorTargetUnits=float(full_errors[i]), heldout=bool(i in heldout)) for i, (key, obs) in enumerate(selected)],
        limitations=['Relative local alignment only; no absolute campus scale or position established.',
            'A candidate needs additional original-image reprojection and conditioning review before production use.'])
    write(OUT / 'adjacent-link.json', result)
    print(json.dumps({k:v for k,v in result.items() if k not in ['matches','pairStats','rotation']}, ensure_ascii=False))


if __name__ == '__main__': main()
