#!/usr/bin/env python3
"""Audit a real shared-camera clip reconstruction without assigning campus units.

Run after reconstruct-segments.py --worker JOB. Camera comparisons against
separate clip runs are diagnostic, not independent ground truth or drift causes.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shlex

os.environ['OMP_NUM_THREADS'] = '2'
os.environ['OPENBLAS_NUM_THREADS'] = '2'
import numpy as np
import pycolmap

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('component_export', ROOT / 'scripts/export-aligned-components.py')
export = importlib.util.module_from_spec(spec)
spec.loader.exec_module(export)
align = export.ALIGNMENT


def stat(values):
    x = np.asarray(values)
    if not len(x):
        return None
    return dict(median=float(np.median(x)), p95=float(np.percentile(x, 95)), maximum=float(x.max()))


def time_ranges(times, gap):
    groups = []
    for t in sorted(times):
        if not groups or t - groups[-1][-1] > gap:
            groups.append([t])
        else:
            groups[-1].append(t)
    return [dict(startSeconds=g[0], endSeconds=g[-1], frames=len(g)) for g in groups]


def rotation_degrees(r):
    return float(np.degrees(np.arccos(np.clip((np.trace(r) - 1) / 2, -1, 1))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--joint', type=Path, default=ROOT / 'artifacts/local-sfm-joint-v1/immersive-004005-joint')
    parser.add_argument('--compare', type=Path, nargs='*', default=[ROOT / 'artifacts/local-sfm-v1/immersive-004', ROOT / 'artifacts/local-sfm-v1/immersive-005'])
    parser.add_argument('--title', help='Display title; defaults to the joint job title or segment id')
    args = parser.parse_args()
    folder = args.joint
    job = json.loads((folder / 'job.json').read_text())
    title = args.title or job['segment'].get('title') or job['segment']['id']
    metrics = json.loads((folder / 'metrics.json').read_text())
    if metrics.get('status') != 'reconstructed':
        raise ValueError(f'Cannot audit unfinished/failed model: {metrics.get("status")}')
    rec = pycolmap.Reconstruction(folder / 'models' / str(metrics['selectedModel']))
    frames = json.loads((folder / 'keyframes.json').read_text())
    by_name = {frame['image']: frame for frame in frames}
    cameras = json.loads((folder / 'cameras.json').read_text())
    registered = {camera['image']: camera for camera in cameras}
    points = list(rec.points3D.items())
    ids = np.asarray([pid for pid, _ in points], dtype=np.uint64)
    xyz = np.asarray([p.xyz for _, p in points])
    rgb = np.asarray([p.color for _, p in points], dtype=np.uint8)
    q = [align.point_track_quality(rec, int(pid)) for pid in ids]
    error = np.asarray([v['reprojectionErrorPixels'] for v in q])
    length = np.asarray([v['trackLength'] for v in q], dtype=np.uint16)
    angle = np.asarray([v['parallaxDegrees'] for v in q])
    good = (np.isfinite(error) & (error >= 0) & (error <= 1) & (length >= 4) & (angle >= 5))
    labels, quality = np.zeros(len(xyz), dtype=np.uint16), good.astype(np.uint8)
    export.write_ply(folder / 'reliable.ply', xyz[good], rgb[good], labels[good], quality[good],
                     error[good], length[good], angle[good], ids[good])
    np.savez_compressed(folder / 'quality-labels.npz', sourcePointId=ids, qualityCode=quality,
                        reprojectionError=error, trackLength=length, parallaxDegrees=angle)
    cam_xyz = np.asarray([c['center'] for c in cameras])
    baseline = float(np.max(np.linalg.norm(cam_xyz - cam_xyz[0], axis=1)))
    step = np.linalg.norm(np.diff(cam_xyz, axis=0), axis=1)
    turns = [rotation_degrees(np.asarray(a['worldToCamera'])[:, :3] @ np.asarray(b['worldToCamera'])[:, :3].T)
             for a, b in zip(cameras[:-1], cameras[1:])]
    camera_ids = sorted({rec.images[i].camera_id for i in rec.reg_image_ids()})
    camera_records = [{'id': int(i), 'model': rec.cameras[i].model_name,
                       'parameters': rec.cameras[i].params.tolist(),
                       'size': [rec.cameras[i].width, rec.cameras[i].height]} for i in camera_ids]
    if len(camera_ids) != 1:
        raise ValueError('Joint reconstruction did not preserve its single shared camera')
    focal_ratio = job['settings'].get('focalRatioPrior')
    initial = [camera_records[0]['size'][0] * focal_ratio, camera_records[0]['size'][0] / 2,
               camera_records[0]['size'][1] / 2, 0] if focal_ratio is not None else None
    comparisons = []
    union_names = set()
    for source in args.compare:
        original_metrics = json.loads((source / 'metrics.json').read_text())
        if original_metrics.get('sourceFile') != metrics.get('sourceFile'):
            raise ValueError(f'Different native source video: {source}')
        original_frames = json.loads((source / 'keyframes.json').read_text())
        old_cameras = {c['image']: c for c in json.loads((source / 'cameras.json').read_text())}
        union_names.update(frame['image'] for frame in original_frames)
        common = sorted(set(old_cameras) & set(registered))
        same = all(hashlib.sha256((folder / 'images' / name).read_bytes()).digest() ==
                   hashlib.sha256((source / 'images' / name).read_bytes()).digest() for name in common)
        old = np.asarray([old_cameras[name]['center'] for name in common])
        new = np.asarray([registered[name]['center'] for name in common])
        if len(common) < 3:
            comparisons.append({'originalSegment': source.name, 'sharedRegisteredFrames': len(common),
                                'identicalSourceJPEGs': same, 'status': 'insufficient_common_registered_frames',
                                'originalInputFrames': len(original_frames),
                                'registeredOriginalFramesInJoint': sum(f['image'] in registered for f in original_frames)})
            continue
        fit = align.similarity(old, new)
        singular = np.linalg.svd(old - old.mean(axis=0), compute_uv=False)
        fit_error = np.linalg.norm(align.transform(old, fit) - new, axis=1)
        old_baseline = float(np.max(np.linalg.norm(old - old[0], axis=1)))
        new_baseline = float(np.max(np.linalg.norm(new - new[0], axis=1)))
        orientation = []
        ratios = []
        for name in common:
            predicted = np.asarray(old_cameras[name]['worldToCamera'])[:, :3] @ fit[1].T
            actual = np.asarray(registered[name]['worldToCamera'])[:, :3]
            orientation.append(rotation_degrees(predicted @ actual.T))
        for a in range(len(common)):
            for b in range(a + 1, len(common)):
                distance = np.linalg.norm(old[b] - old[a])
                if distance >= .15 * old_baseline:
                    ratios.append(float(np.linalg.norm(new[b] - new[a]) / distance))
        comparisons.append({'originalSegment': source.name, 'sharedRegisteredFrames': len(common),
                            'identicalSourceJPEGs': same, 'registeredOriginalFramesInJoint': sum(f['image'] in registered for f in original_frames),
                            'originalInputFrames': len(original_frames), 'cameraCenterFitToJoint': export.as_json(fit),
                            'cameraCenterResidualNormalizedByJointSegmentBaseline': stat(fit_error / new_baseline),
                            'cameraOrientationDifferenceDegrees': stat(orientation),
                            'pairwiseCameraScaleRatioMedian': float(np.median(ratios)),
                            'pairwiseCameraScaleRatioP10P90': np.percentile(ratios, [10, 90]).tolist(),
                            'cameraCenterSingularValueRatios': (singular / singular[0]).tolist(),
                            'rotationFromCentersWeaklyConstrained': bool(singular[1] / singular[0] < .01),
                            'qualification': 'Cross-run consistency only; uses the same source images and is not independent geometric ground truth.'})
    reliable_ids = set(int(pid) for pid in ids[good])
    visible = []
    for iid in rec.reg_image_ids():
        image = rec.images[iid]
        cells = set()
        count = 0
        for p in image.points2D:
            if p.has_point3D() and p.point3D_id in reliable_ids:
                count += 1
                cells.add((min(3, max(0, int(p.xy[0] / 320))), min(3, max(0, int(p.xy[1] / 180)))))
        visible.append({'image': image.name, 'seconds': by_name[image.name]['seconds'],
                        'reliablePointObservations': count, 'occupied4x4ImageCells': len(cells)})
    visible.sort(key=lambda value: value['seconds'])
    result = {'segmentId': metrics['segmentId'], 'selectedModel': metrics['selectedModel'],
              'status': metrics['status'], 'sourceQuality': metrics['quality'],
              'sharedCameraCount': len(camera_ids), 'sharedCamera': camera_records[0],
              'title': title, 'members': job['segment'].get('members', [p.name for p in args.compare]),
              'focalRatioInitial': focal_ratio, 'initialParameters': initial,
              'sourceFrameUnionExact': union_names == set(by_name),
              'inputFrames': len(frames), 'registeredFrames': len(cameras),
              'registeredRanges': time_ranges([c['seconds'] for c in cameras], .5),
              'unregisteredRanges': time_ranges([f['seconds'] for f in frames if f['image'] not in registered], .5),
              'rawPoints': len(xyz), 'reliablePoints': int(good.sum()), 'reliableFraction': float(good.mean()),
              'pointQualityPredicate': 'trackLength>=4, farthest-observed-camera ray parallax>=5 degrees, point reprojectionError<=1 pixel',
              'parallaxDegrees': stat(angle), 'reliableParallaxDegrees': stat(angle[good]),
              'reprojectionErrorPixels': stat(error), 'reliableReprojectionErrorPixels': stat(error[good]),
              'trackLength': stat(length), 'cameraBaselineLocalUnits': baseline,
              'temporalCameraStepNormalizedByBaseline': stat(step / baseline),
              'temporalRotationDegrees': stat(turns), 'reliableBoundsLocalUnits': export.bounds(xyz[good]) if good.any() else None,
              'frameCoverage': visible, 'crossRunCameraDiagnostics': comparisons,
              'absoluteScaleKnown': False, 'georeferenced': False, 'campusPlacement': None,
              'surfaceCompletenessKnown': False,
              'pointQualityIsNotModelValidation': True,
              'limitations': ['Single monocular continuous shot; scale is arbitrary and camera trajectory has no surveyed control.',
                              'Reliable sparse tracks are observations, not a complete surface, road width or vegetation shape.',
                              'Registration and reprojection alone do not certify all depth; raw weak-parallax tails are retained.',
                              'Separate-run comparisons do not prove self-calibration caused the previous residual tail.']}
    run_log = (folder / 'run.log').read_text(errors='replace')
    result['mappingStoppedAtRuntimeBudget'] = 'Reached maximum runtime' in run_log
    result['temporalLargestTranslationSteps'] = [
        {'startSeconds': cameras[int(i)]['seconds'], 'endSeconds': cameras[int(i) + 1]['seconds'],
         'translationNormalizedByBaseline': float(step[int(i)] / baseline)}
        for i in np.argsort(step)[-5:][::-1]]
    if metrics.get('quality') != 'locally_usable':
        result['reviewWarning'] = 'Fragmentary original model quality is retained. Qualified points do not certify the incomplete model, intrinsic calibration, clip-to-clip consistency or campus placement.'
    resume_path = folder / 'resume-note.json'
    if resume_path.exists():
        result['executionHistory'] = json.loads(resume_path.read_text())
    export.dump(folder / 'joint-audit.json', result)
    lines = [f'# {title} — shared-camera reconstruction audit', '',
             f'- One fresh database and one SIMPLE_RADIAL camera; {len(cameras)}/{len(frames)} source frames registered.',
             f'- Original model quality: {metrics["quality"]}. Mapping stopped at the configured runtime budget: {result["mappingStoppedAtRuntimeBudget"]}.',
             f'- Source-frame set exactly equals the compared original clips’ union: {result["sourceFrameUnionExact"]}. Members: {", ".join(result["members"])}.',
             f'- Initial camera: {initial}; final: {camera_records[0]["parameters"]}. Focal/radial refinement allowed; structure-less fallback disabled.',
             f'- Sparse points: {len(xyz)} raw, {int(good.sum())} independently filtered reliable tracks ({good.mean():.1%}).',
             f'- Unregistered time ranges: {result["unregisteredRanges"]}.',
             '- All points and cameras share the joint reconstruction’s arbitrary coordinate frame. Absolute dimensions and campus placement are unknown.', '',
             '| Original clip | Shared frames | Center residual median / P95 (fraction of segment baseline) | Orientation median / P95 |',
             '|---|---:|---:|---:|']
    for comparison in comparisons:
        if 'cameraCenterResidualNormalizedByJointSegmentBaseline' not in comparison:
            lines.append(f'| {comparison["originalSegment"]} | {comparison["sharedRegisteredFrames"]} | insufficient common frames | — |')
            continue
        center = comparison['cameraCenterResidualNormalizedByJointSegmentBaseline']
        orientation = comparison['cameraOrientationDifferenceDegrees']
        lines.append(f'| {comparison["originalSegment"]} | {comparison["sharedRegisteredFrames"]} | {center["median"]:.4f} / {center["p95"]:.4f} | {orientation["median"]:.3f}° / {orientation["p95"]:.3f}° |')
    lines += ['', 'These are cross-run diagnostics using the same images, not independent control or a causal calibration experiment.', '']
    if result.get('reviewWarning'):
        lines += [result['reviewWarning'], '']
    if resume_path.exists():
        lines += ['Execution history: the first outer command exited 143 during matching. Its log is preserved as `run-attempt-1.log`; the same feature/match database was resumed without parameter changes. Existing SIFT records and completed pair matches were skipped, and the resumed mapping exited successfully. See `resume-note.json` and the final `run.log`.', '']
    relative_folder = str(folder.resolve().relative_to(ROOT))
    reconstruction_command = shlex.join(['/data/miniconda3/envs/da3/bin/python', 'scripts/reconstruct-segments.py', '--worker', f'{relative_folder}/job.json'])
    audit_command = shlex.join(['/data/miniconda3/envs/da3/bin/python', 'scripts/audit-joint-reconstruction.py', '--joint', relative_folder,
                                '--compare', *[str(source.resolve().relative_to(ROOT)) for source in args.compare]])
    lines += ['Reproduce the reconstruction:', '', '```bash',
              'OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4 ' + reconstruction_command,
              audit_command, '```', '',
              'Preserve the existing output before rerunning; COLMAP databases and models contain the actual extraction/matching/BA evidence. `run.log`, `job.json`, `metrics.json`, `models/`, `sparse.ply`, `reliable.ply`, `cameras.json`, `quality-labels.npz` and `joint-audit.json` retain the full result and point-quality limits.']
    (folder / 'joint-audit.md').write_text('\n'.join(lines) + '\n')
    print(json.dumps({key: result[key] for key in ['registeredFrames', 'inputFrames', 'rawPoints', 'reliablePoints', 'sharedCamera', 'sourceFrameUnionExact']}, indent=2))


if __name__ == '__main__':
    main()
