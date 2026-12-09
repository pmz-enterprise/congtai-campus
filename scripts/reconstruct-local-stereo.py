#!/usr/bin/env python3
"""Optional CPU stereo densification of an already validated local SfM model.

This is calibrated multi-view geometry: rectification, bidirectional SGBM and
independent depth-map consistency. It does not infer hidden walls, fill gardens
or turn sparse observations into invented solid campus buildings.
"""
import argparse
import json
import math
import os
from pathlib import Path
import time

os.environ.setdefault('OMP_NUM_THREADS', '4')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '4')
import cv2
import numpy as np
import pycolmap

ROOT = Path(__file__).resolve().parents[1]
cv2.setNumThreads(4)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def camera_info(rec, image):
    camera = rec.cameras[image.camera_id]
    p = camera.params
    if camera.model_name == 'SIMPLE_RADIAL':
        focal, cx, cy, radial = p
        intrinsic = np.array([[focal, 0, cx], [0, focal, cy], [0, 0, 1.]])
        distortion = np.array([radial, 0., 0., 0., 0.])
    elif camera.model_name == 'SIMPLE_PINHOLE':
        focal, cx, cy = p
        intrinsic = np.array([[focal, 0, cx], [0, focal, cy], [0, 0, 1.]])
        distortion = np.zeros(5)
    elif camera.model_name == 'PINHOLE':
        fx, fy, cx, cy = p
        intrinsic = np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1.]])
        distortion = np.zeros(5)
    else:
        raise ValueError(f'Unsupported explicit distortion conversion: {camera.model_name}')
    pose = image.cam_from_world().matrix()
    points = {int(p.point3D_id) for p in image.points2D if p.has_point3D()}
    return {'id': image.image_id, 'name': image.name, 'K': intrinsic, 'dist': distortion,
            'R': pose[:, :3], 't': pose[:, 3], 'center': image.projection_center(),
            'size': (camera.width, camera.height), 'points': points}


def ply(path, xyz, rgb):
    header = ('ply\nformat binary_little_endian 1.0\n'
              f'element vertex {len(xyz)}\nproperty float x\nproperty float y\nproperty float z\n'
              'property uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n')
    data = np.empty(len(xyz), dtype=[('xyz', '<f4', (3,)), ('rgb', 'u1', (3,))])
    data['xyz'], data['rgb'] = xyz, rgb
    with path.open('wb') as stream:
        stream.write(header.encode('ascii')); data.tofile(stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('segment', type=Path)
    parser.add_argument('--output', type=Path, help='Separate experiment directory; preserve prior stereo results')
    parser.add_argument('--max-pairs', type=int, default=12)
    parser.add_argument('--width', type=int, default=960)
    parser.add_argument('--disparities', type=int, default=192)
    parser.add_argument('--minimum-checks', type=int, default=2, help='Other independent stereo maps agreeing on depth; 2 implies at least 3 source cameras')
    args = parser.parse_args()
    started = time.monotonic()
    folder = args.segment.resolve()
    out = args.output.resolve() if args.output else folder / 'stereo'
    out.mkdir(exist_ok=True, parents=True)
    metric = json.loads((folder / 'metrics.json').read_text())
    if metric['status'] != 'reconstructed' or metric.get('registrationFraction', 0) < .7:
        raise ValueError('Require a multi-view local SfM component with >=70% camera coverage before densification')
    rec = pycolmap.Reconstruction(folder / 'models' / str(metric['selectedModel']))
    keyframes = {f['image']: f for f in json.loads((folder / 'keyframes.json').read_text())}
    cams = sorted([camera_info(rec, rec.images[i]) for i in rec.reg_image_ids()], key=lambda c: keyframes[c['name']]['seconds'])
    candidate_pairs = []
    for i, left in enumerate(cams):
        choices = []
        for j in range(i + 2, min(i + 21, len(cams))):
            right = cams[j]
            common = list(left['points'] & right['points'])
            if len(common) < 180:
                continue
            xyz = np.asarray([rec.points3D[p].xyz for p in common])
            a, b = left['center'] - xyz, right['center'] - xyz
            cosine = np.sum(a * b, axis=1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1))
            angle = float(np.median(np.degrees(np.arccos(np.clip(cosine, -1, 1)))))
            relative = right['R'] @ left['R'].T
            rotation = math.degrees(math.acos(float(np.clip((np.trace(relative) - 1) / 2, -1, 1))))
            if not 2.5 <= angle <= 12 or rotation > 22:
                continue
            choices.append((len(common) * math.exp(-abs(angle - 5) / 7), j, len(common), angle, rotation))
        if choices:
            _, j, shared, angle, rotation = max(choices)
            candidate_pairs.append((i, j, shared, angle, rotation))
    # Distribute source cameras through the trajectory; a dozen copies of a
    # single easy stereo pair cannot verify the rest of a segment.
    if len(candidate_pairs) > args.max_pairs:
        candidate_pairs = [candidate_pairs[i] for i in np.linspace(0, len(candidate_pairs) - 1, args.max_pairs).round().astype(int)]
    pair_records, maps = [], []
    ndisp = int(math.ceil(args.disparities / 16) * 16)
    for index, (i, j, shared, angle, rotation) in enumerate(candidate_pairs):
        left, right = cams[i], cams[j]
        record = {'left': left['name'], 'right': right['name'], 'sharedSparsePoints': shared,
                  'medianSparseRayAngleDegrees': angle, 'relativeRotationDegrees': rotation}
        try:
            factor = min(1., args.width / left['size'][0])
            size = tuple(round(v * factor) for v in left['size'])
            k1, k2 = left['K'].copy(), right['K'].copy()
            k1[:2] *= factor; k2[:2] *= factor
            relative_r = right['R'] @ left['R'].T
            relative_t = right['t'] - relative_r @ left['t']
            r1, r2, p1, p2, q, roi1, roi2 = cv2.stereoRectify(k1, left['dist'], k2, right['dist'], size,
                                                           relative_r, relative_t, flags=cv2.CALIB_ZERO_DISPARITY, alpha=0)
            vertical = abs(p2[1, 3]) > abs(p2[0, 3])
            record['epipolarAxis'] = 'vertical' if vertical else 'horizontal'
            left_image = cv2.resize(cv2.imread(str(folder / 'images' / left['name'])), size, interpolation=cv2.INTER_AREA)
            right_image = cv2.resize(cv2.imread(str(folder / 'images' / right['name'])), size, interpolation=cv2.INTER_AREA)
            lm1, lm2 = cv2.initUndistortRectifyMap(k1, left['dist'], r1, p1, size, cv2.CV_32FC1)
            rm1, rm2 = cv2.initUndistortRectifyMap(k2, right['dist'], r2, p2, size, cv2.CV_32FC1)
            im1, im2 = cv2.remap(left_image, lm1, lm2, cv2.INTER_LINEAR), cv2.remap(right_image, rm1, rm2, cv2.INTER_LINEAR)
            # If rectification puts the second camera on the opposite side,
            # allow negative disparity instead of negating depth afterwards.
            minimum = 0 if p2[1 if vertical else 0, 3] < 0 else -ndisp
            stereo = cv2.StereoSGBM_create(minDisparity=minimum, numDisparities=ndisp, blockSize=5,
                         P1=8 * 25, P2=32 * 25, disp12MaxDiff=1, preFilterCap=31,
                         uniquenessRatio=12, speckleWindowSize=100, speckleRange=2, mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY)
            gray1, gray2 = cv2.cvtColor(im1, cv2.COLOR_BGR2GRAY), cv2.cvtColor(im2, cv2.COLOR_BGR2GRAY)
            # A vertical epipolar line becomes horizontal after transposition.
            # Restore the disparity raster before using OpenCV's original Q;
            # this preserves its original (u,v) projection convention.
            match1 = np.ascontiguousarray(gray1.T) if vertical else gray1
            match2 = np.ascontiguousarray(gray2.T) if vertical else gray2
            disparity = stereo.compute(match1, match2).astype(np.float32) / 16.
            reverse_stereo = cv2.StereoSGBM_create(minDisparity=-minimum - ndisp, numDisparities=ndisp, blockSize=5,
                         P1=8 * 25, P2=32 * 25, disp12MaxDiff=1, preFilterCap=31,
                         uniquenessRatio=12, speckleWindowSize=100, speckleRange=2, mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY)
            reverse = reverse_stereo.compute(match2, match1).astype(np.float32) / 16.
            if vertical:
                disparity, reverse = disparity.T.copy(), reverse.T.copy()
            yy, xx = np.mgrid[:size[1], :size[0]]
            right_x = xx if vertical else np.rint(xx - disparity).astype(int)
            right_y = np.rint(yy - disparity).astype(int) if vertical else yy
            within = (right_x >= 0) & (right_x < size[0]) & (right_y >= 0) & (right_y < size[1])
            sample_x, sample_y = np.clip(right_x, 0, size[0] - 1), np.clip(right_y, 0, size[1] - 1)
            sampled = reverse[sample_y, sample_x]
            valid = within & (np.abs(disparity + sampled) <= 1.) & (disparity > minimum) & (np.abs(disparity) > 1)
            texture = cv2.boxFilter(gray1.astype(np.float32) ** 2, -1, (9, 9)) - cv2.boxFilter(gray1.astype(np.float32), -1, (9, 9)) ** 2
            valid &= texture > 20
            valid &= (lm1 >= 2) & (lm1 < size[0] - 2) & (lm2 >= 2) & (lm2 < size[1] - 2)
            # Apply only the inspected feature masks, not a generic road mask.
            mask_path = folder / 'masks' / (left['name'] + '.png')
            if mask_path.exists():
                mask = cv2.resize(cv2.imread(str(mask_path), 0), size, interpolation=cv2.INTER_NEAREST)
                valid &= cv2.remap(mask, lm1, lm2, cv2.INTER_NEAREST) > 0
            right_mask_path = folder / 'masks' / (right['name'] + '.png')
            if right_mask_path.exists():
                right_mask = cv2.resize(cv2.imread(str(right_mask_path), 0), size, interpolation=cv2.INTER_NEAREST)
                rectified_mask = cv2.remap(right_mask, rm1, rm2, cv2.INTER_NEAREST)
                valid &= rectified_mask[sample_y, sample_x] > 0
            xyz_rect = cv2.reprojectImageTo3D(disparity, q)
            valid &= np.isfinite(xyz_rect).all(axis=2) & (xyz_rect[:, :, 2] > 0)
            # Keep depths consistent with the existing sparse observations.
            common_xyz = np.asarray([rec.points3D[p].xyz for p in left['points'] & right['points']])
            sparse_rect = (r1 @ (left['R'] @ common_xyz.T + left['t'][:, None])).T
            max_depth = np.percentile(sparse_rect[:, 2][sparse_rect[:, 2] > 0], 95) * 1.5
            valid &= xyz_rect[:, :, 2] < max_depth
            depth = np.where(valid, xyz_rect[:, :, 2], 0).astype(np.float32)
            # Use every other pixel before cross-view validation, no synthetic
            # triangulation between neighboring pixels.
            valid[1::2, :] = False; valid[:, 1::2] = False
            xyz = xyz_rect[valid].astype(np.float64)
            world = (left['R'].T @ (r1.T @ xyz.T - left['t'][:, None])).T
            colors = cv2.cvtColor(im1, cv2.COLOR_BGR2RGB)[valid]
            uv = np.column_stack((xx[valid], yy[valid]))
            map_path = out / f'pair-{index:02d}.npz'
            np.savez_compressed(map_path, depth=depth, world=world, rgb=colors, uv=uv, R=r1 @ left['R'], t=r1 @ left['t'], K=p1[:, :3])
            maps.append({'depth': depth, 'world': world, 'rgb': colors, 'uv': uv, 'R': r1 @ left['R'], 't': r1 @ left['t'], 'K': p1[:, :3], 'source': left['name'], 'mapPath': map_path})
            record.update(status='stereo_depth', candidatePoints=len(world), size=list(size), depthMap=map_path.name)
            cv2.imwrite(str(out / f'pair-{index:02d}-left.jpg'), im1, [cv2.IMWRITE_JPEG_QUALITY, 87])
        except Exception as error:
            record.update(status='error', reason=str(error))
        pair_records.append(record)
        print(f"pair {index + 1}/{len(candidate_pairs)}: {record['status']} ({record.get('candidatePoints', 0)})", flush=True)
    accepted_xyz, accepted_rgb = [], []
    for source in maps:
        world = source['world']
        agreement = np.zeros(len(world), np.uint8)
        for target in maps:
            if target['source'] == source['source']:
                continue
            camera_xyz = (target['R'] @ world.T + target['t'][:, None]).T
            projection = (target['K'] @ camera_xyz.T).T
            xy = np.rint(projection[:, :2] / np.maximum(projection[:, 2:3], 1e-8)).astype(int)
            height, width = target['depth'].shape
            inside = (camera_xyz[:, 2] > 0) & (xy[:, 0] >= 0) & (xy[:, 0] < width) & (xy[:, 1] >= 0) & (xy[:, 1] < height)
            expected = np.zeros(len(world), np.float32)
            expected[inside] = target['depth'][xy[inside, 1], xy[inside, 0]]
            agreement += inside & (expected > 0) & (np.abs(expected - camera_xyz[:, 2]) < .035 * camera_xyz[:, 2])
        good = agreement >= args.minimum_checks
        accepted_xyz.append(world[good]); accepted_rgb.append(source['rgb'][good])
        consistent_depth = np.zeros_like(source['depth'])
        good_uv = source['uv'][good]
        consistent_depth[good_uv[:, 1], good_uv[:, 0]] = source['depth'][good_uv[:, 1], good_uv[:, 0]]
        np.savez_compressed(source['mapPath'].with_name(source['mapPath'].stem + '-consistent.npz'),
                            depth=consistent_depth, R=source['R'], t=source['t'], K=source['K'], agreement=agreement,
                            source=source['source'])
    xyz = np.concatenate(accepted_xyz) if accepted_xyz else np.empty((0, 3))
    rgb = np.concatenate(accepted_rgb) if accepted_rgb else np.empty((0, 3), np.uint8)
    if len(xyz):
        ply(out / 'dense-consistent.ply', xyz, rgb)
    result = {'segmentId': folder.name, 'method': 'Calibrated rectified CPU SGBM, bidirectional disparity consistency and independent depth-map cross-checks',
              'implementationVersion': 2, 'supportsVerticalEpipolarLines': True,
              'settings': {'maximumPairs': args.max_pairs, 'maximumWidth': args.width, 'disparityRange': ndisp},
              'status': 'dense_observations' if len(xyz) else 'no_consistent_dense_points', 'pairs': pair_records,
              'minimumIndependentDepthChecks': args.minimum_checks, 'depthRelativeTolerance': .035,
              'consistentPoints': len(xyz), 'elapsedSeconds': time.monotonic() - started,
              'coordinateSystem': metric['coordinateSystem'], 'absoluteScaleKnown': False,
              'limitations': 'Observed textured surfaces only; no watertight mesh, no hidden geometry, no global campus alignment or absolute scale.'}
    write(out / 'metrics.json', result)
    print(json.dumps({k: v for k, v in result.items() if k != 'pairs'}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
