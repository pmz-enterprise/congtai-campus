#!/usr/bin/env python3
"""Fuse only cross-checked stereo observations into a local open-surface mesh."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time

os.environ.setdefault('OMP_NUM_THREADS', '4')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '4')
import cv2
import numpy as np
import open3d as o3d
from observed_glb import normalize_glb


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stereo', type=Path)
    parser.add_argument('--resolution', type=int, default=650, help='Voxels across robust local scene extent; no metric-unit claim')
    args = parser.parse_args()
    started = time.monotonic()
    folder = args.stereo
    metrics = json.loads((folder / 'metrics.json').read_text())
    if metrics['status'] != 'dense_observations':
        raise ValueError('Stereo maps have not passed independent depth checks')
    cloud = o3d.io.read_point_cloud(str(folder / 'dense-consistent.ply'))
    points = np.asarray(cloud.points)
    low, high = np.percentile(points, [1, 99], axis=0)
    voxel = float(max(high - low) / args.resolution)
    volume = o3d.pipelines.integration.ScalableTSDFVolume(voxel_length=voxel, sdf_trunc=voxel * 4,
                   color_type=o3d.pipelines.integration.TSDFVolumeColorType.RGB8)
    observations = []
    for path in sorted(folder.glob('pair-*-consistent.npz')):
        data = np.load(path)
        # Stereo points were sampled on an exact every-second-pixel grid.
        depth = data['depth'][::2, ::2].copy()
        if np.count_nonzero(depth) < 500:
            continue
        image_path = path.with_name(path.stem.replace('-consistent', '') + '-left.jpg')
        bgr = cv2.imread(str(image_path))
        color = cv2.cvtColor(bgr[::2, ::2], cv2.COLOR_BGR2RGB).copy()
        k = data['K'].copy(); k[:2] /= 2
        height, width = depth.shape
        intrinsic = o3d.camera.PinholeCameraIntrinsic(width, height, k[0, 0], k[1, 1], k[0, 2], k[1, 2])
        pose = np.eye(4); pose[:3, :3] = data['R']; pose[:3, 3] = data['t']
        rgbd = o3d.geometry.RGBDImage.create_from_color_and_depth(o3d.geometry.Image(color), o3d.geometry.Image(depth),
                    depth_scale=1., depth_trunc=float(depth.max() * 1.01), convert_rgb_to_intensity=False)
        volume.integrate(rgbd, intrinsic, pose)
        observations.append({'file': path.name, 'source': str(data['source']), 'acceptedPixels': int(np.count_nonzero(depth))})
    mesh = volume.extract_triangle_mesh()
    mesh.remove_duplicated_vertices(); mesh.remove_duplicated_triangles(); mesh.remove_degenerate_triangles(); mesh.remove_unreferenced_vertices()
    mesh.compute_vertex_normals()
    if not len(mesh.triangles):
        raise ValueError('No observed surface triangles after TSDF integration')
    ply_path = folder / 'observed-surfaces.ply'
    o3d.io.write_triangle_mesh(str(ply_path), mesh, write_ascii=False, write_vertex_normals=True, write_vertex_colors=True)
    glb_path = folder / 'observed-surfaces.glb'
    glb_written = bool(o3d.io.write_triangle_mesh(str(glb_path), mesh, write_vertex_normals=True, write_vertex_colors=True))
    if glb_written:
        normalize_glb(glb_path)
    result = {'generatedAt': datetime.now(timezone.utc).isoformat(), 'method': 'Open3D TSDF fusion of calibrated stereo depth maps passing bidirectional and >=2 other depth-map consistency tests',
              'vertices': len(mesh.vertices), 'triangles': len(mesh.triangles), 'observations': observations,
              'voxelLengthLocalUnits': voxel, 'sdfTruncationLocalUnits': voxel * 4, 'absoluteScaleKnown': False,
              'coordinateSystem': metrics['coordinateSystem'], 'glbWritten': glb_written,
              'surfacePolicy': 'Observed open surfaces. No Poisson closing, no invented building backfaces, no ground-coordinate placement.',
              'elapsedSeconds': time.monotonic() - started}
    (folder / 'mesh-metrics.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
