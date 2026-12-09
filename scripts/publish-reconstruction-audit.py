#!/usr/bin/env python3
"""Publish real clip evidence, not the unverified campus model, for inspection."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
TITLES = {'immersive': '沉浸式回校 · 绿叶季节', 'aerial': '2023 鸟瞰航拍',
          'running': '跑操航拍', 'visit': '2023 回校与历史片段', 'portrait': '竖屏校园片段'}


def read(path, fallback=None):
    return json.loads(path.read_text()) if path.exists() else fallback


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    tmp.replace(path)


def seconds_label(value):
    minutes, seconds = divmod(value, 60)
    return f'{int(minutes):02d}:{seconds:04.1f}'


def copy_if_changed(source, target):
    if not source.exists():
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() or target.stat().st_mtime < source.stat().st_mtime or target.stat().st_size != source.stat().st_size:
        shutil.copy2(source, target)
    return '/' + str(target.relative_to(ROOT / 'public'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sfm-root', type=Path, default=ROOT / 'artifacts/local-sfm-v1')
    parser.add_argument('--output', type=Path, default=ROOT / 'public/reconstruction')
    args = parser.parse_args()
    import cv2
    cv2.setNumThreads(2)
    output = args.output
    location_annotations = read(ROOT / 'reference/reconstruction/clip-locations.json', {}).get('segments', {})
    captures, videos, segments = {}, [], []
    for manifest in sorted((ROOT / 'artifacts/segment-audit').glob('*/segments.json')):
        data = read(manifest)
        video_id = data['videoId']
        shots = {shot['shotId']: shot for shot in data.get('shots', [])}
        videos.append({'id': video_id, 'title': TITLES.get(video_id, video_id),
                       'filename': Path(data['sourceFile']).name, 'durationSeconds': data['durationSeconds'],
                       'shotCount': len(shots), 'segmentCount': len(data['segments'])})
        for clip in data['segments']:
            clip_id = clip['id']
            folder = args.sfm_root / clip_id
            metric = read(folder / 'metrics.json', {})
            shot = shots.get(clip.get('shotId'), {})
            start = float(clip.get('startSeconds', clip.get('start', 0)))
            end = float(clip.get('endSeconds', clip.get('end', 0)))
            state = metric.get('status', 'pending')
            if state == 'reconstructed' and (metric.get('registeredImages', 0) < 6 or metric.get('points3D', 0) < 100):
                state = 'degenerate_model'
            item = {'id': clip_id, 'videoId': video_id, 'shotId': clip.get('shotId'),
                    'startSeconds': start, 'endSeconds': end,
                    'observation': clip.get('reason') or clip.get('description') or ' / '.join(shot.get('visible', [])),
                    'locationHypothesis': clip.get('locationHypothesis', shot.get('locationHypothesis', '尚未定位')),
                    'locationConfidence': clip.get('locationConfidence', shot.get('locationConfidence', 'unknown')),
                    'notes': clip.get('notes', ''), 'sfmSuitable': clip.get('sfmSuitable', True),
                    'needsBaselineTest': clip.get('needsBaselineTest', False),
                    'status': state, 'metrics': metric, 'images': []}
            annotation = location_annotations.get(clip_id, {})
            for field in ['locationHypothesis', 'locationConfidence']:
                if field in annotation:
                    item[field] = annotation[field]
            if annotation.get('note'):
                item['notes'] = ' '.join([item['notes'], annotation['note']]).strip()
            if annotation.get('evidence'):
                item['locationEvidence'] = annotation['evidence']
            frames = read(folder / 'keyframes.json', [])
            cameras = read(folder / 'cameras.json', [])
            registered = {camera['image'] for camera in cameras}
            if video_id not in captures:
                captures[video_id] = cv2.VideoCapture(str(ROOT / data['sourceFile']))
            capture = captures[video_id]
            source_fps = capture.get(cv2.CAP_PROP_FPS)
            # Show the whole audited interval, including failed coverage. Do not
            # cherry-pick three successful images and hide the rest of a clip.
            for slot, fraction in enumerate((.12, .50, .88)):
                target_time = start + (end - start) * fraction
                frame = min(frames, key=lambda f: abs(f['seconds'] - target_time)) if frames else None
                timestamp = frame['seconds'] if frame else target_time
                target = output / 'frames' / f'{clip_id}-{slot}.jpg'
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    image = cv2.imread(str(folder / 'images' / frame['image'])) if frame else None
                    if image is None:
                        capture.set(cv2.CAP_PROP_POS_FRAMES, round(timestamp * source_fps))
                        ok, image = capture.read()
                        if not ok:
                            continue
                        x, y, w, h = clip.get('cropNormalized') or data.get('cropNormalized') or [0, 0, 1, 1]
                        height, width = image.shape[:2]
                        image = image[round(y * height):round((y + h) * height), round(x * width):round((x + w) * width)]
                    height, width = image.shape[:2]
                    image = cv2.resize(image, (720, round(height * 720 / width)), interpolation=cv2.INTER_AREA)
                    cv2.imwrite(str(target), image, [cv2.IMWRITE_JPEG_QUALITY, 88])
                item['images'].append({'seconds': timestamp, 'src': '/' + str(target.relative_to(ROOT / 'public')),
                                       'registered': frame['image'] in registered if frame else None})
            for key, src, dest in [('pointCloud', 'sparse.ply', f'clouds/{clip_id}.ply'),
                                   ('cameras', 'cameras.json', f'cameras/{clip_id}.json'),
                                   ('preview', 'preview.png', f'previews/{clip_id}.png'),
                                   ('densePointCloud', 'stereo/dense-consistent.ply', f'clouds/{clip_id}-stereo.ply'),
                                   ('mesh', 'stereo/observed-surfaces-upright.glb', f'meshes/{clip_id}.glb'),
                                   ('displayTransform', 'stereo/display-transform.json', f'meshes/{clip_id}-display-transform.json'),
                                   ('surfaceReview', 'stereo/display-review/mesh-review-contact.jpg', f'previews/{clip_id}-surface-review.jpg')]:
                url = copy_if_changed(folder / src, output / dest)
                if url:
                    item[key] = url
            if (folder / 'stereo/metrics.json').exists():
                item['stereoMetrics'] = read(folder / 'stereo/metrics.json')
                item['meshMetrics'] = read(folder / 'stereo/mesh-metrics.json')
            segments.append(item)
    for capture in captures.values():
        capture.release()
    by_id = {item['id']: item for item in segments}
    groups = []
    # A group is an explicitly separate local coordinate system, never a sixth
    # source video or an implicit placement in the old campus drawing.
    for folder in sorted((ROOT / 'artifacts/group-sfm').glob('*')):
        metric = read(folder / 'metrics.json', {})
        if metric.get('status') != 'reconstructed':
            continue
        video_id = metric['videoId']
        group_id = folder.name
        job = read(folder / 'job.json', {}).get('segment', {})
        title = '励志楼 · 两个航拍视角联合重建' if group_id == 'aerial-lizhi' else job.get('title', group_id)
        group = {'id': group_id, 'videoId': video_id, 'shotId': 'joint-views', 'title': title,
                 'startSeconds': metric['rangeSeconds'][0], 'endSeconds': metric['rangeSeconds'][1],
                 'rangesSeconds': metric.get('rangesSeconds'), 'groupType': 'joint-sfm',
                 'observation': '用户确认同一建筑的两个剪辑视角，重新跨镜头匹配并联合束调整。' if group_id == 'aerial-lizhi' else job.get('reason', '跨镜头真实特征匹配与联合束调整试验，几何待审查。'),
                 'locationHypothesis': title, 'locationConfidence': 'user-confirmed' if group_id == 'aerial-lizhi' else 'unknown',
                 'notes': '任意尺度局部重建，未放置到校园。剪辑之间不代表实际拍摄路线；未观测表面保持缺失。',
                 'status': 'reconstructed', 'metrics': metric, 'images': []}
        if group_id == 'aerial-campus-coarse':
            group['metrics'] = {**metric, 'quality': 'review_required'}
            group['notes'] += ' 跨多个建筑的粗联合候选；须排查重复窗列造成的建筑误重叠，并独立核对楼群关系，尚不能据此确认全校楼位。'
        for key, src, dest in [('pointCloud', folder / 'sparse.ply', f'clouds/{group_id}.ply'),
                               ('cameras', folder / 'cameras.json', f'cameras/{group_id}.json'),
                               ('preview', folder / 'preview.png', f'previews/{group_id}.png'),
                               ('densePointCloud', folder / 'stereo/dense-consistent.ply', f'clouds/{group_id}-stereo.ply'),
                               ('mesh', folder / 'stereo/observed-surfaces-upright.glb', f'meshes/{group_id}.glb'),
                               ('displayTransform', folder / 'stereo/display-transform.json', f'meshes/{group_id}-display-transform.json'),
                               ('surfaceReview', folder / 'stereo/display-review/mesh-review-contact.jpg', f'previews/{group_id}-surface-review.jpg')]:
            url = copy_if_changed(src, output / dest)
            if url:
                group[key] = url
        group['stereoMetrics'] = read(folder / 'stereo/metrics.json')
        group['meshMetrics'] = read(folder / 'stereo/mesh-metrics.json')
        multishot = read(folder / 'multishot-audit.json')
        if group_id == 'aerial-campus-coarse' and multishot:
            selected_model = metric['selectedModel']
            selected_audit = next((model for model in multishot.get('models', []) if model['modelId'] == selected_model), {})
            qualified = copy_if_changed(folder / f'model-{selected_model}-qualified.ply', output / f'clouds/{group_id}.ply')
            if qualified and selected_audit.get('qualifiedPoints'):
                group['pointCloud'] = qualified
                group['rawPointCloud'] = copy_if_changed(folder / 'sparse.ply', output / f'clouds/{group_id}-all.ply')
                group['metrics'].update(points3D=selected_audit['qualifiedPoints'], rawPoints=metric['points3D'])
                group['notes'] += ' 默认显示视差≥5°、轨迹≥4帧、误差≤1px的单点质量子集；单点通过不能替代全校几何核准。'
            group['multishotAudit'] = multishot
            group['independentReview'] = read(folder / 'independent-review.json')
            group['layoutReview'] = copy_if_changed(folder / 'direction-check-board.jpg', output / f'previews/{group_id}-layout-review.jpg')
            if group['independentReview']:
                group['notes'] += ' 独立原片核对未见两座U形楼误重叠；与北向地图的定性方向相容，但未做地理配准或确认精确占地。'
        frames = read(folder / 'keyframes.json', [])
        registered = {camera['image'] for camera in read(folder / 'cameras.json', [])}
        if frames:
            for slot, frame in enumerate([frames[0], frames[len(frames) // 2], frames[-1]]):
                path = output / 'frames' / f'{group_id}-{slot}.jpg'; path.parent.mkdir(parents=True, exist_ok=True)
                if not path.exists():
                    im = cv2.imread(str(folder / 'images' / frame['image']))
                    h, w = im.shape[:2]
                    cv2.imwrite(str(path), cv2.resize(im, (720, round(h * 720 / w))), [cv2.IMWRITE_JPEG_QUALITY, 88])
                group['images'].append({'seconds': frame['seconds'], 'src': '/' + str(path.relative_to(ROOT / 'public')), 'registered': frame['image'] in registered})
        groups.append(group)
    # Re-run overlapping continuous clips in one database, with one shared
    # camera and bundle adjustment. This differs from aligning two exports.
    for folder in sorted((ROOT / 'artifacts/local-sfm-joint-v1').glob('*')):
        metric = read(folder / 'metrics.json', {})
        audit = read(folder / 'joint-audit.json', {})
        if metric.get('status') != 'reconstructed' or not audit.get('sourceFrameUnionExact'):
            continue
        job = read(folder / 'job.json', {}).get('segment', {})
        members = job.get('members') or (['immersive-004', 'immersive-005'] if folder.name == 'immersive-004005-joint' else [])
        group_id = folder.name
        group = {'id': group_id, 'videoId': metric['videoId'], 'shotId': metric.get('shotId'),
                 'title': job.get('title', '连续步行 · 004 + 005 联合重建'), 'groupType': 'joint-sfm', 'members': members,
                 'startSeconds': metric['rangeSeconds'][0], 'endSeconds': metric['rangeSeconds'][1],
                 'observation': f"重叠的原生帧在同一数据库重新匹配，使用共享相机与联合束调整；注册 {audit['registeredFrames']}/{audit['inputFrames']} 帧。",
                 'locationHypothesis': by_id[members[0]]['locationHypothesis'] if members else '连续步行局部，尚未校园定位',
                 'locationConfidence': by_id[members[0]]['locationConfidence'] if members else 'unknown',
                 'notes': '默认仅显示视差≥5°、轨迹≥4帧、误差≤1px的可靠点子集。树冠、远墙与未观测区域仍有缺失；全部注册也不代表表面完整。任意尺度，未放置到校园。',
                 'status': 'reconstructed', 'metrics': {**metric, 'points3D': audit['reliablePoints'],
                     'rawPoints': audit['rawPoints']},
                 'jointAudit': {key: audit[key] for key in ['registeredFrames', 'inputFrames', 'sourceFrameUnionExact',
                     'registeredRanges', 'unregisteredRanges', 'sharedCamera']}, 'images': []}
        if audit['registeredFrames'] < audit['inputFrames']:
            group['notes'] += f" 尚有 {audit['inputFrames'] - audit['registeredFrames']} 个原帧未注册，不能视为各段已贯通，不能替代原段结果。"
        if audit.get('reviewConclusionZh'):
            group['notes'] += ' ' + audit['reviewConclusionZh']
        frames = read(folder / 'keyframes.json', [])
        registered = {camera['image'] for camera in read(folder / 'cameras.json', [])}
        if frames:
            for slot, fraction in enumerate((.12, .5, .88)):
                frame = frames[round((len(frames) - 1) * fraction)]
                target = output / 'frames' / f'{group_id}-{slot}.jpg'
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    im = cv2.imread(str(folder / 'images' / frame['image']))
                    h, w = im.shape[:2]
                    cv2.imwrite(str(target), cv2.resize(im, (720, round(h * 720 / w))), [cv2.IMWRITE_JPEG_QUALITY, 88])
                group['images'].append({'seconds': frame['seconds'], 'src': '/' + str(target.relative_to(ROOT / 'public')),
                                        'registered': frame['image'] in registered})
        for key, source, dest in [('pointCloud', 'reliable.ply', f'clouds/{group_id}-reliable.ply'),
                                  ('rawPointCloud', 'sparse.ply', f'clouds/{group_id}-all.ply'),
                                  ('cameras', 'cameras.json', f'cameras/{group_id}.json'),
                                  ('preview', 'reliable-preview.png', f'previews/{group_id}.png')]:
            url = copy_if_changed(folder / source, output / dest)
            if url:
                group[key] = url
        groups.append(group)
    components_root = args.sfm_root / 'aligned-components'
    for component in read(components_root / 'components.json', {}).get('components', []):
        group_id = component['id']
        members = [member['id'] for member in component['members']]
        folder = components_root / group_id
        first, last = by_id[members[0]], by_id[members[-1]]
        group = {'id': group_id, 'videoId': first['videoId'], 'shotId': 'accepted-overlap-component',
                 'title': '连续局部 · ' + ' + '.join(member.rsplit('-', 1)[-1] for member in members),
                 'groupType': 'aligned-component', 'members': members,
                 'startSeconds': first['startSeconds'], 'endSeconds': last['endSeconds'],
                 'observation': '重叠原帧、可靠三维轨迹、相机位置与朝向独立检验通过的局部连接。',
                 'locationHypothesis': first['locationHypothesis'], 'locationConfidence': first['locationConfidence'],
                 'notes': '默认仅显示通过视差≥5°、轨迹≥4帧、误差≤1px的观察点。原始远点深度尾部仍不确定；未联合束调整、未校园定位。',
                 'status': 'reconstructed',
                 'metrics': {'registeredImages': component['uniqueSourceFrameCount'], 'keyframes': component['uniqueSourceFrameCount'],
                             'points3D': component['reliablePoints'], 'rawPoints': component['rawPoints'],
                             'acceptedLinkCount': len(component['acceptedEdges']), 'quality': 'verified_local_links_only',
                             'absoluteScaleKnown': False, 'georeferenced': False},
                 'images': [first['images'][0], first['images'][1], last['images'][-1]],
                 'sourceQualities': [{'id': member['id'], 'quality': member['sourceQuality']} for member in component['members']]}
        for key, src, dest in [('pointCloud', folder / 'reliable.ply', f'clouds/{group_id}-reliable.ply'),
                               ('rawPointCloud', folder / 'all-points-with-labels.ply', f'clouds/{group_id}-all.ply'),
                               ('cameras', folder / 'cameras.json', f'cameras/{group_id}.json'),
                               ('preview', folder / 'preview.png', f'previews/{group_id}.png')]:
            url = copy_if_changed(src, output / dest)
            if url:
                group[key] = url
        groups.append(group)
    for trial in read(ROOT / 'artifacts/local-sfm-refined/manifest.json', {}).get('trials', []):
        if trial.get('kind') != 'primary':
            continue
        segment = by_id.get(trial['segmentId'])
        if not segment:
            continue
        for component in trial.get('components', []):
            if not component.get('numericalGatePassed'):
                continue
            group_id = f"{trial['segmentId']}-refined-{component['modelId']}"
            group = {'id': group_id, 'videoId': segment['videoId'], 'shotId': segment['shotId'],
                     'title': f"{trial['segmentId']} · 受控重试组件 {component['modelId'] + 1}",
                     'groupType': 'refined-component', 'members': [trial['segmentId']],
                     'startSeconds': component['registeredTimeRange'][0], 'endSeconds': component['registeredTimeRange'][1],
                     'observation': component.get('visualReview', {}).get('note', '独立受控重试组件，几何仍需审阅。'),
                     'locationHypothesis': segment['locationHypothesis'], 'locationConfidence': segment['locationConfidence'],
                     'notes': '沿用同视频邻段焦距先验；该组件与其他组件尚未合并。帧数并集不能当作一个完整模型。',
                     'status': 'reconstructed', 'metrics': {**component, 'keyframes': trial['totalSampledFrames'],
                                                           'quality': component.get('visualReview', {}).get('status', 'review_required')},
                     'images': []}
            # Component membership can differ from the selected original model.
            # Do not reuse its registration badges or unrelated interval frames.
            import pycolmap
            rec = pycolmap.Reconstruction(str(ROOT / component['modelPath']))
            registered = {rec.images[image_id].name for image_id in rec.reg_image_ids()}
            original_folder = args.sfm_root / trial['segmentId']
            frames = [frame for frame in read(original_folder / 'keyframes.json', []) if frame['image'] in registered]
            if frames:
                for slot, fraction in enumerate((.12, .5, .88)):
                    frame = frames[round((len(frames) - 1) * fraction)]
                    target = output / 'frames' / f'{group_id}-{slot}.jpg'
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if not target.exists():
                        im = cv2.imread(str(original_folder / 'images' / frame['image']))
                        h, w = im.shape[:2]
                        cv2.imwrite(str(target), cv2.resize(im, (720, round(h * 720 / w))), [cv2.IMWRITE_JPEG_QUALITY, 88])
                    group['images'].append({'seconds': frame['seconds'], 'src': '/' + str(target.relative_to(ROOT / 'public')),
                                            'registered': True})
            for key, field, destination in [('pointCloud', 'pointCloudPath', f'clouds/{group_id}.ply'),
                                             ('preview', 'projections', f'previews/{group_id}.png')]:
                if component.get(field):
                    url = copy_if_changed(ROOT / component[field], output / destination)
                    if url:
                        group[key] = url
            groups.append(group)
    counts = Counter(item['status'] for item in segments)
    partial = sum(item['status'] == 'reconstructed' and item['metrics'].get('quality') != 'locally_usable' for item in segments)
    totals = {'segments': len(segments), 'reconstructed': counts['reconstructed'], 'fragmentary': partial,
              'failed': sum(counts[key] for key in ['error', 'process_failed', 'process_timeout', 'no_model', 'degenerate_model', 'insufficient_frames']),
              'notAttempted': counts['not_attempted'], 'pending': counts['pending'] + counts['started'], 'byStatus': dict(counts)}
    links_path = args.sfm_root / 'alignment-all-videos/links.json'
    if not links_path.exists():
        links_path = args.sfm_root / 'alignment-quality-filtered/links.json'
    links = read(links_path, {}).get('links', [])
    catalog = {'version': 1, 'generatedAt': datetime.now(timezone.utc).isoformat(), 'phase': 'local-audit',
               'warningZh': '逐段视频证据与真实局部点云。坐标、比例和方向各自独立，尚未拼接成已核准的校园模型。旧校园草图的楼位、道路与绿化仍待重建。',
               'sourceVideos': videos, 'totals': totals, 'segments': segments, 'links': links, 'modelGroups': groups}
    write(output / 'index.json', catalog)
    rows = ['# 视频局部重建审计', '', catalog['warningZh'], '',
            f"统计：{len(videos)} 个视频，{len(segments)} 个切段；{totals['reconstructed']} 段产生局部点云（其中 {partial} 段覆盖不完整），{totals['failed']} 段失败，{totals['pending']} 段待完成。", '',
            '| 视频段 | 时间 | 状态 | 注册帧 | 点数 | 中位误差 / px | 中位视差 / ° |',
            '|---|---|---|---:|---:|---:|---:|']
    for item in segments:
        m = item['metrics']
        error = f"{m['reprojectionErrorMedian']:.3f}" if m.get('reprojectionErrorMedian') is not None else '—'
        angle = f"{m['triangulationAngleMedianDegrees']:.2f}" if m.get('triangulationAngleMedianDegrees') is not None else '—'
        rows.append(f"| {item['id']} | {seconds_label(item['startSeconds'])}–{seconds_label(item['endSeconds'])} | {item['status']} | {m.get('registeredImages', 0)}/{m.get('keyframes', '—')} | {m.get('points3D', '—')} | {error} | {angle} |")
    rows.extend(['', '注册率、像素误差与局部视差用于识别问题，不能证明全校建筑位置正确。镜头剪辑的先后顺序也不是空间邻接证据。',
                 '', '保留内容：每段独立数据库、原视频帧号、匹配、COLMAP 相机与稀疏点云、失败日志；无可靠基线的镜头不生成替代楼体。', ''])
    rows.extend(['## 独立局部联合与受控重试', '',
                 '各组独立任意尺度。可靠点子集与原始点数分开记录；联合注册不表示楼体或道路完整。', '',
                 '| 局部组 | 类型 | 注册帧 | 默认点数 | 原始点数 | 质量 |',
                 '|---|---|---:|---:|---:|---|'])
    for group in groups:
        m = group['metrics']
        rows.append(f"| {group['id']} | {group['groupType']} | {m.get('registeredImages', '—')} | {m.get('points3D', '—')} | {m.get('rawPoints', '—')} | {m.get('quality', '—')} |")
    rows.extend(['', '可下载的观察表面：', ''])
    for group in segments + groups:
        if group.get('mesh'):
            m = group.get('meshMetrics') or {}
            rows.append(f"- {group.get('title', group['id'])}：{m.get('vertices', '—')} 顶点，{m.get('triangles', '—')} 三角形。白屋面轨迹仅用于刚性显示旋正；不做封闭填洞，不代表米制或校园定位。")
    report = ROOT / 'docs/local-reconstruction-audit.md'
    report.write_text('\n'.join(rows))
    print(json.dumps(totals, ensure_ascii=False))


if __name__ == '__main__':
    main()
