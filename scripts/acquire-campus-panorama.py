#!/usr/bin/env python3
"""Archive the public cm720 tour without changing its original cube orientation.

Run with /data/miniconda3/envs/da3/bin/python.  The quick stage archives all
28 previews and native 1536px VR cube faces; high adds exact, lossless 2560px
face mosaics from the XML's one-indexed 512px tiles.  Valid files are reused.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import html
from io import BytesIO
import json
import math
from pathlib import Path
import shutil
import threading
import time
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw, ImageFont
import requests


REPO = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = REPO / 'reference/panorama/cm720-201998c0555be124'
FACES = ('f', 'r', 'b', 'l', 'u', 'd')
FACE_NAMES = dict(f='front', r='right', b='back', l='left', u='up', d='down')
FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
LOCAL = threading.local()


def now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


def describe(path, root, **extra):
    data = path.read_bytes()
    with Image.open(BytesIO(data)) as im:
        im.load()
        width, height = im.size
        mode = im.mode
    return dict(path=str(path.relative_to(root)), width=width, height=height,
                mode=mode, bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), **extra)


def session():
    if not hasattr(LOCAL, 'session'):
        LOCAL.session = requests.Session()
        LOCAL.session.headers.update({'User-Agent': 'CampusReferenceArchive/1.0',
                                      'Referer': 'http://www.cm720.com/tour/201998c0555be124'})
    return LOCAL.session


def acquire(url, path, root, expected=None):
    if path.exists():
        try:
            record = describe(path, root, sourceUrl=url)
            if expected and [record['width'], record['height']] != list(expected):
                raise ValueError('cached image size mismatch')
            return record
        except Exception:
            path.unlink()
    failure = None
    for attempt in range(4):
        try:
            response = session().get(url, timeout=(10, 35))
            response.raise_for_status()
            image = Image.open(BytesIO(response.content))
            image.load()
            if expected and image.size != tuple(expected):
                raise ValueError(f'expected {expected}, got {image.size}')
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(path.suffix + '.part')
            temporary.write_bytes(response.content)
            temporary.replace(path)
            return describe(path, root, sourceUrl=url, fetchedAt=now(),
                            responseContentType=response.headers.get('Content-Type'))
        except Exception as error:
            failure = str(error)
            if attempt < 3:
                time.sleep(.6 * (attempt + 1))
    return {'sourceUrl': url, 'path': str(path.relative_to(root)), 'error': failure}


def parse_scenes(root):
    tree = ET.parse(root / 'tour.xml').getroot()
    result = []
    for index, scene in enumerate(tree.findall('scene'), 1):
        name = scene.attrib['name']
        levels = []
        vr = None
        for image in scene.findall('image'):
            if image.find('level') is not None:
                for level in image.findall('level'):
                    levels.append({'width': int(level.attrib['tiledimagewidth']),
                                   'height': int(level.attrib['tiledimageheight']),
                                   'tileSize': int(image.attrib.get('tilesize', 512)),
                                   'urlTemplate': level.find('cube').attrib['url']})
            elif image.find('cube') is not None:
                vr = image.find('cube').attrib['url']
        result.append({'id': name.removeprefix('scene_'), 'name': name,
                       'index': index, 'title': scene.attrib.get('title', name),
                       'sourceAttributes': dict(scene.attrib),
                       'sourceView': dict(scene.find('view').attrib) if scene.find('view') is not None else {},
                       'previewUrl': scene.find('preview').attrib['url'],
                       'thumbnailUrl': scene.attrib.get('thumburl'),
                       'vrTemplate': vr, 'tileLevels': levels,
                       'hotspots': [dict(h.attrib) for h in scene.findall('hotspot')]})
    return result


def font(size):
    return ImageFont.truetype(FONT, size)


def contact_and_cutouts(scene, root):
    usable = scene.get('levels', {}).get('l3', {}).get('faces', {})
    if not all(face in usable and not usable[face].get('error') for face in FACES):
        usable = scene.get('levels', {}).get('vr', {}).get('faces', {})
    if not all(face in usable and not usable[face].get('error') for face in FACES):
        return
    scene['faces'] = usable
    scene_dir = root / 'scenes' / scene['id']
    tile, header, margin = 420, 38, 16
    sheet = Image.new('RGB', (tile * 3 + margin * 4, (tile + header) * 2 + 98), '#faf8f2')
    draw = ImageDraw.Draw(sheet)
    draw.text((16, 10), f"{scene['index']:02d} · {scene['title']} · {scene['id']}", fill='#253d34', font=font(24))
    draw.text((16, 46), '原始 krpano 面图；f/r/b/l/u/d 为面标识，不代表校园东南西北。', fill='#59665b', font=font(17))
    for i, face in enumerate(FACES):
        image = Image.open(root / usable[face]['path']).convert('RGB')
        thumb = image.copy()
        thumb.thumbnail((tile, tile), Image.Resampling.LANCZOS)
        x = margin + (i % 3) * (tile + margin)
        y = 86 + (i // 3) * (tile + header)
        draw.text((x, y), f"{face} · {FACE_NAMES[face]} · {image.width}×{image.height}", fill='#253d34', font=font(19))
        sheet.paste(thumb, (x, y + header))
    contact = scene_dir / 'contact.jpg'
    sheet.save(contact, quality=92)
    scene['contactSheet'] = describe(contact, root, derived=True)
    # Native cube faces are already 90-degree perspective images. These central
    # 70-degree crops retain their axes and are never rotated/mirrored/relevelled.
    crops = []
    for face in ('f', 'r', 'b', 'l'):
        record = usable[face]
        with Image.open(root / record['path']) as im:
            side = round(im.width * math.tan(math.radians(35)))
            origin = (im.width - side) // 2
            crop = im.crop((origin, origin, origin + side, origin + side)).convert('RGB')
        path = scene_dir / 'cutouts' / f'{face}-center-70deg.jpg'
        path.parent.mkdir(parents=True, exist_ok=True)
        crop.save(path, quality=97, subsampling=0)
        crops.append(describe(path, root, sourceFace=face, sourcePath=record['path'],
                              sourceSha256=record['sha256'], pixelCrop=[origin, origin, side, side],
                              horizontalFovDegrees=math.degrees(2 * math.atan(side / im.width)),
                              verticalFovDegrees=math.degrees(2 * math.atan(side / im.height)),
                              method='centered square pixel crop; no rotation, reflection, or geometric warp',
                              cameraModel='PINHOLE', focalLengthPixels=im.width / 2,
                              principalPoint=[im.width / 2 - origin, im.height / 2 - origin],
                              derivedJpeg=True))
    scene['cutouts'] = crops


def write_catalog(manifest, root):
    scenes = manifest['scenes']
    width, cell_w, cell_h = 1440, 360, 310
    sheet = Image.new('RGB', (width, 96 + math.ceil(len(scenes) / 4) * cell_h), '#faf8f2')
    draw = ImageDraw.Draw(sheet)
    draw.text((18, 14), '邯郸一中公开全景 · 场景索引', fill='#253d34', font=font(32))
    draw.text((18, 58), '名称保留原站标签，方位与建筑归属仍需视频及校友记忆核对。', fill='#59665b', font=font(20))
    cards = []
    for i, scene in enumerate(scenes):
        x, y = (i % 4) * cell_w + 12, (i // 4) * cell_h + 96
        thumb = scene.get('thumbnail', {})
        if thumb.get('path') and not thumb.get('error'):
            with Image.open(root / thumb['path']) as im:
                im.thumbnail((280, 240), Image.Resampling.LANCZOS)
                sheet.paste(im.convert('RGB'), (x + 28, y + 44))
        draw.text((x, y), f"{scene['index']:02d} · {scene['title']}", fill='#253d34', font=font(23))
        draw.text((x, y + 282), scene['id'], fill='#59665b', font=font(16))
        contact = scene.get('contactSheet', {}).get('path', thumb.get('path', ''))
        faces = ''.join(f'<a href="{html.escape(r["path"])}">{f} {r.get("width", "")}px</a> ' for f, r in scene.get('faces', {}).items() if not r.get('error'))
        cards.append(f'<article><h2>{scene["index"]:02d} · {html.escape(scene["title"])}</h2><code>{scene["id"]}</code><a href="{html.escape(contact)}"><img loading="lazy" src="{html.escape(contact)}" alt="原始六面联系表"></a><p>{faces}</p></article>')
    sheet.save(root / 'all-scenes-contact.jpg', quality=92)
    (root / 'local-catalog.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>校园全景原始面图</title><style>body{max-width:1500px;margin:32px auto;padding:0 24px;background:#faf8f2;color:#253d34;font:16px system-ui}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:22px}article{border:1px solid #d7d9cf;padding:14px;min-width:0}img{width:100%;height:auto}a{color:#325846}code{font-size:12px}h2{font-size:20px}p{line-height:1.8}</style><h1>校园全景原始面图</h1><p>原站命名保留；全景范围不完整。六面方向沿用 krpano f/r/b/l/u/d，未旋转或擅自认定校园方位。最高层为1-index瓦片无损拼接；原始瓦片与来源SHA256一并保存。</p><p><a href="manifest.json">来源与校验清单</a> · <a href="adjacency.json">原始热点记录</a> · <a href="all-scenes-contact.jpg">全部场景索引</a></p><main>' + ''.join(cards) + '</main></html>')


def summarize(manifest):
    scenes = manifest['scenes']
    return {'scenes': len(scenes),
            'previews': sum(not s.get('preview', {'error': 1}).get('error') for s in scenes),
            'thumbnails': sum(not s.get('thumbnail', {'error': 1}).get('error') for s in scenes),
            'completeVrScenes': sum(all(not s.get('levels', {}).get('vr', {}).get('faces', {}).get(f, {'error': 1}).get('error') for f in FACES) for s in scenes),
            'completeL3Scenes': sum(all(not s.get('levels', {}).get('l3', {}).get('faces', {}).get(f, {'error': 1}).get('error') for f in FACES) for s in scenes)}


def verify_archive(root):
    """Check hashes, dimensions, and every mosaic tile against original pixels."""
    import numpy as np
    manifest = json.loads((root / 'manifest.json').read_text())
    records = {}

    def walk(value):
        if isinstance(value, dict):
            if value.get('path') and value.get('sha256'):
                records[value['path']] = value
            for child in value.values(): walk(child)
        elif isinstance(value, list):
            for child in value: walk(child)

    walk(manifest)
    errors = []
    for path, expected in records.items():
        try:
            actual = describe(root / path, root)
            for key in ('sha256', 'width', 'height', 'bytes'):
                if actual[key] != expected[key]:
                    errors.append(f'{path}: {key} differs from manifest')
        except Exception as error:
            errors.append(f'{path}: {error}')
    faces_checked, tiles_checked = 0, 0
    for scene in manifest['scenes']:
        for face, record in scene.get('levels', {}).get('l3', {}).get('faces', {}).items():
            if record.get('error'):
                errors.append(f'{scene["id"]}/{face}: incomplete highest-resolution face')
                continue
            with Image.open(root / record['path']) as image:
                face_pixels = np.asarray(image.convert('RGB'))
            for tile_record in record['tiles']:
                with Image.open(root / tile_record['path']) as image:
                    source_pixels = np.asarray(image.convert('RGB'))
                h, w = source_pixels.shape[:2]
                x, y = (tile_record['column']-1)*512, (tile_record['row']-1)*512
                if not np.array_equal(face_pixels[y:y+h, x:x+w], source_pixels):
                    errors.append(f'{scene["id"]}/{face}: tile {tile_record["row"]},{tile_record["column"]} pixels differ')
                tiles_checked += 1
            faces_checked += 1
    report = {'checkedAt': now(), 'status': 'passed' if not errors else 'failed',
              'sourceXmlSha256Matches': hashlib.sha256((root / 'tour.xml').read_bytes()).hexdigest() == manifest['sourceXmlSha256'],
              'uniqueImageFilesChecked': len(records), 'highestResolutionFacesChecked': faces_checked,
              'exactTilePixelComparisons': tiles_checked, 'summary': summarize(manifest), 'errors': errors}
    if not report['sourceXmlSha256Matches']:
        report['errors'].append('Source XML SHA256 differs from manifest')
        report['status'] = 'failed'
    write_json(root / 'verification.json', report)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    if report['status'] != 'passed': raise SystemExit(1)


def publish_web(root):
    source = json.loads((root / 'manifest.json').read_text())
    output = REPO / 'public/reconstruction/panorama'
    output.mkdir(parents=True, exist_ok=True)
    scenes = []
    for scene in source['scenes']:
        target = output / 'scenes' / scene['id']
        target.mkdir(parents=True, exist_ok=True)
        faces = {}
        for face in FACES:
            original = scene['levels']['vr']['faces'][face]
            with Image.open(root / original['path']) as image:
                image = image.convert('RGB').resize((1024, 1024), Image.Resampling.LANCZOS)
                path = target / f'{face}.jpg'
                image.save(path, quality=93, subsampling=0, optimize=True)
            faces[face] = {**describe(path, output), 'url': '/reconstruction/panorama/' + str(path.relative_to(output)),
                           'sourceUrl': original['sourceUrl'], 'sourceSha256': original['sha256'],
                           'sourceWidth': original['width'], 'sourceHeight': original['height'],
                           'resizing': '1536×1536 to 1024×1024; Lanczos resampling; JPEG quality 93, 4:4:4; no rotation, reflection, crop, or watermark removal.'}
        thumb = target / 'thumb.jpg'
        shutil.copyfile(root / scene['thumbnail']['path'], thumb)
        scenes.append({'id': scene['id'], 'name': scene['name'], 'index': scene['index'], 'title': scene['title'],
                       'thumbnail': '/reconstruction/panorama/' + str(thumb.relative_to(output)),
                       'sourceView': scene['sourceView'], 'faces': faces})
    manifest = {'version': 1, 'publishedAt': now(), 'sourcePage': source['sourcePage'],
                'sourceXmlSha256': source['sourceXmlSha256'], 'captureDate': 'not independently verified',
                'faceConvention': source['faceConvention'],
                'noticeZh': '公开全景仅覆盖部分校园；目录顺序不代表场景相邻或道路连通，需与视频及校园记忆共同核对。',
                'imagePolicyZh': '网页使用原1536面图的1024像素副本；保留原水印、面方向与90°投影，未旋转或镜像。',
                'scenes': scenes}
    write_json(output / 'manifest.json', manifest)
    print(json.dumps({'webScenes': len(scenes), 'webFaces': sum(len(s['faces']) for s in scenes),
                      'manifest': str((output / 'manifest.json').relative_to(REPO)),
                      'faceBytes': sum(f['bytes'] for s in scenes for f in s['faces'].values())}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=DEFAULT_ROOT)
    parser.add_argument('--stage', choices=['quick', 'high', 'catalog', 'verify', 'publish'], default='quick')
    parser.add_argument('--scene-ids', help='Comma-separated original scene IDs; high defaults to outdoor priorities')
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.stage == 'verify':
        verify_archive(root)
        return
    if args.stage == 'publish':
        publish_web(root)
        return
    scenes_raw = parse_scenes(root)
    previous = json.loads((root / 'manifest.json').read_text()) if (root / 'manifest.json').exists() else {}
    previous_scenes = {s['id']: s for s in previous.get('scenes', [])}
    scenes = [{**previous_scenes.get(s['id'], {}), **s} for s in scenes_raw]
    manifest = {'version': 1, 'sourcePage': 'http://www.cm720.com/tour/201998c0555be124',
                'sourceXml': 'tour.xml', 'sourceXmlSha256': hashlib.sha256((root / 'tour.xml').read_bytes()).hexdigest(),
                'createdAt': previous.get('createdAt', now()), 'updatedAt': now(),
                'faceConvention': {'system': 'krpano original cube face labels', 'faces': FACE_NAMES,
                                   'orientationPolicy': 'Original pixels and face labels preserved; no rotation, reflection, world orientation, or global metric position inferred.',
                                   'tileOrigin': '1-index v=row, h=column; compositing x=(h-1)*512, y=(v-1)*512',
                                   'captureDate': 'not independently verified'},
                'scenes': scenes}
    adjacency = {'version': 1, 'sourceXml': 'tour.xml', 'coordinatePolicy': 'Original krpano ath/atv angles only; not distances or global campus heading.',
                 'scenes': [{'id': s['id'], 'name': s['name'], 'title': s['title'], 'view': s['sourceView'], 'sourceAttributes': s['sourceAttributes'], 'hotspots': s['hotspots']} for s in scenes],
                 'links': []}
    for s in scenes:
        for h in s['hotspots']:
            adjacency['links'].append({'from': s['name'], 'to': h.get('linkedscene'),
                                       'ath': h.get('ath'), 'atv': h.get('atv'), 'sourceAttributes': h})
    if not adjacency['links']:
        adjacency['note'] = 'No scene hotspot elements are present in this XML. Scene order is not interpreted as adjacency.'
    write_json(root / 'adjacency.json', adjacency)

    if args.stage == 'quick':
        jobs = []
        with ThreadPoolExecutor(max_workers=max(1, min(12, args.workers))) as pool:
            for s in scenes:
                s.setdefault('levels', {}).setdefault('vr', {}).setdefault('faces', {})
                base = root / 'scenes' / s['id']
                for key, url, path in [('preview', s['previewUrl'], base / 'preview.jpg'), ('thumbnail', s['thumbnailUrl'], base / 'thumb.jpg')]:
                    jobs.append((pool.submit(acquire, url, path, root), s, key, None))
                for face in FACES:
                    jobs.append((pool.submit(acquire, s['vrTemplate'].replace('%s', face), base / 'vr' / f'pano_{face}.jpg', root), s, 'vr', face))
            refs = {f: (s, key, face) for f, s, key, face in jobs}
            for number, future in enumerate(as_completed(refs), 1):
                s, key, face = refs[future]
                result = future.result()
                if key == 'vr': s['levels']['vr']['faces'][face] = result
                else: s[key] = result
                if result.get('error'): print('ERROR', s['id'], key, face, result['error'], flush=True)
                if number % 24 == 0: print(f'quick {number}/{len(jobs)} assets', flush=True)
        for s in scenes: contact_and_cutouts(s, root)
    elif args.stage == 'high':
        selected = args.scene_ids.split(',') if args.scene_ids else None
        interior_labels = {'食堂二层', '食堂一层', '宿舍', '科学馆一楼'}
        if selected:
            by_id = {s['id']: s for s in scenes}
            targets = [by_id[scene_id] for scene_id in selected]
        else:
            targets = [s for s in scenes if s['title'] not in interior_labels]
        with ThreadPoolExecutor(max_workers=max(1, min(12, args.workers))) as pool:
            for scene_number, s in enumerate(targets, 1):
                level = max(s['tileLevels'], key=lambda item: item['width'])
                width, height, tile_size = level['width'], level['height'], level['tileSize']
                level_key = f'l{len(s["tileLevels"])}'
                storage = s.setdefault('levels', {}).setdefault(level_key, {'faces': {}})
                for face in FACES:
                    existing = storage['faces'].get(face)
                    if existing and not existing.get('error') and (root / existing['path']).exists():
                        continue
                    tasks = {}
                    for v in range(1, math.ceil(height / tile_size) + 1):
                        for h in range(1, math.ceil(width / tile_size) + 1):
                            url = level['urlTemplate'].replace('%s', face).replace('%v', str(v)).replace('%h', str(h))
                            path = root / 'scenes' / s['id'] / 'tiles' / level_key / face / str(v) / f'{level_key}_{face}_{v}_{h}.jpg'
                            expected = [min(tile_size, width - (h-1)*tile_size), min(tile_size, height - (v-1)*tile_size)]
                            tasks[pool.submit(acquire, url, path, root, expected)] = (v, h)
                    records = []
                    for future in as_completed(tasks):
                        v, h = tasks[future]
                        records.append({**future.result(), 'row': v, 'column': h})
                    records.sort(key=lambda item: (item['row'], item['column']))
                    errors = [record for record in records if record.get('error')]
                    if errors:
                        storage['faces'][face] = {'error': 'One or more source tiles failed; no incomplete face emitted.', 'tiles': records}
                        print('ERROR', s['id'], face, len(errors), 'tiles', flush=True)
                        continue
                    mosaic = Image.new('RGB', (width, height))
                    for record in records:
                        with Image.open(root / record['path']) as tile:
                            mosaic.paste(tile.convert('RGB'), ((record['column']-1)*tile_size, (record['row']-1)*tile_size))
                    path = root / 'scenes' / s['id'] / level_key / f'pano_{face}.png'
                    path.parent.mkdir(parents=True, exist_ok=True)
                    mosaic.save(path, compress_level=2)
                    storage['faces'][face] = describe(path, root, derived=True, lossless=True,
                                                      sourceUrlTemplate=level['urlTemplate'], tiles=records,
                                                      method='Decode source JPEG tiles; direct paste in original row/column order; lossless PNG output; no resampling, rotation, or reflection.')
                contact_and_cutouts(s, root)
                manifest['updatedAt'] = now()
                manifest['summary'] = summarize(manifest)
                write_json(root / 'manifest.json', manifest)
                print(f'high {scene_number}/{len(targets)} {s["index"]:02d} {s["title"]} {s["id"]} complete={all(not storage["faces"].get(f,{"error":1}).get("error") for f in FACES)}', flush=True)
    else:
        for s in scenes: contact_and_cutouts(s, root)
    manifest['updatedAt'] = now()
    manifest['summary'] = summarize(manifest)
    write_json(root / 'manifest.json', manifest)
    write_catalog(manifest, root)
    print(json.dumps(manifest['summary'], ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
