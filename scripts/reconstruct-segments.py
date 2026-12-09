#!/usr/bin/env python3
"""Run ordinary local COLMAP reconstructions for audited video segments.

Every clip keeps its own database, bundle adjustment, camera poses, sparse PLY,
registration/triangulation statistics and failure record. Frame names use source
frame numbers so overlapping clips can later be aligned from real common views.
Roads and vegetation are deliberately not cropped out as a blanket foreground
mask. Run with /data/miniconda3/envs/da3/bin/python.
"""
import argparse
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback
import uuid

ROOT = Path(__file__).resolve().parents[1]


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + f'.{uuid.uuid4().hex}.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


def arguments():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest', action='append', type=Path, default=[])
    p.add_argument('--output', type=Path, default=ROOT / 'artifacts/local-sfm-v1')
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--threads', type=int, default=4)
    p.add_argument('--width', type=int, default=1280)
    p.add_argument('--fps', type=float, default=3)
    p.add_argument('--features', type=int, default=6000)
    p.add_argument('--mapping-seconds', type=int, default=180)
    p.add_argument('--segment-timeout', type=int, default=720)
    p.add_argument('--only', nargs='*')
    p.add_argument('--attempt-weak', action='store_true', help='Also test real-image clips marked needsBaselineTest; never manufacture a model for a static shot')
    p.add_argument('--resume-interrupted', action='store_true', help='Resume inspected interrupted jobs from their existing database, preserving the prior log and metrics')
    p.add_argument('--worker', type=Path)
    return p.parse_args()


def frame_bounds(segment):
    return float(segment.get('startSeconds', segment.get('start', 0))), float(segment.get('endSeconds', segment.get('end', 0)))


def run_worker(job_path):
    job = json.loads(job_path.read_text())
    threads = job['settings']['threads']
    os.environ['OMP_NUM_THREADS'] = str(threads)
    os.environ['OPENBLAS_NUM_THREADS'] = str(threads)
    os.environ['MKL_NUM_THREADS'] = str(threads)
    os.environ.setdefault('MPLCONFIGDIR', str(ROOT / 'artifacts/.matplotlib'))
    import cv2
    import numpy as np
    import pycolmap
    cv2.setNumThreads(threads)
    start_clock = time.monotonic()
    out = Path(job['output'])
    settings, segment = job['settings'], job['segment']
    start, end = frame_bounds(segment)
    result = {'segmentId': segment['id'], 'videoId': job['videoId'], 'sourceFile': job['sourceFile'],
              'shotId': segment.get('shotId'), 'rangeSeconds': [start, end], 'status': 'started',
              'coordinateSystem': 'Local COLMAP frame, arbitrary scale; unaligned to campus or other clips',
              'absoluteScaleKnown': False, 'settings': settings,
              'maskPolicy': 'only source-specific watermark and inspected crop; no blanket lower-road masking',
              'environment': {'pycolmap': pycolmap.__version__, 'opencv': cv2.__version__}}
    result['implementationSha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    write_json(out / 'metrics.json', result)
    try:
        image_dir, mask_dir, model_dir = [out / name for name in ['images', 'masks', 'models']]
        for d in (image_dir, mask_dir, model_dir): d.mkdir(parents=True, exist_ok=True)
        capture = cv2.VideoCapture(str(ROOT / job['sourceFile']))
        if not capture.isOpened(): raise RuntimeError('Cannot open source video')
        source_fps = capture.get(cv2.CAP_PROP_FPS)
        requested_fps = segment.get('sampleFps', max(settings['fps'], 6) if end - start < 12 else settings['fps'])
        step = max(1, round(source_fps / requested_fps))
        ranges = segment.get('rangesSeconds', [[start, end]])
        frame_numbers = set()
        for range_start, range_end in ranges:
            first = math.ceil((range_start + .15) * source_fps / step) * step
            last = math.floor((range_end - .15) * source_fps / step) * step
            frame_numbers.update(range(first, last + 1, step))
        result['rangesSeconds'] = ranges
        crop = segment.get('cropNormalized') or job.get('cropNormalized') or [0, 0, 1, 1]
        mask_rois = segment.get('maskNormalized', job.get('maskNormalized', []))
        frames = []
        for frame_number in sorted(frame_numbers):
            capture.set(cv2.CAP_PROP_POS_FRAMES, frame_number)
            ok, frame = capture.read()
            if not ok: continue
            original_h, original_w = frame.shape[:2]
            x, y, w, h = crop
            x1, y1 = round(original_w * x), round(original_h * y)
            x2, y2 = round(original_w * (x + w)), round(original_h * (y + h))
            frame = frame[y1:y2, x1:x2]
            if not frame.size: raise ValueError(f'Invalid crop {crop}')
            width = min(settings['width'], frame.shape[1])
            height = round(frame.shape[0] * width / frame.shape[1])
            frame = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
            # Do not train tracks on a fade to black, white flash or empty title.
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            if float(gray.std()) < 5: continue
            name = f"{job['videoId']}_f{frame_number:07d}.jpg"
            cv2.imwrite(str(image_dir / name), frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
            mask = np.full((height, width), 255, np.uint8)
            # Default source watermarks are upper-left; preserve roads below.
            rois = mask_rois or ([[0, 0, .31, .10]] if job['videoId'] != 'portrait' else [])
            for rx, ry, rw, rh in rois:
                # ROIs use the cropped image's normalized coordinates.
                mask[round(ry * height):round((ry + rh) * height), round(rx * width):round((rx + rw) * width)] = 0
            cv2.imwrite(str(mask_dir / (name + '.png')), mask)
            frames.append({'image': name, 'sourceFrame': frame_number, 'seconds': frame_number / source_fps,
                           'sharpness': sharpness, 'size': [width, height]})
        capture.release()
        write_json(out / 'keyframes.json', frames)
        result.update(keyframes=len(frames), cropNormalized=crop, sourceFps=source_fps, effectiveSampleFps=source_fps / step)
        if len(frames) < 6:
            result['status'] = 'insufficient_frames'
            result['reason'] = 'Fewer than six distinct sampled frames; no fake reconstruction generated.'
            return
        database = out / 'database.db'
        reader = pycolmap.ImageReaderOptions(camera_model='SIMPLE_RADIAL', mask_path=mask_dir)
        if settings.get('focalRatioPrior'):
            reader.camera_params = ','.join(str(v) for v in [width * settings['focalRatioPrior'], width / 2, height / 2, 0])
        extraction = pycolmap.FeatureExtractionOptions(num_threads=threads, use_gpu=False, max_image_size=settings['width'])
        extraction.sift.max_num_features = settings['features']
        pycolmap.extract_features(database, image_dir, camera_mode=pycolmap.CameraMode.SINGLE,
                                 reader_options=reader, extraction_options=extraction, device=pycolmap.Device.cpu)
        matching = pycolmap.FeatureMatchingOptions(num_threads=threads, use_gpu=False, guided_matching=True)
        if settings.get('pairing') == 'exhaustive':
            pycolmap.match_exhaustive(database, matching_options=matching, device=pycolmap.Device.cpu)
        else:
            pairing = pycolmap.SequentialPairingOptions(overlap=min(10, len(frames) - 1), quadratic_overlap=True, loop_detection=False, num_threads=threads)
            pycolmap.match_sequential(database, matching_options=matching, pairing_options=pairing, device=pycolmap.Device.cpu)
        options = pycolmap.IncrementalPipelineOptions()
        options.num_threads = threads
        options.random_seed = 4281
        options.max_runtime_seconds = settings['mappingSeconds']
        options.min_model_size = 6
        options.max_num_models = 3
        options.structure_less_registration_fallback = False
        result['pipelineParameters'] = {'structureLessRegistrationFallback': False, 'initMinimumTriangulationDegrees': 5,
                                       'filterMinimumTriangulationDegrees': 1.5, 'maxReprojectionErrorPixels': 4,
                                       'cameraModel': 'SIMPLE_RADIAL', 'pairing': settings.get('pairing', 'sequential')}
        # Keep a real baseline rather than forcing almost-pure rotations into 3D.
        options.mapper.init_min_num_inliers = 80
        options.mapper.init_min_tri_angle = 5
        options.mapper.filter_min_tri_angle = 1.5
        options.mapper.filter_max_reproj_error = 4
        options.triangulation.min_angle = 1.5
        options.ba_global_max_num_iterations = 50
        options.ba_global_max_refinements = 3
        models = pycolmap.incremental_mapping(database, image_dir, model_dir, options=options)
        result['models'] = [{'id': key, 'registeredImages': rec.num_reg_images(), 'points3D': rec.num_points3D(),
                             'meanReprojectionError': rec.compute_mean_reprojection_error()} for key, rec in models.items()]
        if not models:
            result['status'] = 'no_model'
            result['reason'] = 'No baseline-consistent component recovered. Inspect blur, motion, repeated facade and scene cuts.'
            return
        # A runtime-limited mapping can return valid in-memory components before
        # the mapper's normal output callback has created their directories.
        for model_id, component in models.items():
            component_path = model_dir / str(model_id)
            component_path.mkdir(parents=True, exist_ok=True)
            component.write(component_path)
        valid_models = [(key, rec) for key, rec in models.items() if rec.num_reg_images() >= 6 and rec.num_points3D() >= 100]
        if not valid_models:
            result['status'] = 'degenerate_model'
            result['reason'] = 'Only empty or very small components; registered poses alone do not constitute a 3D reconstruction.'
            return
        selected_id, rec = max(valid_models, key=lambda item: (item[1].num_reg_images(), item[1].num_points3D()))
        rec.export_PLY(out / 'sparse.ply')
        rec.write_text(model_dir / str(selected_id))
        frames_by_name = {frame['image']: frame for frame in frames}
        cameras = []
        for iid in rec.reg_image_ids():
            im = rec.images[iid]
            cam = rec.cameras[im.camera_id]
            cameras.append({'image': im.name, 'seconds': frames_by_name[im.name]['seconds'], 'cameraModel': cam.model_name,
                            'cameraParameters': cam.params.tolist(), 'imageSize': [cam.width, cam.height],
                            'worldToCamera': im.cam_from_world().matrix().tolist(), 'center': im.projection_center().tolist()})
        cameras.sort(key=lambda camera: camera['seconds'])
        write_json(out / 'cameras.json', cameras)
        point_objects = list(rec.points3D.values())
        xyz = np.array([p.xyz for p in point_objects])
        rgb = np.array([p.color for p in point_objects])
        errors = np.array([p.error for p in point_objects])
        lengths = np.array([p.track.length() for p in point_objects])
        triangulation = []
        for point in point_objects:
            centers = np.asarray([rec.images[e.image_id].projection_center() for e in point.track.elements])
            if len(centers) < 2: continue
            # Sample the most separated camera pair; report true ray parallax.
            first_center = centers[np.argmax(np.linalg.norm(centers - centers[0], axis=1))]
            second_center = centers[np.argmax(np.linalg.norm(centers - first_center, axis=1))]
            a, b = first_center - point.xyz, second_center - point.xyz
            cosine = np.dot(a, b) / max(1e-12, np.linalg.norm(a) * np.linalg.norm(b))
            triangulation.append(math.degrees(math.acos(float(np.clip(cosine, -1, 1)))))
        np.savez_compressed(out / 'sparse.npz', xyz=xyz, rgb=rgb, errors=errors, trackLength=lengths)
        registered = {cam['image'] for cam in cameras}
        result.update(status='reconstructed', selectedModel=selected_id, registeredImages=len(cameras),
                      registrationFraction=len(cameras) / len(frames), points3D=len(xyz),
                      reprojectionErrorMean=float(errors.mean()), reprojectionErrorMedian=float(np.median(errors)),
                      reprojectionErrorP95=float(np.percentile(errors, 95)), trackLengthMedian=float(np.median(lengths)),
                      triangulationAngleMedianDegrees=float(np.median(triangulation)) if triangulation else None,
                      triangulationAngleP10Degrees=float(np.percentile(triangulation, 10)) if triangulation else None,
                      unregistered=[frame['image'] for frame in frames if frame['image'] not in registered],
                      allFinite=bool(np.isfinite(xyz).all()))
        result['quality'] = 'locally_usable' if (result['registrationFraction'] >= .7 and result['trackLengthMedian'] >= 3
                              and result['allFinite'] and result['points3D'] >= 100
                              and (result['triangulationAngleMedianDegrees'] or 0) >= 2) else 'fragmentary_review_required'
        # Store a transparent evidence preview, not a polished mesh standing in
        # for surfaces the sparse reconstruction has not actually recovered.
        try:
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt
            fig = plt.figure(figsize=(12, 5))
            center = np.median(xyz, axis=0)
            distance = np.linalg.norm(xyz - center, axis=1)
            good = distance <= np.percentile(distance, 97)
            cam_xyz = np.asarray([cam['center'] for cam in cameras])
            for panel, elevation, azimuth in [(1, 25, -65), (2, 83, -90)]:
                ax = fig.add_subplot(1, 2, panel, projection='3d')
                ax.scatter(*xyz[good].T, c=rgb[good] / 255, s=.7)
                ax.plot(*cam_xyz.T, color='#bb392e', linewidth=1)
                ax.view_init(elev=elevation, azim=azimuth)
                ax.set_box_aspect((1, 1, 1))
                ax.set(xlabel='local X', ylabel='local Y', zlabel='local Z')
            fig.suptitle(f"{segment['id']}: {len(cameras)}/{len(frames)} cameras, {len(xyz)} points | local arbitrary scale")
            fig.tight_layout(); fig.savefig(out / 'preview.png', dpi=115); plt.close(fig)
        except Exception as preview_error:
            result['previewError'] = str(preview_error)
    except Exception as error:
        result.update(status='error', error=str(error), traceback=traceback.format_exc())
        print(traceback.format_exc(), flush=True)
    finally:
        result['elapsedSeconds'] = time.monotonic() - start_clock
        write_json(out / 'metrics.json', result)
        print(json.dumps(result, ensure_ascii=False), flush=True)


def main():
    args = arguments()
    if args.worker:
        run_worker(args.worker)
        return
    manifests = args.manifest or sorted((ROOT / 'artifacts/segment-audit').glob('*/segments.json'))
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    settings = {'threads': args.threads, 'width': args.width, 'fps': args.fps, 'features': args.features, 'mappingSeconds': args.mapping_seconds}
    jobs, skipped = [], []
    for manifest in manifests:
        data = json.loads(manifest.read_text())
        for segment in data['segments']:
            if args.only and segment['id'] not in args.only: continue
            folder = output / segment['id']
            if (folder / 'metrics.json').exists():
                metric = json.loads((folder / 'metrics.json').read_text())
                if metric.get('status') not in ('started',):
                    skipped.append(metric)
                    continue
                if not args.resume_interrupted:
                    raise RuntimeError(f'Unfinished old run at {folder}; inspect it before choosing another output root.')
                stamp = str(time.time_ns())
                for name in ['metrics.json', 'run.log']:
                    prior = folder / name
                    if prior.exists():
                        prior.rename(folder / f'{name}.interrupted-{stamp}')
            job = {'videoId': data['videoId'], 'sourceFile': data['sourceFile'], 'segment': segment,
                   'output': str(folder), 'settings': settings, 'manifest': str(manifest),
                   'cropNormalized': data.get('cropNormalized', data.get('defaultCropNormalized')), 'maskNormalized': data.get('maskNormalized', [])}
            folder.mkdir(parents=True, exist_ok=True)
            if segment.get('sfmSuitable') is False and not (args.attempt_weak and segment.get('needsBaselineTest')):
                metric = {'segmentId': segment['id'], 'videoId': data['videoId'], 'rangeSeconds': list(frame_bounds(segment)),
                          'status': 'not_attempted', 'reason': segment.get('reason', 'Manually unsuitable: title, archive montage or static view'),
                          'sourceFile': data['sourceFile']}
                write_json(folder / 'metrics.json', metric); skipped.append(metric); continue
            write_json(folder / 'job.json', job)
            jobs.append(job)
    print(f'Queued {len(jobs)} segments, preserved/skipped {len(skipped)} records.', flush=True)
    outcomes = list(skipped)
    def launch(job):
        folder = Path(job['output'])
        env = os.environ.copy()
        for key in ['OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS']: env[key] = str(args.threads)
        with (folder / 'run.log').open('w') as log:
            try:
                completed = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--worker', str(folder / 'job.json')],
                                           stdout=log, stderr=subprocess.STDOUT, env=env, timeout=args.segment_timeout)
                if completed.returncode:
                    metric = {'segmentId': job['segment']['id'], 'videoId': job['videoId'], 'status': 'process_failed', 'exitCode': completed.returncode}
                    write_json(folder / 'metrics.json', metric)
            except subprocess.TimeoutExpired:
                metric = {'segmentId': job['segment']['id'], 'videoId': job['videoId'], 'status': 'process_timeout', 'timeoutSeconds': args.segment_timeout}
                write_json(folder / 'metrics.json', metric)
        return json.loads((folder / 'metrics.json').read_text())
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        pending = {pool.submit(launch, job): job for job in jobs}
        for future in as_completed(pending):
            metric = future.result()
            outcomes.append(metric)
            print(f"{metric['segmentId']}: {metric['status']}, registered={metric.get('registeredImages', 0)}, points={metric.get('points3D', 0)}", flush=True)
            write_json(output / 'summary.json', {'settings': settings, 'manifests': [str(p) for p in manifests], 'segments': outcomes})
    write_json(output / 'summary.json', {'settings': settings, 'manifests': [str(p) for p in manifests], 'segments': outcomes})
    print('Finished all queued segments; local reconstructions remain unaligned until evidence links are verified.', flush=True)


if __name__ == '__main__':
    main()
