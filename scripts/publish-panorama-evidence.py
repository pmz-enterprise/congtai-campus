#!/usr/bin/env python3
"""Publish lightweight source cards and reviewed cross-source station evidence."""
from pathlib import Path
import json
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'reference/panorama/cm720-201998c0555be124'
OUT = ROOT / 'public/reconstruction/panorama'


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def main():
    source = json.loads((SOURCE / 'manifest.json').read_text())
    cards, scenes = {}, []
    for scene in source['scenes']:
        scene_id = scene['id']
        contact = SOURCE / scene['contactSheet']['path']
        destination = OUT / 'evidence' / f'{scene_id}.jpg'
        destination.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(contact) as image:
            image.thumbnail((1000, 800), Image.Resampling.LANCZOS)
            image.convert('RGB').save(destination, quality=90)
        cards[f'pano:{scene_id}'] = dict(image=f'/reconstruction/panorama/evidence/{scene_id}.jpg',
            title=f"校园全景 · {scene['title']} · 第{scene['index']:02d}站",
            url=f'/panorama.html?scene={scene_id}', sourceUrl=source['sourcePage'],
            sourceSceneId=scene_id,
            note='原站场景名保留；拍摄点序号不代表路线连接，拍摄日期未统一核实。')
        scenes.append(dict(id=scene_id, title=scene['title'], sourceIndex=scene['index']))
    localization = ROOT / 'artifacts/panorama-localization/multi-face-consistency.json'
    positions = []
    if localization.exists():
        for row in json.loads(localization.read_text())['scenes']:
            if row['status'] != 'multi_face_pose_candidate' or not row.get('independentReviewAccepted'):
                continue
            positions.append(dict(id=f"panorama-station-{row['sceneId']}", sceneId=row['sceneId'],
                name=f"全景拍摄点 · {row['title']}", position=row['campusCameraCenter'],
                cameraToWorld=row['campusCameraToWorldRotation'],
                evidence=[f"pano:{row['sceneId']}", 'aerial:104', 'aerial:108'],
                sharedTrackCount=row['inlierCount'], supportedFaces=row['supportedFaces'],
                heldoutCheck=row['heldoutCheck'],
                notesZh='通过全景多个朝向与航拍真实三维轨迹的共同相机定位；尺度沿用现有视频坐标。此标记只表示拍摄点，未据此补造未见道路或室内通路。',
                reliability='多面共同定位并经源图复核；全景拼接与整体尺度仍含误差'))
    entities = {
        'science': ['f9e5567f855fab44', '3fbfa0c5523029be', '46d527f0fd082167', '12e6d2e89877d04e'],
        'library': ['46d527f0fd082167'],
        'boxue': ['9461803bf8443b52', '2183f449afbb737d'],
        'lizhi': ['63922959c3819dc9', '48fdd1c6f6be0134'],
        'dorm-male': ['2e9ca732d7691873'],
        'dorm-female': ['a70ff37256b19d6d'],
        'observed-sports-field': ['05f1d996e63ae5bc', 'c323415e7f6fa900', '70a841a232b81c02'],
    }
    dump(OUT / 'evidence-frames.json', cards)
    dump(ROOT / 'src/data/panorama-registration.json', dict(schemaVersion=1,
        sourcePage=source['sourcePage'], entityScenes=entities, scenes=scenes, stations=positions,
        limitations=['Only independently reviewed common-center poses are published as coordinates.',
            'Source panorama ordering and scene names are not metric geometry.',
            'Other scene identities are qualitative video/panorama correspondences, not solved station coordinates.']))
    print(json.dumps(dict(sourceCards=len(cards), positionedStations=len(positions)), ensure_ascii=False))


if __name__ == '__main__':
    main()
