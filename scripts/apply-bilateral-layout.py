#!/usr/bin/env python3
"""Apply the alumnus's plan corrections after the camera-derived layout pass.

This changes interpreted geometry only. A guarded reversible stage allows the
older source regularizers to run without silently undoing this newer review.
"""
from pathlib import Path
import argparse
import copy
import hashlib
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/'src/data'
OUT = ROOT/'artifacts/bilateral-layout-review'
AXIS = -2.519
MARKER = 'bilateralLayoutCorrection'
TARGETS = ['boxue', 'dorm-female', 'dorm-male']
GEOMETRY = ['polygon', 'holes', 'supports', 'blueRailPaths', 'railPaths']
TOPOLOGY = ['blueRailEdges', 'blueRailOpenings', 'supportEdges']
PAIRS = {
    'lizhi-north-wing': 'boxue-north-wing',
    'lizhi-south-wing': 'boxue-south-wing',
    'lizhi-east-cross-wing': 'boxue-west-cross-wing',
    'lizhi-north-open-gallery': 'boxue-north-open-gallery',
    'lizhi-south-open-gallery': 'boxue-south-open-gallery',
    'lizhi-east-open-gallery': 'boxue-west-open-gallery',
    'lizhi-low-front-wing': 'boxue-low-front-gallery',
    'lizhi-northeast-gallery-corner': 'boxue-nw-gallery-corner',
    'lizhi-southeast-gallery-corner': 'boxue-sw-gallery-corner',
    'lizhi-northwest-low-span-end-connection': 'boxue-northeast-low-span-end-connection',
}


def read(name):
    return json.loads((DATA/name).read_text())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    s = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n'
    if not path.exists() or path.read_text() != s:
        path.write_text(s)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':')).encode()).hexdigest()


def points(value, transform):
    if isinstance(value, list):
        if len(value) == 2 and all(isinstance(v, (float, int)) for v in value):
            return transform(value)
        return [points(v, transform) for v in value]
    if isinstance(value, dict):
        return {k: points(v, transform) if k in ['polygon', 'path', 'points'] else copy.deepcopy(v)
                for k, v in value.items()}
    return copy.deepcopy(value)


def rename(value):
    if isinstance(value, str):
        return PAIRS.get(value, value)
    if isinstance(value, list):
        return [rename(v) for v in value]
    if isinstance(value, dict):
        return {k: rename(v) for k, v in value.items()}
    return copy.deepcopy(value)


def mirror(p):
    return [round(2*AXIS-p[0], 9), p[1]]


def restore():
    frame = read('reconstructed-frame.json')
    marker = frame.get(MARKER)
    if not marker:
        print('No bilateral overlay to restore')
        return
    byid = {o['id']: o for o in frame['objects']}
    for oid in TARGETS:
        if digest(byid[oid]) != marker['afterEntityDigests'][oid]:
            raise ValueError(f'{oid}: independent changes after bilateral review; refusing stale restore')
    priors = read('structure-regularization.json')
    index = next(i for i, d in enumerate(priors['detailOverrides'])
                 if d['partId'] == 'boxue-south-observed-parapet-edge')
    if digest(priors['detailOverrides'][index]) != marker['afterParapetDigest']:
        raise ValueError('Parapet was independently edited after bilateral review')
    frame['objects'] = [copy.deepcopy(marker['beforeEntities'].get(o['id'], o)) for o in frame['objects']]
    priors['detailOverrides'][index] = copy.deepcopy(marker['beforeParapet'])
    del frame[MARKER]
    write(DATA/'reconstructed-frame.json', frame)
    write(DATA/'structure-regularization.json', priors)
    print('Restored guarded pre-bilateral baseline for source regeneration')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--restore-base-layout', action='store_true')
    args = parser.parse_args()
    if args.restore_base_layout:
        restore()
        return
    frame = read('reconstructed-frame.json')
    priors = read('structure-regularization.json')
    byid = {o['id']: o for o in frame['objects']}
    if MARKER in frame:
        marker = frame[MARKER]
        if any(digest(byid[oid]) != marker['afterEntityDigests'][oid] for oid in TARGETS):
            raise ValueError('Reviewed layout changed independently; inspect before reapplying')
        if marker.get('referenceEntityDigest', digest(byid['lizhi'])) != digest(byid['lizhi']):
            raise ValueError('Lizhi reference changed; regenerate the guarded layout before reapplying')
        live_parapet = next(p for p in priors['detailOverrides']
                            if p['partId'] == 'boxue-south-observed-parapet-edge')
        if digest(live_parapet) != marker['afterParapetDigest']:
            raise ValueError('Reviewed parapet changed independently')
        print('Bilateral layout already applied; unchanged')
        return
    OUT.mkdir(parents=True, exist_ok=True)
    for name, document in [('reconstructed-frame.json', frame), ('structure-regularization.json', priors)]:
        path = OUT/f'before-{name}'
        if not path.exists():
            write(path, document)
    before = {oid: copy.deepcopy(byid[oid]) for oid in TARGETS}
    boxue, lizhi = byid['boxue'], byid['lizhi']
    parts = {p['id']: p for p in boxue['parts']}
    old_low = copy.deepcopy(parts['boxue-low-front-gallery']['polygon'])
    source = {p['id']: p for p in lizhi['parts']}
    for sid, tid in PAIRS.items():
        s = source[sid]
        if tid not in parts:
            # This small lower-level end slab is required by the mirrored
            # plan. Do not copy Lizhi's source observations into Boxue.
            low = parts['boxue-low-front-gallery']
            p = dict(id=tid, name='博学北廊接低跨端板', kind='gallery-corner',
                structure='open', baseY=0, height=low['height'], floors=2,
                levels=[0, low['height']/2, low['height']],
                blueRailLevels=[low['height']/2, low['height']],
                supportEdges=[], blueRailEdges=[],
                reliability='按用户确认的两楼平面对称关系补接；非新增影像测量',
                notesZh='补低跨与北廊之间的短端板；只到两层，院落仍保持开放。')
            boxue['parts'].append(p)
            parts[tid] = p
        p = parts[tid]
        for key in GEOMETRY:
            if key in s:
                p[key] = points(s[key], mirror)
            else:
                p.pop(key, None)
        for key in TOPOLOGY:
            if key in s:
                p[key] = rename(s[key])
            else:
                p.pop(key, None)
        for key in ['connects', 'connectionTo', 'parentGalleryId']:
            if key in s:
                p[key] = rename(s[key])
        p['layoutInterpretationZh'] = ('按校友确认，以主路X=-2.519为轴参照励志楼修正平面；'
            '保留博学自身层高、南端楼梯及原观测，不将镜像形体称为实测。')
        p['layoutReferencePartId'] = sid
    boxue['courtyards'] = points(lizhi['courtyards'], mirror)
    # Retain the actual Boxue stair's shape/handedness, moving it with its
    # own low gallery rather than inventing a mirrored Lizhi stair.
    new_low = parts['boxue-low-front-gallery']['polygon']
    old_corner = [min(p[0] for p in old_low), max(p[1] for p in old_low)]
    new_corner = [min(p[0] for p in new_low), max(p[1] for p in new_low)]
    delta = [new_corner[i]-old_corner[i] for i in [0, 1]]
    landing = parts['boxue-low-front-south-stair-landing']
    for key in GEOMETRY:
        if key in landing:
            landing[key] = points(landing[key], lambda p: [round(p[i]+delta[i], 9) for i in [0, 1]])
    # Exact short return from the new low gallery's outer south corner.
    landing['blueRailPaths'][1][0] = max(new_low, key=lambda p: p[0]+p[1])[:]
    landing['layoutInterpretationZh'] = '保留博学自己的南端弧形转台，仅随本楼低跨平移。'
    # Both centered passages must follow the mirrored wing's new vertex order.
    wing = parts['boxue-west-cross-wing']
    wing['openings'][0]['axisEdgeIndex'] = 1
    index = next(i for i, p in enumerate(priors['detailOverrides'])
                 if p['partId'] == 'boxue-south-observed-parapet-edge')
    before_parapet = copy.deepcopy(priors['detailOverrides'][index])
    override = priors['detailOverrides'][index]
    # Original observed top-edge profile runs west to east. Keep that order
    # even though the interpreted mirrored polygon has reversed winding.
    wall = parts['boxue-south-wing']['polygon']
    override['facadeXZ'] = sorted([wall[2][:], wall[3][:]], key=lambda p: p[0])
    override['bilateralPolicyZh'] = '原观察线仅用于参数t和顶高；位置随用户确认的镜像南翼，西到东方向保持。'
    for oid in ['dorm-female', 'dorm-male']:
        part = byid[oid]['parts'][0]
        p = part['polygon']
        cx = (min(q[0] for q in p)+max(q[0] for q in p))/2
        cz = (min(q[1] for q in p)+max(q[1] for q in p))/2
        part['polygon'] = [[cx-26, cz-6], [cx+26, cz-6], [cx+26, cz+6], [cx-26, cz+6]]
        part['height'] = 14.2
        part['layoutInterpretationZh'] = ('用户确认两栋宿舍同尺度；统一为52×12×14.2米、四层，'
            '取原两楼估计尺寸均值的整值，绝对尺寸仍为估计，各自中心及原heightFit不改。')
    write(DATA/'reconstructed-frame.json', frame)
    write(DATA/'structure-regularization.json', priors)
    subprocess.run([sys.executable, str(ROOT/'scripts/reconstruct-entrance-access.py')], cwd=ROOT, check=True)
    frame = read('reconstructed-frame.json')
    byid = {o['id']: o for o in frame['objects']}
    marker = dict(schemaVersion=1, date='2026-10-28', axisX=AXIS,
        script='scripts/apply-bilateral-layout.py',
        authorizationZh='用户确认两教学楼平面大体对称、博学同样缺角且中间进门、两宿舍尺寸相同。',
        beforeEntities=before, beforeParapet=before_parapet,
        afterEntityDigests={oid: digest(byid[oid]) for oid in TARGETS},
        referenceEntityDigest=digest(byid['lizhi']),
        afterParapetDigest=digest(override), mirrorPairs=PAIRS,
        dormitoryCommonDimensionsMetres=[52, 12, 14.2],
        preservesRawObservations=True, preservesActualScans=True,
        qualificationZh='仅解释性楼体平面按用户记忆取对称；不反射真实扫描/点云/相机，也不宣称绝对尺度得到新测量。')
    frame[MARKER] = marker
    write(DATA/'reconstructed-frame.json', frame)
    report = {k: v for k, v in marker.items() if k not in ['beforeEntities', 'beforeParapet']}
    report['boxueStairTranslationXZ'] = delta
    report['boxueOwnHeightsPreserved'] = all(
        p['height'] == next(q['height'] for q in before['boxue']['parts'] if q['id'] == p['id'])
        for p in byid['boxue']['parts'] if p['id'] in {q['id'] for q in before['boxue']['parts']})
    write(OUT/'applied-layout.json', report)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
