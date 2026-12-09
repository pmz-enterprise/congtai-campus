#!/usr/bin/env python3
"""Conservatively link local COLMAP models through identical source frames.

No ICP, local image-id association, campus coordinates, or absolute scale.
Run with /data/miniconda3/envs/da3/bin/python. Rerun after more jobs finish.
"""
import argparse
from collections import defaultdict
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import time

os.environ['OMP_NUM_THREADS'] = '2'
os.environ['OPENBLAS_NUM_THREADS'] = '2'
import numpy as np
from scipy.spatial import cKDTree
import pycolmap

ROOT = Path(__file__).resolve().parents[1]
API_NOTE = ('pycolmap 4.1.1 isolated synthetic contract probe: same names with different local image IDs '
            'caused via_points IndexError, via_proj_centers None, via_reprojections a C++ ID assertion. '
            'This script does not call these functions; correspondences are explicit name/source-frame/2D-coordinate matches.')


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    temporary.replace(path)


def stats(values):
    values = np.asarray(values)
    return dict(median=float(np.median(values)), p95=float(np.percentile(values, 95)),
                maximum=float(np.max(values)), mean=float(np.mean(values)))


def scene_radius(xyz):
    return float(np.median(np.linalg.norm(xyz - np.median(xyz, axis=0), axis=1)))


def similarity(source, target):
    """Proper Umeyama similarity, target = scale * R @ source + translation."""
    source_mean, target_mean = source.mean(axis=0), target.mean(axis=0)
    x, y = source - source_mean, target - target_mean
    variance = float(np.sum(x * x) / len(x))
    if variance <= 1e-14:
        raise ValueError('Coincident source points')
    u, singular, vt = np.linalg.svd(y.T @ x / len(x))
    sign = np.ones(3)
    sign[-1] = np.linalg.det(u @ vt)
    rotation = (u * sign) @ vt
    scale = float(np.dot(singular, sign) / variance)
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError('Invalid/nonpositive scale')
    return scale, rotation, target_mean - scale * rotation @ source_mean


def transform(xyz, model):
    scale, rotation, translation = model
    return scale * (xyz @ rotation.T) + translation


def ransac(source, target, threshold, iterations, seed):
    rng = np.random.default_rng(seed)
    best = np.zeros(len(source), dtype=bool)
    best_median = float('inf')
    for _ in range(iterations):
        indices = rng.choice(len(source), 3, replace=False)
        x, y = source[indices], target[indices]
        if min(np.linalg.norm(np.cross(x[1] - x[0], x[2] - x[0])),
               np.linalg.norm(np.cross(y[1] - y[0], y[2] - y[0]))) < 1e-10:
            continue
        try:
            model = similarity(x, y)
        except (ValueError, np.linalg.LinAlgError):
            continue
        errors = np.linalg.norm(transform(source, model) - target, axis=1)
        inliers = errors <= threshold
        if inliers.sum() < 3:
            continue
        median = float(np.median(errors[inliers]))
        if inliers.sum() > best.sum() or (inliers.sum() == best.sum() and median < best_median):
            best, best_median = inliers, median
    if best.sum() < 3:
        return None, best, None
    for _ in range(4):
        model = similarity(source[best], target[best])
        errors = np.linalg.norm(transform(source, model) - target, axis=1)
        updated = errors <= threshold
        if updated.sum() < 3 or np.array_equal(best, updated):
            break
        best = updated
    return model, best, errors


@lru_cache(maxsize=2)
def load_model(folder_string, selected_id):
    folder = Path(folder_string)
    reconstruction = pycolmap.Reconstruction(folder / 'models' / str(selected_id))
    registered = {reconstruction.images[i].name: reconstruction.images[i] for i in reconstruction.reg_image_ids()}
    if len(registered) != reconstruction.num_reg_images():
        raise ValueError('Duplicate registered image names')
    keyframes = {frame['image']: frame for frame in json.loads((folder / 'keyframes.json').read_text())}
    return reconstruction, registered, keyframes


def file_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def observations(reconstruction, image):
    xy, point_ids = [], []
    for point in image.points2D:
        if not point.has_point3D():
            continue
        if point.point3D_id not in reconstruction.points3D:
            continue
        p3d = reconstruction.points3D[point.point3D_id]
        if p3d.track.length() < 3 or not np.isfinite(p3d.xyz).all():
            continue
        xy.append(point.xy)
        point_ids.append(int(point.point3D_id))
    return np.asarray(xy).reshape((-1, 2)), np.asarray(point_ids, dtype=np.int64)


def point_pairs(a, b, shared_names, pixel_tolerance, minimum_support):
    """Mutual nearest 2D coordinates, then repeated common-view 3D identity."""
    rec_a, images_a, _ = a
    rec_b, images_b, _ = b
    votes, distances = defaultdict(set), defaultdict(list)
    per_frame = []
    for name in shared_names:
        xy_a, ids_a = observations(rec_a, images_a[name])
        xy_b, ids_b = observations(rec_b, images_b[name])
        if not len(xy_a) or not len(xy_b):
            continue
        distance, nearest_b = cKDTree(xy_b).query(xy_a, distance_upper_bound=pixel_tolerance)
        _, nearest_a = cKDTree(xy_a).query(xy_b, distance_upper_bound=pixel_tolerance)
        good = np.flatnonzero(np.isfinite(distance))
        good = [index for index in good if nearest_a[nearest_b[index]] == index]
        for index in good:
            pair = int(ids_a[index]), int(ids_b[nearest_b[index]])
            votes[pair].add(name)
            distances[pair].append(float(distance[index]))
        per_frame.append(dict(image=name, mutuallyMatchedTriangulatedObservations=len(good)))
    candidates = [(pair, names) for pair, names in votes.items() if len(names) >= minimum_support]
    # Resolve any track splitting/conflict conservatively in both directions.
    source_candidates, target_candidates = defaultdict(list), defaultdict(list)
    for pair, names in candidates:
        score = (len(names), -float(np.median(distances[pair])))
        source_candidates[pair[0]].append((score, pair))
        target_candidates[pair[1]].append((score, pair))
    def unambiguous_best(groups):
        best = {}
        for pid, entries in groups.items():
            entries.sort(key=lambda entry: entry[0], reverse=True)
            if (len(entries) > 1 and entries[0][0][0] == entries[1][0][0]
                    and abs(entries[0][0][1] - entries[1][0][1]) < 1e-6):
                continue
            best[pid] = entries[0][1]
        return best
    best_source, best_target = unambiguous_best(source_candidates), unambiguous_best(target_candidates)
    chosen = [(pair, names) for pair, names in candidates
              if best_source.get(pair[0]) == pair and best_target.get(pair[1]) == pair]
    chosen.sort(key=lambda entry: (-len(entry[1]), entry[0]))
    xyz_a = np.asarray([rec_a.points3D[pair[0]].xyz for pair, names in chosen]).reshape((-1, 3))
    xyz_b = np.asarray([rec_b.points3D[pair[1]].xyz for pair, names in chosen]).reshape((-1, 3))
    return xyz_a, xyz_b, chosen, per_frame


def spread_singular_ratio(points):
    singular = np.linalg.svd(points - points.mean(axis=0), compute_uv=False)
    return (singular / max(1e-15, singular[0])).tolist()


def baseline(centers):
    return float(np.max(np.linalg.norm(centers[:, None] - centers[None, :], axis=2)))


def common_parallax(centers, points):
    # Farthest available shared-camera pair, independent of local image IDs.
    i, j = np.unravel_index(np.argmax(np.linalg.norm(centers[:, None] - centers[None, :], axis=2)),
                            (len(centers), len(centers)))
    v1, v2 = points - centers[i], points - centers[j]
    cosine = np.sum(v1 * v2, axis=1) / np.maximum(1e-15, np.linalg.norm(v1, axis=1) * np.linalg.norm(v2, axis=1))
    return np.degrees(np.arccos(np.clip(cosine, -1, 1)))


def supported_common_parallax(images, chosen, xyz, inlier_indices):
    """Use only cameras that actually observed each selected 3D pair."""
    result = []
    for index in inlier_indices:
        names = chosen[index][1]
        centers = np.asarray([images[name].projection_center() for name in names])
        result.append(float(common_parallax(centers, xyz[index:index + 1])[0]))
    return np.asarray(result)


def point_track_quality(reconstruction, point_id):
    point = reconstruction.points3D[point_id]
    centers = np.asarray([reconstruction.images[element.image_id].projection_center() for element in point.track.elements])
    first = centers[np.argmax(np.linalg.norm(centers - centers[0], axis=1))]
    last = centers[np.argmax(np.linalg.norm(centers - first, axis=1))]
    v1, v2 = point.xyz - first, point.xyz - last
    cosine = np.dot(v1, v2) / max(1e-15, np.linalg.norm(v1) * np.linalg.norm(v2))
    return dict(trackLength=point.track.length(), reprojectionErrorPixels=float(point.error),
                parallaxDegrees=math.degrees(math.acos(float(np.clip(cosine, -1, 1)))))


def prefilter_pairs(rec_a, rec_b, chosen, args):
    """A-priori per-point quality criteria; never inspect alignment residuals."""
    enabled = (args.min_point_parallax_degrees > 0 or args.min_point_track_length > 3
               or args.max_point_reprojection_error is not None)
    if not enabled:
        return np.ones(len(chosen), dtype=bool), dict(enabled=False)
    keep, reasons = [], defaultdict(int)
    for pair, shared_names in chosen:
        qualities = [point_track_quality(rec_a, pair[0]), point_track_quality(rec_b, pair[1])]
        failures = []
        if any(quality['trackLength'] < args.min_point_track_length for quality in qualities):
            failures.append('short_track')
        if any(quality['parallaxDegrees'] < args.min_point_parallax_degrees for quality in qualities):
            failures.append('weak_track_parallax')
        if args.max_point_reprojection_error is not None and any(
                not np.isfinite(quality['reprojectionErrorPixels']) or quality['reprojectionErrorPixels'] < 0
                or quality['reprojectionErrorPixels'] > args.max_point_reprojection_error for quality in qualities):
            failures.append('high_or_invalid_reprojection_error')
        keep.append(not failures)
        for failure in failures:
            reasons[failure] += 1
    keep = np.asarray(keep, dtype=bool)
    return keep, dict(enabled=True, appliedBeforeSim3=True, basedOnAlignmentResidual=False,
                      minimumTrackParallaxDegrees=args.min_point_parallax_degrees,
                      minimumTrackLength=args.min_point_track_length,
                      maximumPointReprojectionErrorPixels=args.max_point_reprojection_error,
                      rawPointPairs=len(chosen), retainedPointPairs=int(keep.sum()),
                      retainedFraction=float(keep.mean()), removalReasonCounts=dict(reasons),
                      qualification='Both models must independently pass. Counts can overlap. Raw points and long-tail residuals remain reported.')


def link_models(source, target, args):
    result = dict(source=source['segmentId'], target=target['segmentId'], status='unable_to_align',
                  transformConvention='X_target = scale * rotation @ X_source + translation',
                  sourceModel=source['selectedModel'], targetModel=target['selectedModel'],
                  absoluteScaleKnown=False, georeferenced=False)
    def reject(reason):
        result['reason'] = reason
        return result
    if source.get('sourceFile') != target.get('sourceFile') or source.get('videoId') != target.get('videoId'):
        return reject('different_source_video')
    a = load_model(source['folder'], source['selectedModel'])
    b = load_model(target['folder'], target['selectedModel'])
    rec_a, images_a, frames_a = a
    rec_b, images_b, frames_b = b
    shared = sorted(set(images_a) & set(images_b))
    result['sharedRegisteredFrames'] = shared
    result['sharedRegisteredFrameCount'] = len(shared)
    result['localImageIdAuditSample'] = [dict(image=name, sourceLocalImageId=int(images_a[name].image_id),
                                            targetLocalImageId=int(images_b[name].image_id)) for name in shared[:5]]
    if len(shared) < args.min_common_frames:
        return reject('no_or_insufficient_shared_registered_source_frames')
    crop_a, crop_b = source.get('cropNormalized', [0, 0, 1, 1]), target.get('cropNormalized', [0, 0, 1, 1])
    if crop_a != crop_b:
        return reject('incompatible_crop_geometry')
    for name in shared:
        fa, fb = frames_a.get(name), frames_b.get(name)
        if fa is None or fb is None or fa.get('sourceFrame') is None or fa.get('sourceFrame') != fb.get('sourceFrame'):
            return reject('same_name_does_not_prove_same_native_source_frame')
        ca = rec_a.cameras[images_a[name].camera_id]
        cb = rec_b.cameras[images_b[name].camera_id]
        if (ca.width, ca.height) != (cb.width, cb.height):
            return reject('incompatible_image_dimensions')
        pa, pb = Path(source['folder']) / 'images' / name, Path(target['folder']) / 'images' / name
        if not pa.exists() or not pb.exists() or file_hash(pa) != file_hash(pb):
            return reject('shared_frame_pixel_identity_not_verified')
    result['sharedFrameIdentity'] = 'same source file, frame name, native frame number, crop, dimensions and JPEG SHA256'
    xyz_a, xyz_b, chosen, frame_matches = point_pairs(a, b, shared, args.pixel_tolerance, args.min_common_observations)
    result.update(pointPairs=len(chosen), sharedObservationMatches=frame_matches,
                  minimumCommonObservationsPerPoint=args.min_common_observations)
    if len(chosen) < args.min_points:
        return reject('insufficient_multiview_supported_3d_pairs')
    raw_xyz_a, raw_xyz_b, raw_chosen = xyz_a, xyz_b, chosen
    # Keep a fixed normalization radius from all unfiltered correspondences.
    # Filtering cannot silently increase the tolerance by changing this gauge.
    radius = scene_radius(xyz_b)
    if radius <= 1e-10:
        return reject('coincident_or_nonfinite_target_points')
    keep, quality_filter = prefilter_pairs(rec_a, rec_b, chosen, args)
    result['pointQualityPrefilter'] = quality_filter
    if quality_filter['enabled']:
        xyz_a, xyz_b = xyz_a[keep], xyz_b[keep]
        chosen = [entry for entry, retained in zip(chosen, keep) if retained]
        result.update(rawPointPairs=len(raw_chosen), pointPairs=len(chosen))
        if len(chosen) < args.min_points:
            return reject('insufficient_points_after_a_priori_quality_filter')
    threshold = args.max_normalized_error * radius
    model, inliers, errors = ransac(xyz_a, xyz_b, threshold, args.ransac_iterations, args.seed)
    if model is None:
        return reject('ransac_similarity_not_found')
    scale, rotation, translation = model
    result.update(scale=scale, rotation=rotation.tolist(), translation=translation.tolist(),
                  inlierPointPairs=int(inliers.sum()), inlierFraction=float(inliers.mean()),
                  targetPointRadius=radius, ransacThresholdTargetUnits=threshold,
                  residualsTargetUnits=stats(errors[inliers]), residualsNormalizedByPointRadius=stats(errors[inliers] / radius),
                  rotationDeterminant=float(np.linalg.det(rotation)))
    raw_errors = np.linalg.norm(transform(raw_xyz_a, model) - raw_xyz_b, axis=1)
    result['unfilteredCorrespondenceValidation'] = dict(
        count=len(raw_chosen), inlierFractionAtUnchangedThreshold=float(np.mean(raw_errors <= threshold)),
        residualsNormalizedByOriginalPointRadius=stats(raw_errors / radius),
        note='Includes excluded weak/short/high-reprojection tracks; long-tail errors are not hidden by point quality filtering.')
    singular_a, singular_b = spread_singular_ratio(xyz_a[inliers]), spread_singular_ratio(xyz_b[inliers])
    centers_a = np.asarray([images_a[name].projection_center() for name in shared])
    centers_b = np.asarray([images_b[name].projection_center() for name in shared])
    camera_errors = np.linalg.norm(transform(centers_a, model) - centers_b, axis=1)
    baseline_a, baseline_b = baseline(centers_a), baseline(centers_b)
    orientation_errors = []
    for name in shared:
        # A world-frame rotation maps C2W by R, and W2C by R.T.
        rotation_a = images_a[name].cam_from_world().rotation.matrix()
        rotation_b = images_b[name].cam_from_world().rotation.matrix()
        delta = rotation_b @ rotation @ rotation_a.T
        orientation_errors.append(math.degrees(math.acos(float(np.clip((np.trace(delta) - 1) / 2, -1, 1)))))
    inlier_indices = np.flatnonzero(inliers)
    parallax_a = supported_common_parallax(images_a, chosen, xyz_a, inlier_indices)
    parallax_b = supported_common_parallax(images_b, chosen, xyz_b, inlier_indices)
    pair_dist_a = np.linalg.norm(centers_a[:, None] - centers_a[None, :], axis=2)
    pair_dist_b = np.linalg.norm(centers_b[:, None] - centers_b[None, :], axis=2)
    good_pairs = (pair_dist_a > baseline_a * .25) & (pair_dist_b > baseline_b * .25) & (pair_dist_a > 1e-10)
    scale_ratios = pair_dist_b[good_pairs] / pair_dist_a[good_pairs]
    camera_scale = float(np.median(scale_ratios)) if len(scale_ratios) else None
    relative_scale_error = abs(scale / camera_scale - 1) if camera_scale and camera_scale > 0 else None
    degenerate = []
    if min(singular_a[1], singular_b[1]) < .01:
        degenerate.append('matched_points_nearly_collinear')
    if min(singular_a[2], singular_b[2]) < .0001:
        degenerate.append('matched_points_effectively_planar')
    if min(float(np.median(parallax_a)), float(np.median(parallax_b))) < args.min_shared_parallax:
        degenerate.append('insufficient_shared_view_parallax')
    if baseline_b < radius * .005 or baseline_a < scene_radius(xyz_a[inliers]) * .005:
        degenerate.append('shared_camera_baseline_too_small')
    result.update(degeneracy=dict(reasons=degenerate, sourcePointSingularValueRatios=singular_a,
                                 targetPointSingularValueRatios=singular_b,
                                 sourceSharedParallaxDegrees=stats(parallax_a), targetSharedParallaxDegrees=stats(parallax_b)),
                  sourceCameraBaseline=baseline_a, targetCameraBaseline=baseline_b,
                  cameraCenterResidualTargetUnits=stats(camera_errors),
                  cameraCenterResidualNormalizedByBaseline=stats(camera_errors / max(baseline_b, 1e-15)),
                  cameraOrientationErrorDegrees=stats(orientation_errors), cameraDerivedScaleMedian=camera_scale,
                  cameraScaleVsPointScaleRelativeError=relative_scale_error)
    # Stable held-out validation: fit 75% of the consensus and score the rest.
    consensus_indices = np.flatnonzero(inliers)
    held_out = consensus_indices[np.arange(len(consensus_indices)) % 4 == 0]
    training = consensus_indices[np.arange(len(consensus_indices)) % 4 != 0]
    held_out_error = None
    if len(training) >= 6 and len(held_out) >= 6:
        validation_model = similarity(xyz_a[training], xyz_b[training])
        held_out_error = stats(np.linalg.norm(transform(xyz_a[held_out], validation_model) - xyz_b[held_out], axis=1) / radius)
    result['heldOutPointResidualNormalizedByRadius'] = held_out_error
    failures = []
    if degenerate:
        failures.extend(degenerate)
    if inliers.sum() < args.min_points or inliers.mean() < args.min_inlier_fraction:
        failures.append('insufficient_3d_consensus')
    if result['residualsNormalizedByPointRadius']['median'] > args.max_normalized_error / 2:
        failures.append('3d_residual_too_large')
    if result['cameraCenterResidualNormalizedByBaseline']['median'] > .10 or result['cameraCenterResidualNormalizedByBaseline']['p95'] > .25:
        failures.append('independent_camera_centers_disagree')
    if result['cameraOrientationErrorDegrees']['median'] > 2 or result['cameraOrientationErrorDegrees']['p95'] > 5:
        failures.append('independent_camera_orientations_disagree')
    if relative_scale_error is None or relative_scale_error > .10:
        failures.append('independent_camera_baseline_scale_disagrees')
    if held_out_error is None or held_out_error['p95'] > args.max_normalized_error * 1.5:
        failures.append('held_out_3d_validation_failed')
    if source.get('quality') != 'locally_usable' or target.get('quality') != 'locally_usable':
        failures.append('local_model_quality_requires_review')
    result['validationFailures'] = failures
    result['reviewCandidate'] = bool(failures == ['insufficient_3d_consensus'] and inliers.sum() >= 100
                                    and inliers.mean() >= .5)
    if result['reviewCandidate']:
        result['reviewNote'] = 'Independent camera checks and nondegeneracy passed, but strict full 3D consensus did not. Review only; not accepted for automatic merging.'
    if failures:
        result.update(status='rejected', reason='; '.join(failures))
    else:
        result.update(status='accepted_local_link', reason='Identical source views, multiview-supported 3D consensus and independent common-camera tests passed.')
        if quality_filter['enabled']:
            result['acceptanceScope'] = 'Local transform supported by a-priori reliable point subset; raw long-tail geometry is not certified or repaired.'
    result['inlierCorrespondenceSample'] = [dict(sourcePointId=chosen[index][0][0], targetPointId=chosen[index][0][1],
                                                commonImages=sorted(chosen[index][1])) for index in consensus_indices[:20]]
    return result


def self_test():
    """Outlier robustness and collinearity checks; explicitly synthetic data."""
    from scipy.spatial.transform import Rotation
    rng = np.random.default_rng(77)
    source = rng.normal(size=(250, 3))
    rotation = Rotation.from_euler('xyz', [25, -12, 7], degrees=True).as_matrix()
    expected = (2.3, rotation, np.asarray([4., -3., 1.]))
    target = transform(source, expected) + rng.normal(scale=.0003, size=source.shape)
    target[:50] = rng.normal(size=(50, 3)) * 8
    model, inliers, _ = ransac(source, target, .01, 500, 12)
    assert model is not None and inliers.sum() == 200
    assert abs(model[0] - 2.3) < .0002
    assert np.linalg.norm(model[1] - rotation) < .001
    assert np.linalg.norm(model[2] - expected[2]) < .001
    line = np.column_stack([np.arange(10), np.zeros(10), np.zeros(10)])
    assert spread_singular_ratio(line)[1] == 0
    print(json.dumps(dict(testType='synthetic_algorithm_test_not_campus_data', points=250, injectedOutliers=50,
                          recoveredInliers=int(inliers.sum()), scale=model[0], collinearDegeneracyDetected=True)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=ROOT / 'artifacts/local-sfm-v1')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--only', nargs='*', help='Restrict to listed segment IDs, e.g. immersive-004 immersive-005')
    parser.add_argument('--min-common-frames', type=int, default=4)
    parser.add_argument('--min-common-observations', type=int, default=3)
    parser.add_argument('--pixel-tolerance', type=float, default=.25)
    parser.add_argument('--min-points', type=int, default=30)
    parser.add_argument('--min-inlier-fraction', type=float, default=.80)
    parser.add_argument('--max-normalized-error', type=float, default=.015)
    parser.add_argument('--min-shared-parallax', type=float, default=1.0)
    parser.add_argument('--min-point-parallax-degrees', type=float, default=0,
                        help='A-priori triangulation quality in both models; 0 preserves original unfiltered behavior.')
    parser.add_argument('--min-point-track-length', type=int, default=3)
    parser.add_argument('--max-point-reprojection-error', type=float, default=None,
                        help='A-priori mean point reprojection error in both models; omit to preserve raw behavior.')
    parser.add_argument('--ransac-iterations', type=int, default=1500)
    parser.add_argument('--seed', type=int, default=4281)
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    start = time.monotonic()
    output = args.output or args.input / 'alignment'
    valid, excluded = [], []
    for path in sorted(args.input.glob('*/metrics.json')):
        metric = json.loads(path.read_text())
        segment_id = metric.get('segmentId', path.parent.name)
        if args.only and segment_id not in args.only:
            continue
        if metric.get('status') != 'reconstructed' or metric.get('selectedModel') is None or metric.get('points3D', 0) < 100 or metric.get('registeredImages', 0) < 6:
            excluded.append(dict(segmentId=segment_id, status=metric.get('status'), reason=metric.get('reason')))
            continue
        if not all((path.parent / name).exists() for name in ('keyframes.json', 'cameras.json', 'models')):
            excluded.append(dict(segmentId=segment_id, status='incomplete_model_outputs'))
            continue
        metric.update(folder=str(path.parent.resolve()))
        valid.append(metric)
    candidates = set()
    groups = defaultdict(list)
    for metric in valid:
        groups[(metric.get('videoId'), metric.get('sourceFile'))].append(metric)
    lookup = {metric['segmentId']: metric for metric in valid}
    for group in groups.values():
        group.sort(key=lambda metric: metric['rangeSeconds'][0])
        for index, source in enumerate(group):
            if index + 1 < len(group):
                candidates.add((source['segmentId'], group[index + 1]['segmentId']))
            for target in group[index + 1:]:
                if target['rangeSeconds'][0] < source['rangeSeconds'][1]:
                    candidates.add((source['segmentId'], target['segmentId']))
    links = []
    for source_id, target_id in sorted(candidates):
        try:
            link = link_models(lookup[source_id], lookup[target_id], args)
        except Exception as error:
            link = dict(source=source_id, target=target_id, status='alignment_error', reason=str(error))
        links.append(link)
        print(source_id, '->', target_id, link['status'], link.get('reason'), flush=True)
    thresholds = {key: value for key, value in vars(args).items() if key not in ('input', 'output', 'only', 'self_test')}
    report = dict(method='same native frames + mutual 2D coordinate matches + multiview 3D votes + robust proper Sim3 + independent common-camera validation',
                  apiContract=API_NOTE, links=links, excludedModels=excluded,
                  validModelCount=len(valid), candidateLinkCount=len(links),
                  acceptedLinkCount=sum(link['status'] == 'accepted_local_link' for link in links),
                  absoluteScaleKnown=False, campusCoordinatesInferred=False,
                  thresholds=thresholds, elapsedSeconds=time.monotonic() - start,
                  note='Snapshot only; jobs still running are excluded. Rerun as new valid models finish. No cloud merge or global campus transform is performed.')
    dump(output / 'links.json', report)
    rows = ['# Local reconstruction links', '', API_NOTE, '',
            'Only identical registered source frames are used. No local image-ID association, ICP, absolute scale, or campus coordinate inference.', '',
            '| Source | Target | Result | Common frames | 3D consensus | Reason |', '| --- | --- | --- | --- | --- | --- |']
    for link in links:
        rows.append(f"| {link['source']} | {link['target']} | {link['status']} | {link.get('sharedRegisteredFrameCount', 0)} | {link.get('inlierPointPairs', 0)}/{link.get('pointPairs', 0)} | {link.get('reason', '')} |")
    rows.extend(['', f"Accepted {report['acceptedLinkCount']} of {len(links)} candidate links. Excluded {len(excluded)} unfinished/invalid models.", '',
                 'Accepted links apply only to the indicated local models. Their gauges remain arbitrary. Rejected and absent links must not be filled by visual proximity.', ''])
    (output / 'report.md').write_text('\n'.join(rows))
    print('Saved', output / 'links.json', flush=True)


if __name__ == '__main__':
    main()
