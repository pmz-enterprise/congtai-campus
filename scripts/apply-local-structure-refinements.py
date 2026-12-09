#!/usr/bin/env python3
"""Apply explicitly reviewed local-3D refinements, retaining the original geometry."""
from pathlib import Path
import json
import math

ROOT = Path(__file__).resolve().parents[1]


def main():
    path = ROOT / 'src/data/reconstructed-frame.json'
    frame = json.loads(path.read_text())
    source = ROOT / 'src/data/boxue-local-refinement.json'
    review = json.loads(source.read_text())
    if frame['transform']['rawToCampus'] != review['sourceTransform']:
        raise ValueError('Local measurement and campus transform differ')
    proposal = next(p for p in review['proposals'] if p['id'] == 'boxue-south-visible-wall-and-roof')
    entity = next(o for o in frame['objects'] if o['id'] == review['entityId'])
    index = next(i for i, p in enumerate(entity['parts']) if p['id'] == proposal['partId'])
    current = entity['parts'][index]
    original, revised = proposal['originalPart'], proposal['revisedPart']
    if current['polygon'] not in [original['polygon'], revised['polygon']] or current['height'] not in [original['height'], revised['height']]:
        raise ValueError('Source geometry changed since this measurement review; do not silently overwrite')
    if not all(math.isfinite(v) for point in revised['polygon'] for v in point) or revised['height'] <= 0:
        raise ValueError('Invalid reviewed part')
    entity['parts'][index] = {**current, 'polygon': revised['polygon'], 'height': revised['height'],
        'reconstructionMethod': 'Local aerial-009 SfM plus independently checked stereo surfaces, aligned by real 3D tracks',
        'reviewedFeatureSource': str(source.relative_to(ROOT)),
        'reliability': '同源局部三维对齐后的实屋面与外墙点支持；向墙脚延拓、屋面平顶近似及全局尺度仍含估算',
        'notesZh': [proposal['interpretationZh'], proposal['roofInterpretationZh']],
        'evidence': ['aerial:52', 'aerial:50', 'aerial:54', 'local-detail:boxue'],
        'localRefinement': dict(source=str(source.relative_to(ROOT)), proposalId=proposal['id'],
            beforePolygon=original['polygon'], beforeHeight=original['height'],
            preservedContactIndices=proposal['preservedPolygonIndices'],
            galleryLevelsUnchanged=proposal['galleryConnectionPolicy']['floorLevelsDoNotRescale'])}
    entity['evidence'] = list(dict.fromkeys([*entity.get('evidence', []), 'aerial:50', 'aerial:52', 'aerial:54', 'local-detail:boxue']))
    entity['notesZh'] = list(dict.fromkeys([*entity.get('notesZh', []),
        '南翼屋面与南侧外墙已按对齐的局部实点修正；其它楼翼和栏杆层位未跟随统一拉伸。']))
    frame.setdefault('metadata', {})['acceptedLocalRefinements'] = [dict(entityId='boxue', partId=proposal['partId'],
        source=str(source.relative_to(ROOT)), proposalId=proposal['id'],
        decision='accepted-observed-roof-and-upper-wall-refinement',
        basis='169 heldout 3D tracks plus independent aerial50/54 reprojections; ROI/planes and dense checks retained',
        limitation='Measured upper wall extended vertically; hidden ground wall/roof slope remain interpretation')]
    path.write_text(json.dumps(frame, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    print(json.dumps(dict(updatedPart=proposal['partId'], beforeHeight=original['height'], height=revised['height'],
        outerCornerDisplacement=proposal['cornerDisplacementsMetres'], preservedGalleryContact=True), ensure_ascii=False))


if __name__ == '__main__': main()
