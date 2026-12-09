#!/usr/bin/env python3
"""Independent spatial checks for the interpreted campus white model.

Reports contradictions without moving geometry to make checks pass. Courtyard
and lane tests protect the errors explicitly raised by the campus alumnus.
"""
from pathlib import Path
import json
import math
import numpy as np
import cv2
from structure_supplements import load_supplements

ROOT = Path(__file__).resolve().parents[1]


def area(points):
    return abs(float(cv2.contourArea(np.array(points, np.float32))))


def inside(points, polygon):
    return np.array([cv2.pointPolygonTest(np.array(polygon, np.float32), tuple(map(float, p)), False) > 0 for p in points])


def occupied_at_walking_height(points, part, height=1.65):
    """Check solid walls, preserving real ground-level openings and bridges."""
    if not part.get('baseY', 0) <= height < part.get('baseY', 0)+part['height']:
        return np.zeros(len(points), dtype=bool)
    if part.get('structure') == 'open' or part.get('openGroundFloor') or any(k in part.get('kind', '') for k in ['gallery', 'corridor', 'bridge']):
        return np.zeros(len(points), dtype=bool)
    mask=inside(points,part['polygon'])
    for opening in part.get('openings',[]):
        if height >= part.get('baseY',0)+opening['clearHeight']:
            continue
        q=np.roll(np.asarray(part['polygon']),-opening['axisEdgeIndex'],axis=0)
        a,b=opening['fractionRange']
        slot=[q[0]+(q[1]-q[0])*a,q[0]+(q[1]-q[0])*b,q[3]+(q[2]-q[3])*b,q[3]+(q[2]-q[3])*a]
        mask &= ~inside(points,slot)
    return mask


def sample_polygon(polygon, resolution=.2):
    p = np.array(polygon)
    lo, hi = p.min(0), p.max(0)
    xx, yy = np.meshgrid(np.arange(lo[0] + resolution / 2, hi[0], resolution), np.arange(lo[1] + resolution / 2, hi[1], resolution))
    candidates = np.column_stack([xx.ravel(), yy.ravel()])
    return candidates[inside(candidates, polygon)]


def sample_feature(feature, resolution=.2):
    points=sample_polygon(feature['polygon'],resolution)
    for hole in feature.get('holes',[]):
        points=points[~inside(points,hole)]
    return points


def polygon_distance(first, second):
    a, b = np.asarray(first, np.float32), np.asarray(second, np.float32)
    # Edge crossings can occur without either polygon containing a vertex.
    def cross(u, v, w):
        d, e = v - u, w - u
        return float(d[0] * e[1] - d[1] * e[0])
    for p, q in zip(a, np.roll(a, -1, axis=0)):
        for u, v in zip(b, np.roll(b, -1, axis=0)):
            if cross(p, q, u) * cross(p, q, v) < 0 and cross(u, v, p) * cross(u, v, q) < 0:
                return 0.
    distances = [cv2.pointPolygonTest(b, tuple(map(float, p)), True) for p in a]
    distances += [cv2.pointPolygonTest(a, tuple(map(float, p)), True) for p in b]
    return max(0., -max(distances))


def main():
    frame = json.loads((ROOT / 'src/data/reconstructed-frame.json').read_text())
    landmarks = json.loads((ROOT / 'src/data/reconstructed-landmarks.json').read_text())
    network_path=ROOT/'src/data/reconstructed-road-network.json'
    network=json.loads(network_path.read_text()) if network_path.exists() else {}
    superseded=set(network.get('supersededGroundFeatureIds',[]))
    extra_objects, extra_features, _ = load_supplements(frame)
    objects = frame['objects'][:] + network.get('objects',[]) + extra_objects
    by_id = {o['id']: o for o in objects}
    for p in landmarks['features']:
        entity = by_id.get(p['entityId'])
        if entity is None:
            entity = {'id': p['entityId'], 'parts': []}
            objects.append(entity)
            by_id[entity['id']] = entity
        entity['parts'].append(p)
    errors, checks = [], []
    t = frame['transform']['rawToCampus']
    rotation = np.asarray(t['rotation'])
    checks.append({'name': 'Proper similarity transform without reflection or shear',
                   'determinant': float(np.linalg.det(rotation)),
                   'orthogonalityMaximumError': float(np.max(np.abs(rotation @ rotation.T - np.eye(3))))})
    if not np.isclose(np.linalg.det(rotation), 1, atol=1e-6) or not np.allclose(rotation @ rotation.T, np.eye(3), atol=1e-6):
        errors.append('The campus transform contains reflection or shear')
    for obj in objects:
        for part in obj.get('parts', []):
            if not np.isfinite(part['polygon']).all() or not math.isfinite(part['height']) or part['height'] <= 0 or area(part['polygon']) <= .01:
                errors.append(f"Invalid geometry {obj['id']}/{part['id']}")
    # A height change or an occluder's visible cutoff must not turn one
    # continuous building into disconnected blocks. This is a footprint
    # consistency check, not evidence of doors or interior passage.
    for name in ['science', 'library']:
        parts = by_id.get(name, {}).get('parts', [])
        if not parts:
            continue
        edges = []
        for i, a in enumerate(parts):
            for j, b in enumerate(parts[:i]):
                gap = polygon_distance(a['polygon'], b['polygon'])
                if gap <= .02:
                    edges.append((i, j))
        reached = {0}
        while True:
            expanded = reached | {j if i in reached else i for i, j in edges if i in reached or j in reached}
            if expanded == reached:
                break
            reached = expanded
        detached = [p['id'] for i, p in enumerate(parts) if i not in reached]
        checks.append({'name': f'{name} continuous interpreted building footprint across roof levels',
            'partCount': len(parts), 'adjacentParts': [[parts[i]['id'], parts[j]['id']] for i, j in edges],
            'detachedParts': detached, 'qualification': 'Footprint contact only; no indoor access inferred'})
        if detached:
            errors.append(f'{name} has detached interpreted wings: {detached}; inspect roof-level occlusion before inventing an exterior gap')
    for name in ['lizhi', 'boxue']:
        obj = by_id.get(name)
        if not obj:
            errors.append(f'Missing essential U building {name}')
            continue
        high = [p for p in obj['parts'] if p.get('kind') == 'high-wing']
        low = [p for p in obj['parts'] if 'low' in p.get('kind', '')]
        if len(high) != 3:
            errors.append(f'{name} must retain three separately selectable high wings')
        if not low:
            errors.append(f'{name} must retain its lower front side')
        if high and low:
            ratio = max(p['height'] for p in low) / np.median([p['height'] for p in high])
            checks.append({'name': f'{name} low/high wing ratio', 'value': ratio})
            if not .3 < ratio < .7:
                errors.append(f'{name} front side was raised to almost the high-wing height')
        for court in obj.get('courtyards', []):
            polygon = court.get('polygon', court) if isinstance(court, dict) else court
            sampled = sample_polygon(polygon, .4)
            # A 10 cm inset avoids shared rounded boundary coordinates.
            sampled = sampled[np.array([cv2.pointPolygonTest(np.array(polygon, np.float32), tuple(map(float, p)), True) > .1 for p in sampled])]
            covered = [p['id'] for p in obj['parts'] if inside(sampled, p['polygon']).any()]
            checks.append({'name': f'{name} open courtyard', 'sampleCount': len(sampled), 'coveringParts': covered})
            if covered:
                errors.append(f'{name} courtyard covered by {covered}')
    for teaching, dorm in [('lizhi', 'dorm-male'), ('boxue', 'dorm-female')]:
        if teaching not in by_id or dorm not in by_id:
            errors.append(f'Missing independent northern building near {teaching}')
            continue
        a = np.array([q for p in by_id[teaching]['parts'] for q in p['polygon']])
        b = np.array([q for p in by_id[dorm]['parts'] for q in p['polygon']])
        lane = a[:, 1].min() - b[:, 1].max()
        checks.append({'name': f'{dorm} remains north of {teaching}, with separate lane', 'axisAlignedMinimumGapMetersApprox': float(lane)})
        if lane <= 0:
            errors.append(f'Northern building overlaps {teaching} in plan; inspect actual polygons')
    # Independent raster sample check. This detects e.g. a roof mistakenly used
    # as ground road rather than claiming exact polygon-boolean precision.
    collisions = []
    roads = [p for p in frame.get('features', []) + landmarks.get('groundFeatures', []) + extra_features if p.get('kind') in ['road', 'walkway', 'lane', 'plaza'] and p.get('polygon') and p['id']not in superseded]
    for road in roads:
        samples = sample_feature(road, .15)
        if not len(samples):
            continue
        for obj in objects:
            for part in obj.get('parts', []):
                if part.get('structure') == 'open' or part.get('openGroundFloor') or any(k in part.get('kind', '') for k in ['gallery', 'corridor', 'bridge']):
                    continue
                mask = occupied_at_walking_height(samples, part)
                count = int(mask.sum())
                if count * .15 * .15 > .3:
                    collisions.append({'road': road['id'], 'building': obj['id'], 'part': part['id'],
                                       'overlapAreaSampledMeters2': round(count * .15 * .15, 3), 'fraction': round(float(mask.mean()), 4)})
    checks.append({'name': 'Visible ground road patches against solid interpreted building volumes', 'collisions': collisions})
    if collisions:
        errors.append('Road/building conflicts remain: inspect source masks, roof height and eave/ground offsets')
    for space in landmarks.get('preservedOpenSpaces', []):
        sampled = sample_polygon(space['polygon'], .3)
        covered = []
        for obj in objects:
            for part in obj.get('parts', []):
                if part.get('structure') == 'open' or part.get('openGroundFloor') or any(k in part.get('kind', '') for k in ['gallery', 'corridor', 'bridge']):
                    continue
                count = int(inside(sampled, part['polygon']).sum())
                if count * .3 * .3 > .3:
                    covered.append({'entityId': obj['id'], 'partId': part['id'], 'areaSampledMeters2': round(count * .3 * .3, 3)})
        checks.append({'name': f"Visible open ground: {space['id']}", 'sampleCount': len(sampled), 'coveringParts': covered})
        if covered:
            errors.append(f"Visible outdoor ground was filled by a solid mass: {space['id']}")
    # Added sports/garden surfaces must use the same frame and stay clear of
    # existing building volumes. This guards roof-as-ground and frame mixups.
    new_surfaces = []
    for filename in ['reconstructed-sports.json', 'reconstructed-gardens.json', 'reconstructed-garden-b.json', 'reconstructed-main-axis.json', 'reconstructed-north-axis.json', 'reconstructed-road-network.json', 'entrance-detail-observations.json', 'reconstructed-north-sports.json']:
        path = ROOT / 'src/data' / filename
        if not path.exists():
            continue
        extra = json.loads(path.read_text())
        transform = extra['sourceTransform']
        if not np.isclose(transform['scale'], t['scale']) or not np.allclose(transform['rotation'], t['rotation']) or not np.allclose(transform['translation'], t['translation']):
            errors.append(f'{filename} uses a different coordinate frame')
        surfaces = extra.get('features', []) if 'features' in extra else [feature for garden in extra.get('gardens', []) for feature in garden['features'] if feature.get('renderByDefault') is not False]
        for feature in surfaces:
            if not feature.get('polygon') or feature['id'] in superseded:
                continue
            points = sample_feature(feature, .4)
            covering, small_boundary_contacts = [], []
            for obj in objects:
                for part in obj.get('parts', []):
                    count = int(occupied_at_walking_height(points, part).sum())
                    overlap_area=count*.16
                    detail={'entityId':obj['id'],'partId':part['id'],'coarseSampledArea':round(overlap_area,4)}
                    if .3 < overlap_area < 1.5:
                        fine=sample_feature(feature,.05)
                        overlap_area=float(occupied_at_walking_height(fine,part).sum())*.0025
                        detail['fineResolution']=.05
                    detail['sampledArea']=round(overlap_area,4)
                    if overlap_area > .3:
                        covering.append(detail)
                    elif overlap_area > 0:
                        small_boundary_contacts.append(detail)
            new_surfaces.append(dict(id=feature['id'], sampledArea=round(len(points) * .16, 2), coveringParts=covering,
                smallBoundaryContacts=small_boundary_contacts))
            if covering:
                errors.append(f"New visible surface overlaps a building: {feature['id']}")
            if feature['kind'] in ['paved-apron', 'court']:
                grass = next(f['innerPolygon'] for f in frame['features'] if f['id'] == 'observed-sports-field')
                overlap = int(inside(points, grass).sum()) * .16
                if overlap > .5:
                    errors.append(f"Sports paving overlaps the existing turf by about {overlap:.2f}m2: {feature['id']}")
    checks.append({'name': 'New observed sports and garden surfaces in the same frame', 'surfaces': new_surfaces})
    axis_files = [ROOT / 'src/data' / f for f in ['reconstructed-main-axis.json', 'reconstructed-north-axis.json']]
    if all(path.exists() for path in axis_files):
        main_axis, north_axis = [json.loads(path.read_text()) for path in axis_files]
        axis_roads = [f for d in [main_axis, north_axis] for f in d['features'] if f['kind'] == 'road']
        connections = [(i, j) for i, first in enumerate(axis_roads) for j, second in enumerate(axis_roads[:i])
                       if polygon_distance(first['polygon'], second['polygon']) <= .04]
        reached = {0}
        while True:
            expanded = reached | {j if i in reached else i for i, j in connections if i in reached or j in reached}
            if expanded == reached:
                break
            reached = expanded
        detached = [f['id'] for i, f in enumerate(axis_roads) if i not in reached]
        checks.append(dict(name='Continuous main axis and northern junction surfaces', roadCount=len(axis_roads),
            maximumJoinTolerance=.04, detachedRoadIds=detached))
        if detached:
            errors.append(f'Disconnected main-axis road surfaces: {detached}')
        for side in ['west', 'east']:
            delta = np.linalg.norm(np.asarray(main_axis['connectionEndpoints']['north'][side]) - north_axis['connectionEndpoints'][side]['point'])
            if delta > .01:
                errors.append(f'North/main road {side} interface differs by {delta:.3f}m')
    report = {'schemaVersion': 1, 'status': 'passed' if not errors else 'needs-review',
              'qualification': 'Semantic and numeric consistency checks only; source reprojections and held-out controls remain necessary, metric scale is approximate.',
              'objectCount': len(objects), 'partCount': sum(len(o.get('parts', [])) for o in objects), 'checks': checks, 'errors': errors}
    path = ROOT / 'artifacts/structure-review/spatial-integrity.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
