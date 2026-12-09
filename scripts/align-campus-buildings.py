#!/usr/bin/env python3
"""Align interpreted building groups to the canonical campus X/Z axes.

This is an explicitly authorised layout interpretation, not a correction to
camera registration, measured observations, true scan coordinates or source
pixels. Each building moves by one proper rigid rotation about its existing
plan bounding-box centre; the gate group rotates about its existing anchor.

Run with the project Python environment, which is also used to regenerate the
two teaching-portal paving features:
 /data/miniconda3/envs/da3/bin/python scripts/align-campus-buildings.py
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / 'artifacts/arterial-straightening/buildings'
DATA = ROOT / 'src/data'
FILES = ['reconstructed-frame.json', 'reconstructed-north-sports.json',
         'entrance-detail-observations.json', 'structure-regularization.json',
         'reconstructed-entrance-access.json']
ENTITY_ANCHORS = {
    'boxue': 'boxue-north-wing', 'lizhi': 'lizhi-north-wing',
    'dorm-female': 'dorm-female-main', 'dorm-male': 'dorm-male-main',
    'chaoyue': 'chaoyue-main', 'shiben': 'shiben-main',
}
LIVE_PART_KEYS = ['polygon', 'holes', 'supports', 'blueRailPaths', 'railPaths']
RAW_KEYS = {'sourcePixels', 'outlinePixels', 'fitPolygons', 'tracedPolygon',
            'heightFit', 'measurementEvidence', 'rotationObserved',
            'rectification', 'localRefinement', 'sourceObservations',
            'observations', 'localToCampus', 'actualLocalModel', 'sourceTransform'}
POLICY_ZH = ('按用户确认的方正楼体与笔直主路关系，对解释性楼体作整组刚性转正；'
             '保留平面旋转中心、尺寸、层数和高度。原像点、实际轨迹、扫描与SfM坐标不改，'
             '这不是新增测绘或相机标定。')


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    if path.exists() and path.read_text() == text:
        return
    temporary = path.with_name(path.name + '.axis-alignment.tmp')
    temporary.write_text(text)
    temporary.replace(path)


def raw_values(value, prefix=''):
    result = {}
    if isinstance(value, dict):
        for key, item in value.items():
            path = f'{prefix}/{key}'
            if key in RAW_KEYS:
                result[path] = item
            else:
                result.update(raw_values(item, path))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            result.update(raw_values(item, f'{prefix}/{i}'))
    return result


def axis_angle(polygon):
    a, b = polygon[:2]
    angle = math.atan2(b[1] - a[1], b[0] - a[0])
    return (angle + math.pi / 4) % (math.pi / 2) - math.pi / 4


def centre_of_parts(parts):
    points = [point for part in parts for point in part['polygon']]
    return [(min(p[i] for p in points) + max(p[i] for p in points)) / 2 for i in [0, 1]]


def matrix_for(pivot, radians):
    c, s = math.cos(radians), math.sin(radians)
    x, z = pivot
    return [[c, -s, x - c*x + s*z], [s, c, z - s*x - c*z], [0., 0., 1.]]


def rotate(point, matrix):
    x, z = point
    return [round(matrix[0][0]*x + matrix[0][1]*z + matrix[0][2], 9),
            round(matrix[1][0]*x + matrix[1][1]*z + matrix[1][2], 9)]


def nested_points(value, matrix):
    if isinstance(value, list):
        if len(value) == 2 and all(isinstance(v, (float, int)) and not isinstance(v, bool) for v in value):
            return rotate(value, matrix)
        return [nested_points(item, matrix) for item in value]
    if isinstance(value, dict):
        result = copy.deepcopy(value)
        for key in ['polygon', 'path', 'points']:
            if key in result:
                result[key] = nested_points(result[key], matrix)
        return result
    return value


def rotate_position(position, matrix):
    if len(position) == 2:
        return rotate(position, matrix)
    x, z = rotate([position[0], position[2]], matrix)
    return [x, position[1], z]


def rotate_entity(entity, matrix):
    for part in entity['parts']:
        for key in LIVE_PART_KEYS:
            if key in part:
                part[key] = nested_points(part[key], matrix)
        if 'position' in part:
            part['position'] = rotate_position(part['position'], matrix)
    for court in entity.get('courtyards', []):
        if isinstance(court, dict):
            court['polygon'] = nested_points(court['polygon'], matrix)
            if 'holes' in court:
                court['holes'] = nested_points(court['holes'], matrix)
        else:
            court[:] = nested_points(court, matrix)
    if 'position' in entity:
        entity['position'] = rotate_position(entity['position'], matrix)


def live_geometry(entity):
    result = {'parts': [{key: copy.deepcopy(part[key]) for key in ['id', *LIVE_PART_KEYS,
              'baseY', 'height', 'floors', 'levels', 'blueRailLevels', 'openings'] if key in part}
                        for part in entity['parts']], 'courtyards': entity.get('courtyards', [])}
    if 'position' in entity:
        result['position'] = entity['position']
    return result


def validate_rigid(before, after, matrix):
    max_point_error, max_edge_error, max_height_error = 0., 0., 0.
    for old, new in zip(before['parts'], after['parts']):
        if old['id'] != new['id']:
            raise ValueError('Semantic part order changed')
        for key in ['height', 'baseY', 'floors', 'levels', 'blueRailLevels', 'openings']:
            if old.get(key) != new.get(key):
                raise ValueError(f'{old["id"]}: nonplan field changed: {key}')
        for p, q in zip(old['polygon'], new['polygon']):
            expected = rotate(p, matrix)
            max_point_error = max(max_point_error, math.dist(expected, q))
        for i, p in enumerate(old['polygon']):
            j = (i + 1) % len(old['polygon'])
            max_edge_error = max(max_edge_error, abs(math.dist(p, old['polygon'][j]) - math.dist(new['polygon'][i], new['polygon'][j])))
        max_height_error = max(max_height_error, abs(old['height'] - new['height']))
    if max_edge_error > 3e-8 or max_point_error > 3e-8 or max_height_error:
        raise ValueError('Rigid/height preservation failed')
    return {'maximumXZMatrixResidualMetres': max_point_error,
            'maximumPartEdgeLengthChangeMetres': max_edge_error,
            'maximumHeightChangeMetres': max_height_error,
            'semanticPartIdsPreserved': True}


def align_entity(entity, anchor_part, source_name):
    part = next(p for p in entity['parts'] if p['id'] == anchor_part)
    radians = -axis_angle(part['polygon'])
    if 'canonicalAxisAlignment' in entity:
        if abs(math.degrees(radians)) > .02:
            raise ValueError(f'{entity["id"]} already marked aligned but now rotated; inspect source regeneration')
        return entity['canonicalAxisAlignment'], False
    pivot = centre_of_parts(entity['parts'])
    matrix = matrix_for(pivot, radians)
    before = copy.deepcopy(entity)
    rotate_entity(entity, matrix)
    check = validate_rigid(before, entity, matrix)
    row = {'schemaVersion': 1, 'entityId': entity['id'], 'sourceFile': f'src/data/{source_name}',
           'snapshotFile': f'artifacts/arterial-straightening/buildings/before-{source_name}',
           'anchorPartId': anchor_part, 'pivotXZ': pivot,
           'rotationDegreesXZ': math.degrees(radians), 'rotationRadiansXZ': radians,
           'threeObjectRotationYEquivalentDegrees': -math.degrees(radians),
           'matrixXZHomogeneous': matrix, 'matrixDeterminant': 1.,
           'beforeGeometry': live_geometry(before), 'afterGeometry': live_geometry(entity),
           'validation': check, 'interpretationZh': POLICY_ZH,
           'sourceMeasurementsChanged': False, 'applyObject3DRotationAgain': False}
    entity['canonicalAxisAlignment'] = row
    return row, True


def horizontal_geometry(entity):
    """Only live horizontal geometry; intentionally excludes heights/fractions."""
    result = {'parts': [], 'courtyards': []}
    for part in entity['parts']:
        row = {'id': part['id']}
        for key in LIVE_PART_KEYS:
            if key in part:
                row[key] = copy.deepcopy(part[key])
        result['parts'].append(row)
    if 'courtyards' in entity:
        result['courtyards'] = []
        for court in entity['courtyards']:
            if isinstance(court, dict):
                result['courtyards'].append({key: copy.deepcopy(court[key])
                    for key in ['polygon', 'holes', 'supports'] if key in court})
            else:
                result['courtyards'].append(copy.deepcopy(court))
    if 'position' in entity:
        p = entity['position']
        result['positionXZ'] = [p[0], p[2]] if len(p) == 3 else copy.deepcopy(p)
    return result


def assert_geometry_matches(actual, expected, path='', tolerance=1e-7):
    """Strict keys/topology and absolute coordinate tolerance, never relative."""
    if isinstance(actual, dict) and isinstance(expected, dict):
        if set(actual) != set(expected):
            raise ValueError(f'{path}: current live geometry fields differ from recorded afterGeometry')
        for key in actual:
            assert_geometry_matches(actual[key], expected[key], f'{path}/{key}', tolerance)
    elif isinstance(actual, list) and isinstance(expected, list):
        if len(actual) != len(expected):
            raise ValueError(f'{path}: live geometry topology/point count changed')
        for i, (a, b) in enumerate(zip(actual, expected)):
            assert_geometry_matches(a, b, f'{path}/{i}', tolerance)
    elif (isinstance(actual, (int, float)) and not isinstance(actual, bool)
          and isinstance(expected, (int, float)) and not isinstance(expected, bool)):
        if not math.isfinite(actual) or not math.isfinite(expected) or abs(actual - expected) > tolerance:
            raise ValueError(f'{path}: live coordinate differs from recorded canonical result: {actual} vs {expected}')
    elif actual != expected:
        raise ValueError(f'{path}: live geometry identity/value changed')


def restore_horizontal_fields(entity, before_geometry):
    """Restore live plan fields only, preserving today's non-plan fields."""
    originals = {part['id']: part for part in before_geometry['parts']}
    if set(originals) != {part['id'] for part in entity['parts']}:
        raise ValueError('Before geometry part identities differ; refusing partial restore')
    for part in entity['parts']:
        original = originals[part['id']]
        for key in LIVE_PART_KEYS:
            if key in original:
                part[key] = copy.deepcopy(original[key])
            else:
                part.pop(key, None)
    if 'courtyards' in before_geometry:
        old_courts = before_geometry['courtyards']
        if len(entity.get('courtyards', [])) != len(old_courts):
            raise ValueError('Courtyard topology differs from recorded before geometry')
        for i, (court, previous) in enumerate(zip(entity.get('courtyards', []), old_courts)):
            if isinstance(court, dict) and isinstance(previous, dict):
                for key in ['polygon', 'holes', 'supports']:
                    if key in previous:
                        court[key] = copy.deepcopy(previous[key])
                    else:
                        court.pop(key, None)
            elif isinstance(court, list) and isinstance(previous, list):
                entity['courtyards'][i] = copy.deepcopy(previous)
            else:
                raise ValueError('Courtyard representation type changed')
    if 'position' in before_geometry and 'position' in entity:
        old = before_geometry['position']
        if len(old) == 3 and len(entity['position']) == 3:
            entity['position'] = [old[0], entity['position'][1], old[2]]
        elif len(old) == 2 and len(entity['position']) == 2:
            entity['position'] = copy.deepcopy(old)
        else:
            raise ValueError('Label position dimensionality changed')


def prepare_legacy_regularization():
    """Reversibly expose the legacy six-building baseline, guarded as a group.

    This does not weaken or modify the older regularizer's own baseline guard.
    North white/gate files and every non-horizontal property stay untouched.
    """
    path = DATA/'reconstructed-frame.json'
    frame = json.loads(path.read_text())
    before = copy.deepcopy(frame)
    plans = []
    # Validate every selected entity BEFORE restoring any or saving the file.
    for entity in frame['objects']:
        if entity['id'] not in ENTITY_ANCHORS or 'canonicalAxisAlignment' not in entity:
            continue
        marker = entity['canonicalAxisAlignment']
        if marker.get('entityId') != entity['id']:
            raise ValueError(f'{entity["id"]}: alignment marker identity mismatch')
        expected = marker.get('afterGeometry')
        original = marker.get('beforeGeometry')
        if not expected or not original:
            raise ValueError(f'{entity["id"]}: alignment record lacks before/after geometry')
        assert_geometry_matches(horizontal_geometry(entity), horizontal_geometry(expected), entity['id'])
        plans.append((entity, marker))
    raw_before = digest(raw_values(frame))
    for entity, marker in plans:
        restore_horizontal_fields(entity, marker['beforeGeometry'])
        del entity['canonicalAxisAlignment']
        assert_geometry_matches(horizontal_geometry(entity), horizontal_geometry(marker['beforeGeometry']), entity['id'])
    if digest(raw_values(frame)) != raw_before:
        raise ValueError('Original measurement data changed during legacy preparation')
    # Independently compare all fields outside the authorised horizontal fields
    # and marker, including heights, storeys, openings and current annotations.
    current_by_id = {o['id']: o for o in frame['objects']}
    for original_entity in before['objects']:
        entity = current_by_id[original_entity['id']]
        a, b = copy.deepcopy(original_entity), copy.deepcopy(entity)
        a.pop('canonicalAxisAlignment', None)
        b.pop('canonicalAxisAlignment', None)
        for item in [a, b]:
            for part in item.get('parts', []):
                for key in LIVE_PART_KEYS:
                    part.pop(key, None)
            for court in item.get('courtyards', []):
                if isinstance(court, dict):
                    for key in ['polygon', 'holes', 'supports']:
                        court.pop(key, None)
                elif isinstance(court, list):
                    court.clear()
            if 'position' in item:
                p = item['position']
                item['position'] = [None, p[1], None] if len(p) == 3 else [None, None]
        if a != b:
            raise ValueError(f'{entity["id"]}: non-horizontal/current metadata changed')
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    input_sha = file_sha(path)
    snapshot = ARCHIVE/f'prepare-legacy-input-frame-{input_sha[:12]}.json'
    if plans and not snapshot.exists():
        shutil.copy2(path, snapshot)
    if plans:
        dump(path, frame)
    report = {'schemaVersion': 1, 'status': 'prepared-for-legacy-regularization',
              'inputFrameSha256': input_sha, 'outputFrameSha256': file_sha(path),
              'inputSnapshot': str(snapshot.relative_to(ROOT)) if plans else None,
              'restoredEntityIds': [entity['id'] for entity, marker in plans],
              'restoredFields': LIVE_PART_KEYS + ['courtyards horizontal geometry', 'position XZ when recorded'],
              'absoluteGuardToleranceMetres': 1e-7,
              'allCurrentLiveFieldsMatchedRecordedAfterGeometry': True,
              'originalMeasurementsAndNonHorizontalFieldsUnchanged': True,
              'openingFractionsHeightsAndCurrentMetadataPreserved': True,
              'northWhiteAndGateNotRestored': True, 'legacyBaselineGuardModified': False,
              'portalRegenerationRun': False,
              'notesZh': '仅为已授权旧规整器准备原水平几何；旧guard继续独立拒绝其它基线。后续需运行普通align模式回到最终canonical布局。'}
    dump(ARCHIVE/'prepare-legacy-report.json', report)
    print(json.dumps(report, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--skip-portal-regeneration', action='store_true')
    parser.add_argument('--prepare-legacy-regularization', action='store_true',
                        help='Strictly restore six frame entities from their own recorded before geometry before the protected legacy pass')
    args = parser.parse_args()
    if args.prepare_legacy_regularization:
        prepare_legacy_regularization()
        return
    documents = {name: json.loads((DATA/name).read_text()) for name in FILES}
    originals = copy.deepcopy(documents)
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    manifest_path = ARCHIVE/'before-sources.json'
    if not manifest_path.exists():
        sources = {}
        for name in FILES:
            source, target = DATA/name, ARCHIVE/f'before-{name}'
            if target.exists() and file_sha(target) != file_sha(source):
                raise ValueError(f'Untracked pre-existing archive differs: {target}')
            if not target.exists():
                shutil.copy2(source, target)
            sources[f'src/data/{name}'] = {'sha256': file_sha(target), 'bytes': target.stat().st_size,
                                         'snapshot': str(target.relative_to(ROOT))}
        dump(manifest_path, {'schemaVersion': 1, 'files': sources, 'sourcePolicyZh': POLICY_ZH})
    frame = documents['reconstructed-frame.json']
    north = documents['reconstructed-north-sports.json']
    gate = documents['entrance-detail-observations.json']
    priors = documents['structure-regularization.json']
    raw_before = {name: digest(raw_values(document)) for name, document in documents.items()
                  if name != 'structure-regularization.json'}
    reports, applied_ids = [], []
    for entity in frame['objects']:
        if entity['id'] not in ENTITY_ANCHORS:
            continue
        row, changed = align_entity(entity, ENTITY_ANCHORS[entity['id']], 'reconstructed-frame.json')
        reports.append(row)
        if changed:
            applied_ids.append(entity['id'])
    white = next(o for o in north['objects'] if o['id'] == 'north-sports-white-building')
    row, changed = align_entity(white, 'north-white-main', 'reconstructed-north-sports.json')
    reports.append(row)
    if changed:
        applied_ids.append(white['id'])
        matrix = row['matrixXZHomogeneous']
        for facade in north['facades']:
            if facade['partId'] in {p['id'] for p in white['parts']} and 'endpoints' in facade:
                facade['endpoints'] = nested_points(facade['endpoints'], matrix)
    # The parapet renderer must evaluate the old observed point's relative t on
    # the pre-alignment facade, then place it on the corresponding new facade.
    # Root maintains that renderer; measured Y and observedTopEdge stay raw.
    boxue = next(o for o in frame['objects'] if o['id'] == 'boxue')
    wall = next(p for p in boxue['parts'] if p['id'] == 'boxue-south-wing')
    for override in priors['detailOverrides']:
        if override['partId'] != 'boxue-south-observed-parapet-edge':
            continue
        override.setdefault('sourceFacadeXZ', copy.deepcopy(override['facadeXZ']))
        override['facadeXZ'] = [copy.deepcopy(wall['polygon'][3]), copy.deepcopy(wall['polygon'][2])]
        override['canonicalAxisPolicyZh'] = ('sourceFacadeXZ只用于原观察点相对参数t，facadeXZ为转正后墙边；'
                                           '原观测顶高、轨迹与真实扫描不改。')
    # Gate parts and decorations share this local placement. Their localBox
    # remains unchanged; all world footprints/label points rotate about anchor.
    gate_marker = gate.get('canonicalAxisAlignment')
    if not gate_marker:
        pivot = gate['placement']['anchorXZ']
        radians = gate['placement']['rotationY']
        matrix = matrix_for(pivot, radians)
        before = copy.deepcopy(gate['objects'])
        for entity in gate['objects']:
            rotate_entity(entity, matrix)
        for part in gate.get('detailCollisionParts', []):
            for key in LIVE_PART_KEYS:
                if key in part:
                    part[key] = nested_points(part[key], matrix)
            if 'position' in part:
                part['position'] = rotate_position(part['position'], matrix)
        gate['placement']['rotationY'] = 0.
        gate['placement']['localRightDirectionXZ'] = [1., 0.]
        gate['placement']['localInsideDirectionXZ'] = [0., 1.]
        validation = [validate_rigid(a, b, matrix) for a, b in zip(before, gate['objects'])]
        gate_marker = {'schemaVersion': 1, 'entityId': 'entrance-group', 'pivotXZ': pivot,
                       'rotationRadiansXZ': radians, 'rotationDegreesXZ': math.degrees(radians),
                       'matrixXZHomogeneous': matrix, 'matrixDeterminant': 1.,
                       'beforeGeometry': [live_geometry(o) for o in before],
                       'afterGeometry': [live_geometry(o) for o in gate['objects']],
                       'labelsAndDetailCollisionPartsRotated': True, 'localBoxDimensionsUnchanged': True,
                       'sourceObservationsUnchanged': True, 'validation': validation,
                       'interpretationZh': POLICY_ZH, 'applyObject3DRotationAgain': False}
        gate['canonicalAxisAlignment'] = gate_marker
        applied_ids.append('entrance-group')
    elif gate['placement']['rotationY'] != 0 or gate['placement']['localRightDirectionXZ'] != [1., 0.] or gate['placement']['localInsideDirectionXZ'] != [0., 1.]:
        raise ValueError('Gate placement marker and live local frame disagree')
    reports.append(gate_marker)
    # Ensure original photographic/sparse measurements were never rotated.
    for name, previous in raw_before.items():
        if digest(raw_values(documents[name])) != previous:
            raise ValueError(f'Original observations were changed: {name}')
    changed_files = []
    for name in FILES:
        if documents[name] != originals[name]:
            dump(DATA/name, documents[name])
            changed_files.append(name)
    if not args.skip_portal_regeneration:
        subprocess.run([sys.executable, str(ROOT/'scripts/reconstruct-entrance-access.py')], cwd=ROOT, check=True)
    report = {'schemaVersion': 1, 'status': 'applied-interpreted-building-axis-alignment',
              'policyZh': POLICY_ZH, 'referenceAxes': {'x': 'east-west', 'z': 'north-south'},
              'mainRoadCentreX': -2.519, 'roadWidthReferenceOnly': 7.5,
              'sourceTransformUnchanged': True, 'originalObservationFingerprintsUnchanged': True,
              'objects': reports,
              'notRotated': [{'id': 'student-dining', 'reasonZh': '主厅已共轴，圆筒真实弧形保留。'},
                             {'id': 'library/science/lab/boundary-low', 'reasonZh': '本轮不改这些既有方正主体或真实弧面。'},
                             {'id': 'true-scans/SfM/sourcePixels', 'reasonZh': '真实观测与相机仍原坐标；本轮只规整解释性布局。'}],
              'derivedDetails': {'boxueParapet': 'sourceFacadeXZ -> relative t -> new facadeXZ; measured Y unchanged',
                                 'teachingPortals': 'regenerated from current wing and courtyard geometry',
                                 'gate': 'parts and label points rotated; placement/decorations canonical axes; localBox dimensions unchanged'},
              'sourceFilesAfter': {name: {'sha256': file_sha(DATA/name), 'bytes': (DATA/name).stat().st_size} for name in FILES},
              'limitationsZh': ['转正是用户明确允许的布局解释，既非多视图相机校准，也不意味着校园每楼绝对平行已测量。',
                                '位置控制点为每栋修改前整体包围盒平面中心；门区例外沿既有anchor整体旋转。',
                                '原三位小数描边的微小不等边差保留；不额外拉伸、补隐藏面或改变尺寸以造绝对精度。',
                                '道路/接口/绿地依赖由root另行处理；本脚本不写main-axis/north-axis/north-access/sports-access/road-network或任何JS/Blend/public。']}
    dump(ARCHIVE/'alignment-report.json', report)
    print(json.dumps({'appliedEntitiesThisRun': applied_ids, 'changedOwnedFilesThisRun': changed_files,
                      'report': str((ARCHIVE/'alignment-report.json').relative_to(ROOT)),
                      'rotationsDegreesXZ': {row['entityId']: row['rotationDegreesXZ'] for row in reports}}, ensure_ascii=False))


if __name__ == '__main__':
    main()
