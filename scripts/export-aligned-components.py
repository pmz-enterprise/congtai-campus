#!/usr/bin/env python3
"""Export only audited Sim3-linked clips into separate local components.

Transforms come exclusively from accepted shared-source-frame links. Raw points
keep source and quality labels; the default reliable cloud has an independent
track/parallax/reprojection filter. No ICP, fusion, campus coordinates or meters.
Run using /data/miniconda3/envs/da3/bin/python.
"""
import argparse
from collections import defaultdict, deque
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import time

os.environ['OMP_NUM_THREADS'] = '2'
os.environ['OPENBLAS_NUM_THREADS'] = '2'
import numpy as np
import pycolmap

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('local_alignment', ROOT / 'scripts/align-local-reconstructions.py')
ALIGNMENT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ALIGNMENT)


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    temp.replace(path)


def identity():
    return 1., np.eye(3), np.zeros(3)


def inverse(t):
    s, r, p = t
    return 1 / s, r.T, -(r.T @ p) / s


def compose(a, b):
    """a(b(X))."""
    sa, ra, ta = a
    sb, rb, tb = b
    return sa * sb, ra @ rb, sa * ra @ tb + ta


def as_json(t):
    return dict(scale=float(t[0]), rotation=t[1].tolist(), translation=t[2].tolist())


def apply(xyz, t):
    return t[0] * (xyz @ t[1].T) + t[2]


def write_ply(path, xyz, rgb, source, quality, error, length, angle, ids):
    dtype = [('x', '<f4'), ('y', '<f4'), ('z', '<f4'),
             ('red', 'u1'), ('green', 'u1'), ('blue', 'u1'),
             ('source_index', '<u2'), ('quality_code', 'u1'),
             ('reprojection_error', '<f4'), ('track_length', '<u2'),
             ('parallax_degrees', '<f4'), ('source_point_id', '<u4')]
    rows = np.empty(len(xyz), dtype=dtype)
    for index, axis in enumerate('xyz'):
        rows[axis] = xyz[:, index]
    for index, channel in enumerate(['red', 'green', 'blue']):
        rows[channel] = rgb[:, index]
    for name, values in [('source_index', source), ('quality_code', quality),
                         ('reprojection_error', error), ('track_length', length),
                         ('parallax_degrees', angle), ('source_point_id', ids)]:
        rows[name] = values
    header = ('ply\nformat binary_little_endian 1.0\n'
              'comment local arbitrary scale; not georeferenced; no point fusion\n'
              f'element vertex {len(rows)}\n'
              'property float x\nproperty float y\nproperty float z\n'
              'property uchar red\nproperty uchar green\nproperty uchar blue\n'
              'property ushort source_index\nproperty uchar quality_code\n'
              'property float reprojection_error\nproperty ushort track_length\n'
              'property float parallax_degrees\nproperty uint source_point_id\nend_header\n')
    with path.open('wb') as stream:
        stream.write(header.encode('ascii'))
        rows.tofile(stream)


def bounds(xyz):
    return dict(minimum=xyz.min(axis=0).tolist(), maximum=xyz.max(axis=0).tolist(),
                percentile01=np.percentile(xyz, 1, axis=0).tolist(),
                percentile99=np.percentile(xyz, 99, axis=0).tolist())


def self_test():
    angle = .7
    r = np.array([[np.cos(angle), 0, np.sin(angle)], [0, 1, 0], [-np.sin(angle), 0, np.cos(angle)]])
    t = (2.3, r, np.array([1., 3., -2.]))
    x = np.array([[1., 2., 3.], [-4., 2., 1.]])
    assert np.allclose(apply(apply(x, t), inverse(t)), x)
    a = compose(t, inverse(t))
    assert np.allclose(apply(x, a), x)
    # Camera convention must preserve normalized image projection under Sim3.
    c, rw = np.array([.2, -.3, 4.]), np.eye(3)
    ct = apply(c[None], t)[0]
    rt = rw @ t[1].T
    old = (rw @ (x - c).T).T
    new = (rt @ (apply(x, t) - ct).T).T
    assert np.allclose(new[:, :2] / new[:, 2:], old[:, :2] / old[:, 2:])
    print('Synthetic transform inversion/composition and camera projection checks passed.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, default=ROOT / 'artifacts/local-sfm-v1')
    p.add_argument('--links', type=Path, default=ROOT / 'artifacts/local-sfm-v1/alignment-quality-filtered/links.json')
    p.add_argument('--output', type=Path, default=ROOT / 'artifacts/local-sfm-v1/aligned-components')
    p.add_argument('--self-test', action='store_true')
    args = p.parse_args()
    if args.self_test:
        self_test()
        return
    started = time.monotonic()
    link_data = json.loads(args.links.read_text())
    links = [link for link in link_data['links'] if link['status'] == 'accepted_local_link']
    adjacency = defaultdict(list)
    for link in links:
        if not link.get('pointQualityPrefilter', {}).get('enabled'):
            raise ValueError('Expected explicitly quality-filtered accepted link')
        t = (link['scale'], np.asarray(link['rotation']), np.asarray(link['translation']))
        adjacency[link['source']].append((link['target'], t, link))
        adjacency[link['target']].append((link['source'], inverse(t), link))
    args.output.mkdir(parents=True, exist_ok=True)
    # Snapshot the exact acceptance evidence, including excluded-point long tails.
    dump(args.output / 'accepted-links.json', {'source': str(args.links), 'links': links})
    seen, components = set(), []
    for anchor in sorted(adjacency):
        if anchor in seen:
            continue
        transforms, queue, closure = {anchor: identity()}, deque([anchor]), []
        while queue:
            node = queue.popleft()
            seen.add(node)
            for neighbor, node_to_neighbor, link in adjacency[node]:
                neighbor_to_anchor = compose(transforms[node], inverse(node_to_neighbor))
                if neighbor in transforms:
                    relative = compose(inverse(transforms[neighbor]), neighbor_to_anchor)
                    closure.append({'source': node, 'target': neighbor, 'scaleError': abs(relative[0] - 1),
                                    'rotationMatrixError': float(np.linalg.norm(relative[1] - np.eye(3))),
                                    'translationErrorLocalUnits': float(np.linalg.norm(relative[2]))})
                    if (abs(relative[0] - 1) > .01 or np.linalg.norm(relative[1] - np.eye(3)) > .02
                            or np.linalg.norm(relative[2]) > .05):
                        raise ValueError(f'Inconsistent graph cycle: {node} / {neighbor}; no export')
                    continue
                transforms[neighbor] = neighbor_to_anchor
                queue.append(neighbor)
        component_id = f'component-{len(components) + 1:02d}'
        folder = args.output / component_id
        folder.mkdir(parents=True, exist_ok=True)
        members, cameras, arrays = [], [], []
        for source_index, model_id in enumerate(sorted(transforms)):
            source = args.input / model_id
            metrics = json.loads((source / 'metrics.json').read_text())
            rec = pycolmap.Reconstruction(source / 'models' / str(metrics['selectedModel']))
            t = transforms[model_id]
            point_ids = np.asarray(list(rec.points3D), dtype=np.uint64)
            points = [rec.points3D[int(pid)] for pid in point_ids]
            xyz = apply(np.asarray([point.xyz for point in points]), t)
            if not np.isfinite(xyz).all():
                raise ValueError(f'Nonfinite transformed points in {model_id}')
            rgb = np.asarray([point.color for point in points], dtype=np.uint8)
            quality = [ALIGNMENT.point_track_quality(rec, int(pid)) for pid in point_ids]
            error = np.asarray([q['reprojectionErrorPixels'] for q in quality])
            length = np.asarray([q['trackLength'] for q in quality], dtype=np.uint16)
            angle = np.asarray([q['parallaxDegrees'] for q in quality])
            good = (np.isfinite(error) & (error >= 0) & (error <= 1) & (length >= 4) & (angle >= 5))
            labels = np.full(len(xyz), source_index, dtype=np.uint16)
            codes = good.astype(np.uint8)
            arrays.append((xyz, rgb, labels, codes, error, length, angle, point_ids))
            write_ply(folder / f'{model_id}-all.ply', xyz, rgb, labels, codes, error, length, angle, point_ids)
            write_ply(folder / f'{model_id}-reliable.ply', xyz[good], rgb[good], labels[good], codes[good],
                      error[good], length[good], angle[good], point_ids[good])
            source_cameras = json.loads((source / 'cameras.json').read_text())
            for camera in source_cameras:
                center = apply(np.asarray(camera['center'])[None], t)[0]
                rotation = np.asarray(camera['worldToCamera'])[:, :3] @ t[1].T
                w2c = np.column_stack([rotation, -rotation @ center])
                cameras.append({**camera, 'center': center.tolist(), 'worldToCamera': w2c.tolist(),
                                'sourceModel': model_id, 'sourceIndex': source_index,
                                'sourceQuality': metrics.get('quality'),
                                'originalWorldToCamera': camera['worldToCamera'], 'originalCenter': camera['center']})
            members.append({'id': model_id, 'sourceIndex': source_index, 'sourceFolder': str(source),
                            'selectedModel': metrics['selectedModel'], 'sourceQuality': metrics.get('quality'),
                            'sourceStatus': metrics['status'], 'rangeSeconds': metrics.get('rangeSeconds'),
                            'rawPoints': len(xyz), 'reliablePoints': int(good.sum()),
                            'reliableFraction': float(good.mean()), 'registeredImages': rec.num_reg_images(),
                            'transformToAnchor': as_json(t), 'rawAlignedCloud': f'{model_id}-all.ply',
                            'reliableAlignedCloud': f'{model_id}-reliable.ply',
                            'warning': 'Source quality is retained. Weak-depth raw tails remain uncertain after coordinate transformation.'})
            print(f'{component_id} {model_id}: {good.sum()}/{len(xyz)} reliable; quality={metrics.get("quality")}', flush=True)
        joined = [np.concatenate([row[i] for row in arrays]) for i in range(8)]
        good = joined[3] == 1
        write_ply(folder / 'all-points-with-labels.ply', *joined)
        write_ply(folder / 'reliable.ply', *[values[good] for values in joined])
        np.savez_compressed(folder / 'points-with-labels.npz', **dict(zip(
            ['xyz', 'rgb', 'sourceIndex', 'qualityCode', 'reprojectionError', 'trackLength', 'parallaxDegrees', 'sourcePointId'], joined)))
        cameras.sort(key=lambda camera: (camera['seconds'], camera['sourceModel']))
        dump(folder / 'cameras.json', cameras)
        component = {'id': component_id, 'anchor': anchor, 'members': members,
                     'acceptedEdges': [{'source': link['source'], 'target': link['target']} for link in links
                                       if link['source'] in transforms and link['target'] in transforms],
                     'coordinateSystem': f'Original arbitrary-scale COLMAP frame of {anchor}',
                     'absoluteScaleKnown': False, 'georeferenced': False, 'campusPlacement': None,
                     'pointFusionPerformed': False, 'jointBundleAdjustmentPerformed': False,
                     'rawPoints': len(joined[0]), 'reliablePoints': int(good.sum()),
                     'rawBounds': bounds(joined[0]), 'reliableBounds': bounds(joined[0][good]),
                     'cameraCountIncludingRepeatedCommonFrames': len(cameras),
                     'uniqueSourceFrameCount': len({camera['image'] for camera in cameras}),
                     'cameraFile': 'cameras.json', 'defaultCloud': 'reliable.ply',
                     'rawCloud': 'all-points-with-labels.ply', 'labelArchive': 'points-with-labels.npz',
                     'graphClosureChecks': closure,
                     'warning': 'Accepted links constrain this local coordinate transform only. Unobserved surfaces, trees, long-depth tracks and cumulative drift are not certified.'}
        dump(folder / 'component.json', component)
        components.append(component)
    result = {'method': 'Compose only accepted shared-frame Sim3 links; no ICP or cloud fusion',
              'linksFile': str(args.links), 'linksSha256': hashlib.sha256(args.links.read_bytes()).hexdigest(),
              'acceptedLinkCount': len(links), 'componentCount': len(components),
              'absoluteScaleKnown': False, 'campusCoordinatesInferred': False,
              'qualityCodes': {'0': 'unfiltered_or_failed_independent_point_quality',
                               '1': 'trackLength>=4 and farthest-observed-camera parallax>=5deg and reprojectionError<=1px'},
              'defaultDisplayPolicy': 'Use reliable.ply; show all-points-with-labels.ply only with its source and weak-point warnings',
              'components': components, 'elapsedSeconds': time.monotonic() - started}
    dump(args.output / 'components.json', result)
    lines = ['# Audited local component export', '',
             'Each component has its own arbitrary local scale. No campus placement, absolute dimensions, ICP, point fusion or joint BA is performed by this exporter.', '',
             '| Component | Members | Raw points | Reliable points |', '|---|---|---:|---:|']
    for c in components:
        lines.append(f'| {c["id"]} | {", ".join(m["id"] for m in c["members"])} | {c["rawPoints"]} | {c["reliablePoints"]} |')
    lines += ['', 'The reliable display subset is selected independently per original model with track length ≥4, observed camera-ray parallax ≥5°, and point reprojection error ≤1 px. The complete cloud and exact per-point source/quality labels remain available. A passing link does not validate excluded long-tail points or missing surfaces.', '',
              'Original camera tracks remain separately labelled, including repeated common frames, to expose rather than average alignment residuals. `accepted-links.json` preserves the original filtering and validation evidence.']
    (args.output / 'report.md').write_text('\n'.join(lines) + '\n')
    print(f'Exported {len(links)} accepted edges into {len(components)} local components.', flush=True)


if __name__ == '__main__':
    main()
