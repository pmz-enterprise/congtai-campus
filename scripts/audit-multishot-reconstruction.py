#!/usr/bin/env python3
"""Audit a finite edited-video COLMAP trial without inventing routes or layout.

Exports every genuine model separately, shot-labelled cameras, raw and qualified
tracks, cross-shot track counts and actual 2D correspondence inspection cards.
No ICP, component stitching, surveying coordinates or assumed dimensions.
"""
import argparse
from collections import Counter, defaultdict
import importlib.util
from itertools import combinations
import json
import os
from pathlib import Path

os.environ['OMP_NUM_THREADS'] = '2'
os.environ['OPENBLAS_NUM_THREADS'] = '2'
import numpy as np
import pycolmap
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('component_export', ROOT / 'scripts/export-aligned-components.py')
export = importlib.util.module_from_spec(spec)
spec.loader.exec_module(export)


def bounds_or_none(xyz):
    return export.bounds(xyz) if len(xyz) else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=ROOT / 'artifacts/group-sfm/aerial-campus-coarse')
    args = parser.parse_args()
    folder = args.input
    job = json.loads((folder / 'job.json').read_text())
    metrics = json.loads((folder / 'metrics.json').read_text())
    if metrics['status'] == 'started':
        raise RuntimeError('Reconstruction is still running; do not audit half-written files')
    frames = {f['image']: f for f in json.loads((folder / 'keyframes.json').read_text())}
    shot_ranges = job['segment']['shotRanges']
    def shot_for(name):
        second = frames[name]['seconds']
        matches = [shot for shot in shot_ranges if shot['startSeconds'] <= second <= shot['endSeconds']]
        if len(matches) != 1:
            raise ValueError(f'Native frame belongs to {len(matches)} audited shots: {name}')
        return matches[0]
    shot_by_name = {name: shot_for(name) for name in frames}
    for name, frame in frames.items():
        frame['shotId'] = shot_by_name[name]['shotId']
        frame['sourceSegmentId'] = shot_by_name[name]['id']
    export.dump(folder / 'keyframes-by-shot.json', list(frames.values()))
    results = []
    for model_summary in metrics.get('models', []):
        model_id = model_summary['id']
        rec = pycolmap.Reconstruction(folder / 'models' / str(model_id))
        result = {'modelId': model_id, 'registeredImages': rec.num_reg_images(), 'rawPoints': rec.num_points3D(),
                  'absoluteScaleKnown': False, 'georeferenced': False, 'acceptedForCampusLayout': False,
                  'coordinateSystem': f'Independent arbitrary COLMAP coordinates, model {model_id}',
                  'continuousRouteAcrossCuts': False}
        if rec.num_reg_images() < 6 or rec.num_points3D() < 100:
            result['quality'] = 'degenerate_model'
            results.append(result)
            continue
        prefix = f'model-{model_id}'
        ids = np.asarray(list(rec.points3D), dtype=np.uint64)
        points = [rec.points3D[int(i)] for i in ids]
        xyz = np.asarray([p.xyz for p in points]); rgb = np.asarray([p.color for p in points], dtype=np.uint8)
        qualities = [export.ALIGNMENT.point_track_quality(rec, int(i)) for i in ids]
        error = np.asarray([q['reprojectionErrorPixels'] for q in qualities])
        length = np.asarray([q['trackLength'] for q in qualities], dtype=np.uint16)
        angle = np.asarray([q['parallaxDegrees'] for q in qualities])
        good = np.isfinite(error) & (error >= 0) & (error <= 1) & (length >= 4) & (angle >= 5)
        good_ids = {int(pid) for pid in ids[good]}
        labels = np.zeros(len(ids), dtype=np.uint16)
        export.write_ply(folder / f'{prefix}-all.ply', xyz, rgb, labels, good.astype(np.uint8), error, length, angle, ids)
        export.write_ply(folder / f'{prefix}-qualified.ply', xyz[good], rgb[good], labels[good], good[good].astype(np.uint8), error[good], length[good], angle[good], ids[good])
        np.savez_compressed(folder / f'{prefix}-track-quality.npz', xyz=xyz, rgb=rgb, pointId=ids,
                            qualified=good, error=error, trackLength=length, parallaxDegrees=angle)
        cameras = []
        registered_by_shot = defaultdict(list)
        reliable_observations = {}
        for image_id in rec.reg_image_ids():
            image = rec.images[image_id]; camera = rec.cameras[image.camera_id]; shot = shot_by_name[image.name]
            registered_by_shot[shot['shotId']].append(image.name)
            reliable_observations[image.name] = {p.point3D_id: p.xy.tolist() for p in image.points2D
                                                if p.has_point3D() and p.point3D_id in good_ids}
            cameras.append({'image': image.name, 'seconds': frames[image.name]['seconds'],
                            'shotId': shot['shotId'], 'sourceSegmentId': shot['id'],
                            'cameraPathGroup': shot['shotId'], 'continuousWithOtherShots': False,
                            'sourceQuality': shot['originalQuality'], 'cameraModel': camera.model_name,
                            'cameraParameters': camera.params.tolist(), 'imageSize': [camera.width, camera.height],
                            'worldToCamera': image.cam_from_world().matrix().tolist(), 'center': image.projection_center().tolist()})
        cameras.sort(key=lambda c: c['seconds'])
        for i, camera in enumerate(cameras):
            camera['breakBefore'] = i == 0 or cameras[i - 1]['shotId'] != camera['shotId']
        export.dump(folder / f'{prefix}-cameras-by-shot.json', cameras)
        raw_pairs, qualified_pairs = Counter(), Counter()
        raw_multishot, qualified_multishot = 0, 0
        for pid, point in zip(ids, points):
            shots = sorted({shot_by_name[rec.images[e.image_id].name]['shotId'] for e in point.track.elements})
            if len(shots) > 1:
                raw_multishot += 1
                qualified_multishot += int(int(pid) in good_ids)
            for pair in combinations(shots, 2):
                raw_pairs[pair] += 1
                qualified_pairs[pair] += int(int(pid) in good_ids)
        cross_shot_pairs = [{'sourceShot': a, 'targetShot': b, 'rawSharedTracks': n,
                             'qualifiedSharedTracks': qualified_pairs[(a, b)]}
                            for (a, b), n in raw_pairs.most_common()]
        inspection_cards = []
        for edge in sorted(cross_shot_pairs, key=lambda e: e['qualifiedSharedTracks'], reverse=True)[:3]:
            pair_candidates = []
            for a in registered_by_shot[edge['sourceShot']]:
                for b in registered_by_shot[edge['targetShot']]:
                    common = set(reliable_observations[a]) & set(reliable_observations[b])
                    pair_candidates.append((len(common), a, b, sorted(common)))
            if not pair_candidates:
                continue
            count, a, b, common = max(pair_candidates)
            if count < 4:
                continue
            selected = common[::max(1, len(common) // 12)][:12]
            card = Image.new('RGB', (2560, 780), '#eeece4'); draw = ImageDraw.Draw(card)
            font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 21)
            draw.text((15, 8), 'Actual COLMAP shared 3D-track observations; visual inspection, not surveyed control', fill='black', font=font)
            for side, name in enumerate([a, b]):
                card.paste(Image.open(folder / 'images' / name), (1280 * side, 60))
                draw.text((1280 * side + 15, 35), f'{shot_by_name[name]["shotId"]} | {name}', fill='black', font=font)
                for number, pid in enumerate(selected, 1):
                    x, y = reliable_observations[name][pid]; x += side * 1280; y += 60
                    color = ['#ff3b30', '#35ecff', '#ffed31', '#ff6bd9'][number % 4]
                    draw.ellipse((x - 8, y - 8, x + 8, y + 8), outline=color, width=3)
                    draw.text((x + 9, y - 12), str(number), fill=color, font=font, stroke_width=2, stroke_fill='black')
            card_name = f'{prefix}-{edge["sourceShot"]}-{edge["targetShot"]}-tracks.jpg'
            card.save(folder / card_name, quality=94)
            inspection_cards.append({'imageA': a, 'imageB': b, 'qualifiedTracksVisibleInBothImages': count,
                                     'shownPointIds': selected, 'file': card_name})
        result.update(quality='coarse_multishot_review_required', qualifiedPoints=int(good.sum()),
                      qualifiedFraction=float(good.mean()), rawMultishotTracks=raw_multishot,
                      qualifiedMultishotTracks=qualified_multishot, crossShotPairs=cross_shot_pairs,
                      registeredShotCount=len(registered_by_shot),
                      registeredShots=[{'shotId': s['shotId'], 'sourceSegmentId': s['id'],
                                        'registeredFrames': len(registered_by_shot[s['shotId']]),
                                        'inputFrames': sum(v['shotId'] == s['shotId'] for v in frames.values()),
                                        'originalQuality': s['originalQuality'], 'locationHypothesis': s['locationHypothesis'],
                                        'locationConfidence': s['locationConfidence']}
                                       for s in shot_ranges if s['shotId'] in registered_by_shot],
                      rawBounds=bounds_or_none(xyz), qualifiedBounds=bounds_or_none(xyz[good]),
                      cameraFile=f'{prefix}-cameras-by-shot.json', rawCloud=f'{prefix}-all.ply',
                      qualifiedCloud=f'{prefix}-qualified.ply', correspondenceInspectionCards=inspection_cards,
                      intrinsics=[{'id': int(cid), 'model': rec.cameras[cid].model_name, 'parameters': rec.cameras[cid].params.tolist()}
                                  for cid in sorted({rec.images[i].camera_id for i in rec.reg_image_ids()})])
        # The default preview connects camera positions across edits. Replace it
        # with a shot-aware preview, while preserving the original for audit.
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig = plt.figure(figsize=(12, 5)); center = np.median(xyz, axis=0)
        dist = np.linalg.norm(xyz - center, axis=1); view = dist <= np.percentile(dist, 97)
        for panel, elev, azim in [(1, 25, -65), (2, 80, -90)]:
            ax = fig.add_subplot(1, 2, panel, projection='3d')
            ax.scatter(*xyz[view].T, c=rgb[view] / 255, s=.7)
            for shot_id in sorted(registered_by_shot):
                centers = np.asarray([c['center'] for c in cameras if c['shotId'] == shot_id])
                ax.scatter(*centers.T, s=6)
                if len(centers) > 1: ax.plot(*centers.T, linewidth=.7)
            ax.view_init(elev=elev, azim=azim); ax.set_box_aspect((1, 1, 1))
            ax.set(xlabel='local X', ylabel='local Y', zlabel='local Z')
        fig.suptitle(f'Model {model_id}: {len(cameras)} frames / {len(registered_by_shot)} shots | arbitrary scale; no paths across cuts')
        fig.tight_layout(); fig.savefig(folder / f'{prefix}-preview-by-shot.png', dpi=125); plt.close(fig)
        if model_id == metrics.get('selectedModel'):
            export.dump(folder / 'cameras.json', cameras)
            preview = folder / 'preview.png'
            if preview.exists() and not (folder / 'preview-before-shot-audit.png').exists():
                preview.rename(folder / 'preview-before-shot-audit.png')
            preview.write_bytes((folder / f'{prefix}-preview-by-shot.png').read_bytes())
        results.append(result)
    summary = {'trial': job['segment']['id'], 'title': job['segment']['title'],
               'sourceFile': job['sourceFile'], 'inputFrames': len(frames), 'inputShots': len(shot_ranges),
               'status': metrics['status'], 'models': results,
               'matching': 'CPU SIFT, exhaustive normal geometric verification; no temporal cross-cut pairing assumption',
               'cameraHypothesis': job['segment']['cameraHypothesis'],
               'mappingStoppedAtRuntimeBudget': 'Reached maximum runtime' in (folder / 'run.log').read_text(errors='replace'),
               'absoluteScaleKnown': False, 'georeferenced': False, 'acceptedForCampusLayout': False,
               'limitations': ['Coarse trial only: a cross-shot track is a COLMAP hypothesis requiring visual/geometric review.',
                               'Camera intrinsics may vary across edits; one freely refined camera was tested, not measured.',
                               'Qualified-point thresholds do not certify the full model or unobserved surfaces.',
                               'Each component retains independent arbitrary coordinates. No map placement or dimensions inferred.',
                               'Never draw a camera-path segment between different shotId values.']}
    export.dump(folder / 'multishot-audit.json', summary)
    lines = ['# 全航拍粗联合试验审计', '',
             '独立模型分别保存；没有ICP、组件拼接、米制尺寸、校园放置或跨剪辑相机路线。', '',
             '| Model | Registered frames | Shots | Raw points | Qualified points | Cross-shot qualified tracks |',
             '|---|---:|---:|---:|---:|---:|']
    for result in results:
        lines.append(f'| {result["modelId"]} | {result["registeredImages"]} | {result.get("registeredShotCount", 0)} | {result["rawPoints"]} | {result.get("qualifiedPoints", 0)} | {result.get("qualifiedMultishotTracks", 0)} |')
    lines += ['', '点质量筛选为实观测视差≥5°、轨迹≥4、point.error≤1px；只限定单点轨迹条件，不验证整栋楼/全校布局。来源段的旧fragmentary标签没有被升级。', '',
              '`model-*-cameras-by-shot.json`按shot标记相机；`model-*-tracks.jpg`仅标注真实同一3D轨迹的两幅图观测，供检查重复窗误配，不是测绘控制。模型内部跨shot支持与语义来源保存在`multishot-audit.json`。']
    (folder / 'multishot-audit.md').write_text('\n'.join(lines) + '\n')
    print(json.dumps({'models': [{k: result.get(k) for k in ['modelId', 'registeredImages', 'registeredShotCount', 'rawPoints', 'qualifiedPoints', 'qualifiedMultishotTracks']} for result in results]}, indent=2))


if __name__ == '__main__':
    main()
