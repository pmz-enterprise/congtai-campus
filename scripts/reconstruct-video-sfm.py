#!/usr/bin/env python3
"""Reconstruct one continuous local aerial shot with CPU SIFT and COLMAP.

Reference environment: /data/miniconda3/envs/da3/bin/python (pycolmap 4.1.1).
Output uses an arbitrary COLMAP coordinate frame and scale. It is not a metric
survey, a georeferenced campus model, or a reconstruction of hidden surfaces.
The default shot is the inspected, uninterrupted library view at 145–154.9 s.
"""

import argparse
import json
import os
from pathlib import Path
import platform
import time


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VIDEO = ROOT / 'reference/video/鸟瞰邯郸市第一中学（2023年）航拍.mp4'


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video', type=Path, default=DEFAULT_VIDEO)
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/video-aerial/sfm-replay')
    parser.add_argument('--start', type=float, default=145.0)
    parser.add_argument('--interval', type=float, default=0.1)
    parser.add_argument('--count', type=int, default=100)
    parser.add_argument('--width', type=int, default=960)
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--mapping-seconds', type=int, default=180)
    parser.add_argument('--max-features', type=int, default=2500)
    parser.add_argument('--overlap', type=int, default=6)
    parser.add_argument('--no-masks', action='store_true', help='Disable the shot-specific manual watermark/pedestrian ROIs.')
    parser.add_argument('--no-preview', action='store_true')
    args = parser.parse_args()
    if min(args.count, args.width, args.threads, args.mapping_seconds, args.max_features, args.overlap) <= 0 or args.interval <= 0 or args.start < 0:
        parser.error('Sampling and runtime parameters must be positive; start must be nonnegative.')
    return args


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def main():
    args = arguments()
    # Limit threads before importing numerical libraries.
    os.environ.setdefault('OMP_NUM_THREADS', str(args.threads))
    os.environ.setdefault('OPENBLAS_NUM_THREADS', str(args.threads))
    import cv2
    import numpy as np
    import pycolmap

    cv2.setNumThreads(args.threads)
    start = time.monotonic()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    database = out / 'database.db'
    if database.exists() or (out / 'metrics.json').exists():
        raise RuntimeError(f'Refusing to overwrite an earlier run: {out}; choose another --output.')
    image_dir, mask_dir, model_dir = (out / name for name in ('images', 'masks', 'models'))
    for directory in (image_dir, mask_dir, model_dir):
        directory.mkdir(exist_ok=True)
    capture = cv2.VideoCapture(str(args.video))
    if not capture.isOpened():
        raise RuntimeError(f'Cannot open video: {args.video}')
    fps = capture.get(cv2.CAP_PROP_FPS)
    frames = []
    height = None
    for index in range(args.count):
        seconds = args.start + index * args.interval
        capture.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000)
        success, frame = capture.read()
        if not success:
            raise RuntimeError(f'Cannot read frame at {seconds:.3f} seconds')
        height = round(frame.shape[0] * args.width / frame.shape[1])
        frame = cv2.resize(frame, (args.width, height), interpolation=cv2.INTER_AREA)
        name = f'frame_{index:04d}.jpg'
        cv2.imwrite(str(image_dir / name), frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
        mask = np.full((height, args.width), 255, np.uint8)
        if not args.no_masks:
            # These normalized manual ROIs were inspected for the default shot.
            # They are not a semantic segmentation or generic motion detector.
            mask[:round(height * 70 / 540), :round(args.width * 300 / 960)] = 0
            mask[round(height * 420 / 540):, :] = 0
        cv2.imwrite(str(mask_dir / (name + '.png')), mask)
        frames.append({'image': name, 'timestampSeconds': round(seconds, 3), 'sourceFrame': round(seconds * fps)})
    capture.release()
    write_json(out / 'keyframes.json', frames)
    settings = vars(args).copy()
    settings.update(video=str(args.video.resolve()), output=str(out))
    write_json(out / 'parameters.json', settings)
    print(f'Prepared {len(frames)} frames in {time.monotonic() - start:.2f}s', flush=True)

    reader = pycolmap.ImageReaderOptions(camera_model='SIMPLE_RADIAL', mask_path=mask_dir)
    extraction = pycolmap.FeatureExtractionOptions(num_threads=args.threads, use_gpu=False, max_image_size=args.width)
    extraction.sift.max_num_features = args.max_features
    pycolmap.extract_features(database, image_dir, camera_mode=pycolmap.CameraMode.SINGLE,
                              reader_options=reader, extraction_options=extraction, device=pycolmap.Device.cpu)
    matching = pycolmap.FeatureMatchingOptions(num_threads=args.threads, use_gpu=False)
    pairing = pycolmap.SequentialPairingOptions(overlap=args.overlap, quadratic_overlap=True,
                                               loop_detection=False, num_threads=args.threads)
    pycolmap.match_sequential(database, matching_options=matching, pairing_options=pairing, device=pycolmap.Device.cpu)
    options = pycolmap.IncrementalPipelineOptions()
    options.num_threads = args.threads
    options.max_runtime_seconds = args.mapping_seconds
    options.random_seed = 42
    options.min_model_size = 8
    options.max_num_models = 2
    options.mapper.init_min_num_inliers = 70
    options.mapper.init_min_tri_angle = 3.0
    options.mapper.filter_min_tri_angle = 1.5
    options.triangulation.min_angle = 1.5
    options.ba_global_max_num_iterations = 25
    options.ba_global_max_refinements = 1
    models = pycolmap.incremental_mapping(database, image_dir, model_dir, options=options)

    metrics = {
        'video': str(args.video), 'shotRangeSeconds': [frames[0]['timestampSeconds'], frames[-1]['timestampSeconds']],
        'keyframes': len(frames), 'imageSize': [args.width, height], 'threads': args.threads,
        'method': 'CPU SIFT, shared SIMPLE_RADIAL self calibration, sequential matching, incremental mapping',
        'mask': 'none' if args.no_masks else 'manual watermark x0:300,y0:70 and lower pavement y420:540 at 960x540, scaled with resolution',
        'absoluteScaleKnown': False, 'coordinateSystem': 'COLMAP arbitrary world frame and scale; not georeferenced, not metric',
        'environment': {'python': platform.python_version(), 'opencv': cv2.__version__, 'numpy': np.__version__, 'pycolmap': pycolmap.__version__},
        'models': [{'id': mid, 'registeredImages': rec.num_reg_images(), 'points3D': rec.num_points3D(),
                    'meanReprojectionErrorPixels': rec.compute_mean_reprojection_error()} for mid, rec in models.items()],
    }
    if not models:
        metrics['status'] = 'no_sfm_model_recovered'
    else:
        model_id, reconstruction = max(models.items(), key=lambda item: (item[1].num_reg_images(), item[1].num_points3D()))
        reconstruction.export_PLY(out / 'sparse.ply')
        reconstruction.write_text(model_dir / str(model_id))
        cameras = []
        for image_id in reconstruction.reg_image_ids():
            image = reconstruction.images[image_id]
            camera = reconstruction.cameras[image.camera_id]
            pose = image.cam_from_world()
            index = int(Path(image.name).stem.split('_')[1])
            cameras.append({'image': image.name, 'timestampSeconds': frames[index]['timestampSeconds'],
                            'cameraModel': camera.model_name, 'cameraParameters': camera.params.tolist(),
                            'worldToCamera': pose.matrix().tolist(), 'cameraToWorld': pose.inverse().matrix().tolist(),
                            'centerWorld': image.projection_center().tolist(),
                            'convention': 'camera x right,y down,z forward; arbitrary world frame and scale'})
        cameras.sort(key=lambda camera: camera['timestampSeconds'])
        write_json(out / 'cameras.json', cameras)
        points = list(reconstruction.points3D.values())
        xyz = np.asarray([point.xyz for point in points])
        rgb = np.asarray([point.color for point in points])
        errors = np.asarray([point.error for point in points])
        tracks = np.asarray([point.track.length() for point in points])
        np.savez_compressed(out / 'sparse.npz', xyz=xyz, rgb=rgb, reprojectionError=errors, trackLength=tracks)
        metrics.update(status='partial_uncalibrated_sparse_reconstruction', selectedModel=model_id,
                       registeredKeyframes=len(cameras), registeredFraction=len(cameras) / len(frames),
                       points3D=len(points), meanTrackLength=float(tracks.mean()),
                       reprojectionPixelsMean=float(errors.mean()), reprojectionPixelsMedian=float(np.median(errors)),
                       reprojectionPixelsP95=float(np.percentile(errors, 95)))
        if not args.no_preview:
            try:
                import matplotlib
                matplotlib.use('Agg')
                import matplotlib.pyplot as plt
                figure = plt.figure(figsize=(12, 5))
                distance = np.linalg.norm(xyz - np.median(xyz, axis=0), axis=1)
                keep = distance < np.percentile(distance, 95)
                centers = np.asarray([camera['centerWorld'] for camera in cameras])
                for panel, elevation, azimuth in [(1, 25, -55), (2, 85, -90)]:
                    axis = figure.add_subplot(1, 2, panel, projection='3d')
                    axis.scatter(*xyz[keep].T, c=rgb[keep] / 255, s=1)
                    axis.plot(*centers.T, color='red')
                    axis.scatter(*centers.T, color='red', s=5)
                    axis.view_init(elev=elevation, azim=azimuth)
                    axis.set_box_aspect((1, 1, 1))
                    axis.set(xlabel='X arbitrary', ylabel='Y arbitrary', zlabel='Z arbitrary')
                figure.suptitle(f'Library shot: {len(cameras)} cameras, {len(points)} sparse points; arbitrary scale/axes')
                figure.tight_layout()
                figure.savefig(out / 'preview.png', dpi=130)
                plt.close(figure)
            except Exception as error:
                metrics['previewError'] = str(error)
    metrics['elapsedSeconds'] = time.monotonic() - start
    write_json(out / 'metrics.json', metrics)
    print(json.dumps(metrics, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
