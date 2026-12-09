#!/usr/bin/env python3
"""One straight avenue with shared curb/footway edges and a preserved star island.

This is an editable layout interpretation authorized by the user, not a change
to source cameras, reconstructed tracks, building footprints or Blender files.
"""
from pathlib import Path
import copy
import json
import subprocess
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '.tools/python'))
from shapely.geometry import Polygon
from shapely.ops import unary_union

CENTER_X = -2.519
WIDTH = 7.5
WALK_WIDTH = 2.7
ISLAND_WIDTH = 13.1
CROSS_Z = -34.6
CROSS_WIDTH = 5.8
REVIEW = ROOT / 'reference/spatial-layout/arterial-straightening'


def read(name):
    return json.loads((ROOT / 'src/data' / name).read_text())


def save(name, data):
    path = ROOT / 'src/data' / name
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def rounded(points):
    return np.round(points, 6).tolist()


def band(zs, west, east):
    zs = np.asarray(zs, float)
    a = np.c_[np.broadcast_to(west, zs.shape), zs]
    b = np.c_[np.broadcast_to(east, zs.shape), zs]
    return rounded(np.r_[a, b[::-1]])


def main():
    REVIEW.mkdir(parents=True, exist_ok=True)
    main_axis = read('reconstructed-main-axis.json')
    north = read('reconstructed-north-axis.json')
    sports = read('reconstructed-sports-access.json')
    entrance = read('entrance-detail-observations.json')
    assert main_axis['sourceTransform'] == north['sourceTransform'] == entrance['sourceTransform']
    main_axis['features'] = [f for f in main_axis['features'] if not f.get('arterialGenerated')
                             and f['id'] != 'main-axis-west-sidewalk-south-of-sports-crossing']
    north['features'] = [f for f in north['features'] if not f.get('arterialGenerated')]
    by_main = {f['id']: f for f in main_axis['features']}
    by_north = {f['id']: f for f in north['features']}
    west, east = CENTER_X - WIDTH / 2, CENTER_X + WIDTH / 2
    start_z = -95.8
    end_z = float(main_axis['connectionEndpoints']['south']['west'][1])
    island = next(o for o in north['candidates'] if o['id'] == 'future-star-base')
    cx, cz = island['center']
    radius = island['radius'] + .06
    island_north, island_south = cz - radius, cz + radius
    widening_start = -48.0
    main_start = -22.0
    star_width = lambda z: np.interp(np.asarray(z, float),
        [start_z, widening_start, island_north, island_south, main_start],
        [WIDTH, WIDTH, ISLAND_WIDTH, ISLAND_WIDTH, WIDTH])
    road_edge = lambda side, z: CENTER_X + (-.5 if side == 'west' else .5) * star_width(z)
    levels = np.array([start_z, -90.9, -88.692, widening_start, island_north, island_south, main_start])
    metadata = dict(date='2026-10-28', userRequestZh='网页优先，主干道路搞直；本轮不更新Blender。',
        centerlineXZ=[[CENTER_X, start_z], [CENTER_X, end_z]],
        constantAvenueWidth=WIDTH, footwayWidth=WALK_WIDTH,
        islandCenterPreserved=island['center'], islandRadiusPreserved=island['radius'],
        islandLocalOuterWidth=ISLAND_WIDTH, dimensionStatus='Photo-informed layout estimates, not a survey')

    def set_polygon(feature, points, note):
        feature['polygon'] = rounded(points)
        feature.pop('holes', None)
        feature['notesZh'] = note
        feature['arterialRegularization'] = '2026-10-28-shared-straight-axis'
        if feature.get('kind') == 'road': feature['surfaceY'] = .065

    set_polygon(by_main['main-axis-continuous-carriageway'], band([main_start, end_z], west, east),
        '主大道采用与北门、星台和科学馆共同方向的一条直轴，车道约7.5米；与步道及路牙共用边线，原像点另存。')
    # The threshold and north straight section use exactly the same axis.
    for ident, zs in [('north-gate-road', [start_z, -90.9]),
                      ('gate-road-short-transition', [-90.9, -88.692]),
                      ('north-axis-road', [-88.692, widening_start])]:
        set_polygon(by_north[ident], band(zs, west, east), '门内主车道与全长大道共线，约7.5米宽，柱脚和门房位置保留。')
    set_polygon(by_north['star-road-north-approach'],
        band([widening_start, island_north], road_edge('west', [widening_start, island_north]), road_edge('east', [widening_start, island_north])),
        '星台北侧一次直线渐宽，两侧外边无多余折点；纵向中轴不变，保留绕台用途。')
    set_polygon(by_north['star-road-south-approach'],
        band([island_south, main_start], road_edge('west', [island_south, main_start]), road_edge('east', [island_south, main_start])),
        '星台南侧以一段直边渐收接主大道，车道、步道与路牙同时生成，不再出现旧分界的楔形错缝。')
    z = np.linspace(island_north, island_south, 65)
    dx = np.sqrt(np.maximum(0, radius ** 2 - (z - cz) ** 2))
    set_polygon(by_north['star-road-east-bypass'], band(z, cx + dx, road_edge('east', z)),
        '星台东侧保留内缘圆弧，外缘沿直轴平行；石台脚缘外留6厘米建模分缝，不铺入石台。')
    set_polygon(by_north['star-road-west-bypass'], band(z, road_edge('west', z), cx - dx),
        '星台西侧保留内缘圆弧，外缘沿直轴平行；石台本体、位置和半径未改。')

    # Footways follow the same outer road edges, including the star junction.
    # Crossing strips and entrance footings are actual holes, never hidden
    # under a solid pavement or a kerbstone.
    cross_north, cross_south = CROSS_Z - CROSS_WIDTH / 2, CROSS_Z + CROSS_WIDTH / 2
    cuts = unary_union([Polygon(p['polygon']) for o in entrance['objects'] for p in o['parts']
                        if p.get('baseY', 0) < .2 and p['height'] > .05])
    for side, sign in [('west', -1), ('east', 1)]:
        original = by_north[f'north-{side}-brick-walk']
        for index, (lo, hi) in enumerate([(start_z, cross_north), (cross_south, main_start)]):
            zz = np.r_[lo, levels[(levels > lo) & (levels < hi)], hi]
            edge = road_edge(side, zz)
            outline = band(zz, np.minimum(edge, edge + sign * WALK_WIDTH), np.maximum(edge, edge + sign * WALK_WIDTH))
            shape = Polygon(outline).difference(cuts)
            if shape.geom_type != 'Polygon' or not shape.is_valid:
                raise ValueError(f'Entrance/crossing leaves disconnected {side} paving')
            feature = original if index == 0 else copy.deepcopy(original)
            if index:
                feature['id'] = f'north-{side}-brick-walk-south-of-dorm-crossing'
                feature['name'] = f'宿舍横路以南{side}侧砖步道'
                feature['arterialGenerated'] = True
                north['features'].append(feature)
            feature['polygon'] = [list(v) for v in list(shape.exterior.coords)[:-1]]
            feature['holes'] = [[list(v) for v in list(r.coords)[:-1]] for r in shape.interiors]
            feature['notesZh'] = '与主车道共边的连续砖步道，宿舍横路留口、石座占地留孔；两端直接接同侧步道。'
            feature['surfaceY'] = .16
    # These old tiny bridge patches are superseded by continuous shared edges.
    obsolete = {'north-interface-east-walk', 'north-interface-west-walk'}
    north['features'] = [f for f in north['features'] if f['id'] not in obsolete]
    north['arterialSupersededFeatureIds'] = sorted(obsolete)

    for side, sign in [('west', -1), ('east', 1)]:
        edge = west if side == 'west' else east
        original = by_main[f'main-axis-{side}-sidewalk']
        ranges = [(main_start, 49.0), (53.0, end_z)] if side == 'west' else [(main_start, end_z)]
        for index, (lo, hi) in enumerate(ranges):
            feature = original if index == 0 else copy.deepcopy(original)
            if index:
                feature['id'] = 'main-axis-west-sidewalk-south-of-sports-crossing'
                feature['arterialGenerated'] = True
                main_axis['features'].append(feature)
            set_polygon(feature, band([lo, hi], min(edge, edge + sign * WALK_WIDTH), max(edge, edge + sign * WALK_WIDTH)),
                '主大道两侧约2.7米直砖带，与车道边线一致；西侧体育横路处保持车行开口。')

    # Entry branches meet the current interpreted building, including any
    # user-authorized rigid alignment of that entire building group.
    frame = read('reconstructed-frame.json')
    building_parts = {p['id']: p for o in frame['objects'] for p in o.get('parts', [])}
    door_openings = {'west': [], 'east': []}
    for f in main_axis['features']:
        if not f['id'].endswith('-pedestrian-approach'):
            continue
        outline = np.asarray(building_parts[f['sourcePartId']]['polygon'])
        side = 'west' if outline[:, 0].mean() < CENTER_X else 'east'
        edge = west if side == 'west' else east
        candidates = [(a,b)for a,b in zip(outline,np.roll(outline,-1,axis=0))if abs(b[1]-a[1])>abs(b[0]-a[0])]
        a,b=(max if side=='west'else min)(candidates,key=lambda pair:(pair[0][0]+pair[1][0])/2)
        za,zb=(a[1]+b[1])/2-1.5,(a[1]+b[1])/2+1.5
        direction=-1 if side=='west'else 1
        finish=lambda z:float(a[0]+(z-a[1])*(b[0]-a[0])/(b[1]-a[1])-direction*.7)
        f['polygon'] = [[edge,za],[finish(za),za],[finish(zb),zb],[edge,zb]]
        f['notesZh'] = '按当前整栋规整后的门洞墙线接近，保留约0.7米前缘估计；大道端与直车道/砖带共边，路牙留步行接入口。'
        f['surfaceY'] = .16
        door_openings[side].append((za,zb,f['id']))

    def curb_segments(features, template, side, lo, hi, openings, edge_function, nodes):
        intervals = [(a, b, ident) for a, b, ident in sorted(openings) if b > lo and a < hi]
        remaining = []; cursor = lo
        for a, b, _ in intervals:
            if cursor < a: remaining.append((cursor, min(a, hi)))
            cursor = max(cursor, b)
        if cursor < hi: remaining.append((cursor, hi))
        for index, (a, b) in enumerate(remaining):
            feature = copy.deepcopy(template)
            if index:
                feature['id'] = f'{template["id"]}-straight-section-{index+1}'
                feature['arterialGenerated'] = True
            zz = np.r_[a, nodes[(nodes > a) & (nodes < b)], b]
            feature['polyline'] = rounded(np.c_[edge_function(zz), zz])
            feature['notesZh'] = '与车道/步道共线的路牙；横路或门前步行接带留口。'
            features.append(feature)

    main_templates = {s: copy.deepcopy(by_main[f'main-axis-{s}-curb']) for s in ['west', 'east']}
    north_templates = {s: copy.deepcopy(by_north[f'north-{s}-observed-curb']) for s in ['west', 'east']}
    main_axis['features'] = [f for f in main_axis['features'] if f.get('kind') != 'curb']
    north['features'] = [f for f in north['features'] if f.get('kind') != 'curb']
    for side, value in [('west', west), ('east', east)]:
        openings = door_openings[side] + ([(49., 53., 'sports-crossroad')] if side == 'west' else [])
        curb_segments(main_axis['features'], main_templates[side], side, main_start, end_z, openings,
                      lambda zz, value=value: np.full(len(zz), value), np.array([main_start, end_z]))
        curb_segments(north['features'], north_templates[side], side, -88.692, main_start,
                      [(cross_north, cross_south, 'dorm-crossroad')], lambda zz, side=side: road_edge(side, zz), levels)
        gate_curb = copy.deepcopy(by_north[f'gate-{side}-observed-curb'])
        gate_curb['polyline'] = [[value, start_z], [value, -88.692]]
        gate_curb['notesZh'] = '校门前段路牙与整条大道共线，原门体及路缘观测保留在来源记录。'
        north['features'].append(gate_curb)
    cross = next(f for f in sports['features'] if f['id'] == 'sports-shiben-south-main-axis-crossroad')
    p = np.asarray(cross['polygon']); p[p[:, 0] > -20, 0] = west
    cross['polygon'] = rounded(p)
    cross['notesZh'] += ' 2026-10-28靠主大道端延到新直车道共边，保留Z49–53路牙开口。' if '2026-10-28' not in cross['notesZh'] else ''
    main_axis['fitBySide'] = {'west': [west, 0], 'east': [east, 0]}
    main_axis['widthRangeEstimated'] = [WIDTH, WIDTH]
    main_axis['connectionEndpoints'] = {key: {s: [v, z] for s, v in [('west', west), ('east', east)]}
                                       for key, z in [('north', main_start), ('south', end_z)]}
    for side, value in [('west', west), ('east', east)]:
        north['connectionEndpoints'][side]['point'] = [value, main_start]
    north['connectionEndpoints']['adjustmentPolicy'] = 'Interpreted avenue shares one straight axis; originalProjectedPoint and source pixels stay unchanged.'
    main_axis['arterialStraightening'] = metadata
    north['arterialStraightening'] = metadata
    main_axis['regularization'] = {**main_axis.get('regularization', {}),
        'userPrior': 'one shared straight avenue, 2026-10-28', 'constantMainWidth': WIDTH,
        'sharedAxisX': CENTER_X, 'northTransition': 'Shared straight edges, local widening only at the star island'}
    north['regularization'] = {**north.get('regularization', {}),
        'userPrior': 'one shared straight avenue, 2026-10-28', 'constantNorthWidth': WIDTH,
        'sharedSlope': 0, 'sharedAxisX': CENTER_X}
    north['entranceFootingOpenings'] = {
        'sourceData': 'src/data/entrance-detail-observations.json',
        'features': [dict(featureId=f['id'], holeCount=len(f.get('holes', [])))
                     for f in north['features'] if 'brick-walk' in f['id']],
        'policyZh': '按当前门区柱脚石座及横路开口重新扣除步道；车道不受柱脚覆盖。'}
    main_axis['arterialCurbOpenings'] = door_openings
    save('reconstructed-main-axis.json', main_axis)
    save('reconstructed-north-axis.json', north)
    save('reconstructed-sports-access.json', sports)
    sibling = ROOT / 'scripts/straighten-dormitory-crossroads.py'
    if sibling.exists(): subprocess.run([sys.executable, str(sibling)], cwd=ROOT, check=True)
    save('arterial-layout.json', metadata)
    (REVIEW / 'applied-layout.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(metadata, ensure_ascii=False))


if __name__ == '__main__':
    main()
