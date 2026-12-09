#!/usr/bin/env python3
"""Align the existing 46-camera northern-field local SfM to real campus tracks.

Uses identical source pixels and proper similarities; existing model geometry
and old satellite footprints are never alignment controls.
"""
from pathlib import Path
import hashlib
import importlib.util
import json
import numpy as np
import pycolmap

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reference/spatial-layout/north-sports-review/local-alignment'
LOCAL = ROOT / 'artifacts/local-sfm-v1/aerial-014'
GLOBAL = ROOT / 'artifacts/group-sfm/aerial-campus-coarse'


def stats(values):
    a = np.asarray(values, float)
    return dict(count=len(a), median=float(np.median(a)),
                p95=float(np.percentile(a, 95)), maximum=float(a.max())) if len(a) else dict(count=0)


def save(name, data):
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location('alignment', ROOT / 'scripts/align-local-reconstructions.py')
    align = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(align)
    local = pycolmap.Reconstruction(LOCAL / 'models/1')
    target = pycolmap.Reconstruction(GLOBAL / 'models/0')
    ln = {i.name: i for i in local.images.values()}
    gn = {i.name: i for i in target.images.values()}
    shared = sorted(ln.keys() & gn.keys())
    hashes = {name: {key: hashlib.sha256((folder / 'images' / name).read_bytes()).hexdigest()
                     for key, folder in [('local', LOCAL), ('campus', GLOBAL)]} for name in shared}
    assert len(shared) >= 2 and all(d['local'] == d['campus'] for d in hashes.values())
    x, y, pairs, matching = align.point_pairs((local, ln, {}), (target, gn, {}), shared, .05, 1)
    quality = [(align.point_track_quality(local, pair[0][0]), align.point_track_quality(target, pair[0][1]))
               for pair in pairs]
    keep = np.array([all(q['trackLength'] >= 3 and q['reprojectionErrorPixels'] <= 1.5
                         and q['parallaxDegrees'] >= 1 for q in row) for row in quality])
    indices = np.flatnonzero(keep)
    assert len(indices) >= 100
    rng = np.random.default_rng(84)
    order = rng.permutation(len(indices))
    fitting = indices[order[1::3].tolist() + order[2::3].tolist()]
    held = indices[order[::3]]
    tf = json.loads((ROOT / 'src/data/reconstructed-frame.json').read_text())['transform']['rawToCampus']
    scale = tf['scale']
    model, inliers, _ = align.ransac(x[fitting], y[fitting], .5 / scale, 3000, 84)
    assert model is not None
    errors = np.linalg.norm(align.transform(x, model) - y, axis=1) * scale
    local_scale, local_rotation, local_translation = model
    cr = np.asarray(tf['rotation'])
    campus_tf = dict(scale=scale * local_scale, rotation=(cr @ local_rotation).tolist(),
                     translation=(scale * (cr @ local_translation) + tf['translation']).tolist())
    convert = lambda p: campus_tf['scale'] * (np.asarray(p) @ np.asarray(campus_tf['rotation']).T) + campus_tf['translation']
    cameras = []
    for name in shared:
        predicted = convert(ln[name].projection_center())
        actual = scale * (cr @ gn[name].projection_center()) + tf['translation']
        a = np.asarray(campus_tf['rotation']) @ ln[name].cam_from_world().rotation.matrix().T
        b = cr @ gn[name].cam_from_world().rotation.matrix().T
        angle = float(np.degrees(np.arccos(np.clip((np.trace(a.T @ b) - 1) / 2, -1, 1))))
        cameras.append(dict(image=name, centerDifferenceMetres=float(np.linalg.norm(predicted-actual)),
                            orientationDifferenceDegrees=angle))
    accepted = bool(inliers.mean() >= .8 and np.mean(errors[held] <= .5) >= .8
                    and max(c['orientationDifferenceDegrees'] for c in cameras) < 3)
    source_name = 'aerial_f0002000.jpg'
    observations = []
    for q in ln[source_name].points2D:
        if not q.has_point3D() or not (0 <= q.xy[0] <= 920 and 0 <= q.xy[1] <= 350):
            continue
        p = local.points3D[q.point3D_id]
        if p.track.length() < 3 or p.error > 1.5:
            continue
        observations.append(dict(localPointId=int(q.point3D_id), sourcePixel=q.xy.tolist(),
                                 campusXYZ=convert(p.xyz).tolist(), trackLength=p.track.length(),
                                 reprojectionErrorPixels=float(p.error)))
    report = dict(status='accepted-local-alignment' if accepted else 'needs-review',
                  sourceModel='artifacts/local-sfm-v1/aerial-014/models/1', registeredCameras=len(local.images),
                  sourcePoints=len(local.points3D), campusModel='artifacts/group-sfm/aerial-campus-coarse/models/0',
                  identicalSourceFrameHashes=hashes, pixelMatching=matching, candidatePairs=len(pairs),
                  qualityPairs=len(indices), fitPairs=len(fitting), fitInliers=int(inliers.sum()),
                  fitResidualMetres=stats(errors[fitting]), heldOutPairs=len(held),
                  heldOutResidualMetres=stats(errors[held]), heldOutInliersAtHalfMetre=int((errors[held] <= .5).sum()),
                  allRawPairResidualMetres=stats(errors), originalCampusTransform=tf,
                  localToCampus=campus_tf, properRotationDeterminant=float(np.linalg.det(campus_tf['rotation'])),
                  independentCameraChecks=cameras,
                  limitationsZh=['两幅相同源帧用于对应；相机未参加拟合，留出的是轨迹而非独立拍摄。',
                                 '对齐的是实际局部稀疏点，不表示隐藏墙面被扫描，也不改变约±15%全校尺度先验。'])
    save('alignment.json', report)
    save('north-source-80-tracks.json', dict(sourceImage=source_name, localToCampus=campus_tf,
                                           alignmentAccepted=accepted, observations=observations))
    if accepted:
        ids = np.array(list(local.points3D), dtype=np.int64)
        points = convert([local.points3D[int(i)].xyz for i in ids])
        np.savez_compressed(OUT / 'actual-local-sparse-campus.npz', pointIds=ids, campusXYZ=points)
    print(json.dumps({k: report[k] for k in ['status', 'candidatePairs', 'qualityPairs', 'fitInliers',
                                           'heldOutPairs', 'heldOutResidualMetres', 'independentCameraChecks']}, ensure_ascii=False))
    if not accepted:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
