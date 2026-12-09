#!/usr/bin/env python3
"""Project observed north-axis curbs and explicitly marked short connections.

No old scene positions, roof-to-ground projection, ICP, or satellite slant is used.
Run: /data/miniconda3/envs/da3/bin/python scripts/reconstruct-north-axis.py
"""
from pathlib import Path
import json
import hashlib
import numpy as np
import pycolmap
from scipy.optimize import least_squares
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reference/spatial-layout/north-axis'


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def main():
    source = OUT / 'observations.json'
    obs = json.loads(source.read_text())
    frame = json.loads((ROOT / obs['sourceFrame']).read_text())
    tr = frame['transform']['rawToCampus']
    S, R, T = tr['scale'], np.array(tr['rotation']), np.array(tr['translation'])
    assert np.allclose(R @ R.T, np.eye(3), atol=1e-7) and np.linalg.det(R) > .999
    rec = pycolmap.Reconstruction(str(ROOT / obs['sourceModel']))
    images = {im.name: im for im in rec.images.values()}

    def ray_plane(row, height=0):
        im = images[row['image']]; cam = rec.cameras[im.camera_id]
        c = S * (R @ im.projection_center()) + T
        uv = np.array(row['pixels'], dtype=float)
        ray = np.c_[cam.cam_from_img(uv), np.ones(len(uv))] @ im.cam_from_world().rotation.matrix() @ R.T
        distance = (height - c[1]) / ray[:, 1]
        assert np.all(distance > 0)
        return c + ray * distance[:, None]

    def project(points, seconds, height=0):
        im = images[f'aerial_f{seconds * 25:07d}.jpg']; cam = rec.cameras[im.camera_id]
        points = np.asarray(points, dtype=float)
        if points.shape[1] == 2:
            points = np.c_[points[:, 0], np.full(len(points), height), points[:, 1]]
        raw = (points - T) @ R / S
        return cam.img_from_cam(raw @ im.cam_from_world().rotation.matrix().T + im.cam_from_world().translation)

    observations = []
    for row in obs['observations']:
        im = images[row['image']]; cam = rec.cameras[im.camera_id]
        p = ray_plane(row)
        sigma = row.get('uncertaintyPixels', 4)
        shifts = []
        for du,dv in [(sigma,0),(-sigma,0),(0,sigma),(0,-sigma)]:
            shifted = {**row, 'pixels': (np.array(row['pixels']) + [du,dv]).tolist()}
            shifts.append(np.linalg.norm(ray_plane(shifted)[:,[0,2]]-p[:,[0,2]],axis=1))
        observations.append({**row, 'imageIdInSourceModel': im.image_id, 'cameraIdInSourceModel': im.camera_id,
            'campusPoints': p.tolist(), 'planPoints': p[:, [0, 2]].tolist(),
            'pixelOffsetSensitivityMetersApprox': np.max(shifts,axis=0).tolist(),
            'groundPlaneY': 0, 'cameraModel': str(cam.model), 'cameraParameters': cam.params.tolist(),
            'rawCameraFromWorld': im.cam_from_world().matrix().tolist(),
            'heightSensitivityPlusMinus0p25m': {
                'minus': ray_plane(row, -.25)[:, [0, 2]].tolist(),
                'plus': ray_plane(row, .25)[:, [0, 2]].tolist()}})
    by_id = {r['id']: r for r in observations}
    points = lambda id: np.array(by_id[id]['planPoints'])
    features, objects, transitions = [], [], []

    def feature(id, name, polygon, evidence, kind='road', reliability='可见内路缘地面投影；树影间短段按连续边线估计', **extra):
        poly = np.asarray(polygon, dtype=float)
        if abs(np.dot(poly[:, 0], np.roll(poly[:, 1], -1)) - np.dot(poly[:, 1], np.roll(poly[:, 0], -1))) < .001:
            raise ValueError(f'Degenerate polygon: {id}')
        features.append(dict(id=id, name=name, kind=kind, polygon=np.round(poly, 3).tolist(),
                             baseY=0, height=.08 if kind == 'walkway' else 0,
                             surfaceY=.14 if kind == 'walkway' else .06,
                             materialRole='paving' if kind == 'walkway' else 'carriageway',
                             evidence=evidence, reliability=reliability, **extra))

    def road_between(id, name, east, west, evidence, **extra):
        feature(id, name, np.vstack([east, west[::-1]]), evidence, **extra)

    gate_e, gate_w = points('gate-east-asphalt-curb'), points('gate-west-asphalt-curb')
    north_e, north_w = points('north-east-asphalt-curb'), points('north-west-asphalt-curb')
    road_between('north-gate-road', '北门内沥青入口', gate_e, gate_w, ['aerial:28', 'panorama:efdc72a82ca78301:b'])
    road_between('north-axis-road', '北门至宿舍路口沥青车道', north_e, north_w, ['aerial:30', 'aerial:32', 'panorama:d257eea148e9e35b:f'])
    transition = [gate_e[-1], north_e[0], north_w[0], gate_w[-1]]
    feature('gate-road-short-transition', '门内短遮挡过渡', transition, ['aerial:28', 'aerial:30'],
            reliability='约3米短接；保留两帧原内路缘端点，不平移原控制', inferred=True)
    transitions.append(dict(id='gate-road-short-transition', fromControls=['gate-east-asphalt-curb', 'gate-west-asphalt-curb'],
                            toControls=['north-east-asphalt-curb', 'north-west-asphalt-curb'], polygon=np.round(transition, 3).tolist()))
    for side, inner in [('east', north_e), ('west', north_w)]:
        outer = points(f'north-{side}-walk-outer')
        feature(f'north-{side}-brick-walk', '北轴东侧砖步道' if side == 'east' else '北轴西侧砖步道',
                np.vstack([inner, outer[::-1]]), ['aerial:30', 'panorama:efdc72a82ca78301:r/l'], kind='walkway',
                reliability='与沥青分开的浅色砖带；外沿树池/树影局部近似，树池孔未逐个量测', materialHint='pink-grey-pavers',
                treePitsPresent=True, continuousSolidPavingIsInterpretation=True)

    # Fit only a ground footprint to the lowest stone rim. The higher curved
    # sculpture support is explicitly not used as a ground control.
    rim_rows = [row for row in observations if row['kind'] == 'base_rim' and row.get('role') == 'fit']
    rim = np.vstack([[p for i,p in enumerate(row['planPoints']) if i not in row.get('excludedPixelIndices', [])] for row in rim_rows])
    center0 = rim.mean(0); radius0 = np.mean(np.linalg.norm(rim - center0, axis=1))
    fitted = least_squares(lambda v: np.linalg.norm(rim - v[:2], axis=1) - v[2], np.r_[center0, radius0], loss='soft_l1', f_scale=.4)
    center, radius = fitted.x[:2], float(fitted.x[2])
    angles = np.linspace(0, 2 * np.pi, 65)[:-1]
    circle = center + radius * np.c_[np.cos(angles), np.sin(angles)]
    h = obs['baseHeightEstimate']
    base_evidence = ['aerial:30', 'aerial:32', 'aerial:34', 'panorama:ec64493e2ccae3b4:b']
    objects.append(dict(id='future-star-base', name='未来之星两级圆形石台',
        parts=[dict(id='future-star-lower-stone-ring', kind='plinth', polygon=np.round(circle, 3).tolist(),
                    baseY=0, height=h['lowerHeight'], materialHint='rough-grey-stone'),
               dict(id='future-star-upper-plinth', kind='plinth',
                    polygon=np.round(center + (circle - center) * h['upperRadiusRatio'], 3).tolist(),
                    baseY=h['lowerHeight'], height=h['upperAdditionalHeight'], materialHint='rough-grey-stone')],
        center=center.tolist(), radius=radius, evidence=base_evidence,
        status='candidate_approximate_footprint', confirmedGeometry=False,
        reliability='全景确认两级圆台；树挡脚缘多帧地面投影给近似位置/半径，高度与上层缩进按外观估计',
        radiusUncertaintyMetersApprox=.6, centerUncertaintyMetersApprox=2,
        heightEstimate=h, controlCautionZh='意图只读低石台脚缘；树挡低对比点仍可能混台顶/枝影，保留候选不升级精测。高拱环初读已撤回。'))

    # Delineated approach/crossroads, rather than one filled dormitory forecourt.
    end_e, end_w = points('south-east-curb-control')[-1], points('south-west-curb-control')[-1]
    boundary_z = obs['boundaryZ']
    end_e_fixed, end_w_fixed = end_e.copy(), end_w.copy()
    end_e_fixed[1] = boundary_z; end_w_fixed[1] = boundary_z
    interpretation = obs['junctionInterpretation']
    e_samples = np.array([north_e[-1], *interpretation['eastOuterSamples'], end_e_fixed])
    w_samples = np.array([north_w[-1], *interpretation['westOuterSamples'], end_w_fixed])
    e_samples = e_samples[np.argsort(e_samples[:, 1])]
    w_samples = w_samples[np.argsort(w_samples[:, 1])]
    ex = lambda z: np.interp(z, e_samples[:, 1], e_samples[:, 0])
    wx = lambda z: np.interp(z, w_samples[:, 1], w_samples[:, 0])
    z0, z1 = max(e_samples[0, 1], w_samples[0, 1]), boundary_z
    # The tiny seam prevents numerical polygon chords from cutting into the
    # candidate plinth disk. It is a mesh separation, not a measured dimension.
    hole_radius = radius + .06
    cn, cs = center[1] - hole_radius, center[1] + hole_radius
    z_north = np.linspace(z0, cn, 8); z_south = np.linspace(cs, z1, 12)
    common = dict(reliability='圆台前后可见道路及全景路口约束的短遮挡解释；外展路缘约±2.5米，非完整量测', inferred=True,
                  interpretationSource='reference/spatial-layout/north-axis/observations.json#junctionInterpretation')
    road_between('star-road-north-approach', '星台北侧车道过渡', np.c_[ex(z_north), z_north], np.c_[wx(z_north), z_north], base_evidence, **common)
    road_between('star-road-south-approach', '星台南侧至分界车道', np.c_[ex(z_south), z_south], np.c_[wx(z_south), z_south], base_evidence, **common)
    z = np.linspace(cn, cs, 49)
    dx = np.sqrt(np.maximum(0, hole_radius ** 2 - (z - center[1]) ** 2))
    road_between('star-road-east-bypass', '星台东侧绕行', np.c_[ex(z), z], np.c_[center[0] + dx, z], base_evidence, **common)
    road_between('star-road-west-bypass', '星台西侧绕行', np.c_[center[0] - dx, z], np.c_[wx(z), z], base_evidence, **common)
    arms = interpretation['sideArms']; za, zb = arms['zRange']; zm = (za + zb) / 2
    for side, innerx, outerx in [('east', ex(zm), arms['eastEndX']), ('west', wx(zm), arms['westEndX'])]:
        feature(f'star-{side}-short-outlet', '宿舍路口东侧短出口' if side == 'east' else '宿舍路口西侧短出口',
                [[innerx, za], [outerx, za], [outerx, zb], [innerx, zb]],
                ['panorama:d257eea148e9e35b:r/l', 'panorama:ec64493e2ccae3b4:r/l', 'aerial:30/32/34'], **common,
                endpointOpen=True, estimatedWidthMetersApprox=zb-za)
    for side in ['east', 'west']:
        inner = points(f'south-{side}-curb-control'); outer = points(f'south-{side}-walk-outer')
        feature(f'north-interface-{side}-walk', '南接合处东侧砖带' if side == 'east' else '南接合处西侧砖带',
                np.vstack([inner, outer[::-1]]), ['aerial:34'], kind='walkway',
                reliability='分界附近2米可见砖带，外沿树影约±5像素，不延长到未知花园')

    for label, line, evidence in [('north-east', north_e, ['aerial:30']), ('north-west', north_w, ['aerial:30']),
                                   ('gate-east', gate_e, ['aerial:28']), ('gate-west', gate_w, ['aerial:28'])]:
        features.append(dict(id=f'{label}-observed-curb', name='北轴沥青内路缘', kind='curb',
            polyline=np.round(line, 3).tolist(), width=.16, height=.12, baseY=.02, materialRole='paving',
            evidence=evidence, reliability='内沿位置来自原像点；石沿宽高是外观估计，阴影边界约±4像素'))

    endpoints = dict(boundaryZ=boundary_z,
        east=dict(point=end_e_fixed.round(3).tolist(), originalProjectedPoint=end_e.tolist(),
                  controlId='south-east-curb-control', sourcePixel=by_id['south-east-curb-control']['pixels'][-1], seconds=34),
        west=dict(point=end_w_fixed.round(3).tolist(), originalProjectedPoint=end_w.tolist(),
                  controlId='south-west-curb-control', sourcePixel=by_id['south-west-curb-control']['pixels'][-1], seconds=34),
        adjustmentPolicy='Only interface z is set to -22; original source coordinates are retained. South integrator may add a separately labeled short transition without moving controls.')

    def distance_to_line(p, line):
        a, b = line[:-1], line[1:]; v = b-a
        t = np.clip(np.sum((p-a)*v, axis=1)/np.maximum(np.sum(v*v, axis=1), 1e-8), 0, 1)
        return float(np.min(np.linalg.norm(a+t[:, None]*v-p, axis=1)))
    curb_checks = []
    for side, primary in [('east', north_e), ('west', north_w)]:
        densez = np.linspace(primary[:, 1].min(), primary[:, 1].max(), 200)
        ordered = primary[np.argsort(primary[:, 1])]
        line = np.c_[np.interp(densez, ordered[:, 1], ordered[:, 0]), densez]
        uv = project(line, 32)
        check = points(f'north-curb-{side}-check32')
        err = [distance_to_line(np.array(p), uv) for p in by_id[f'north-curb-{side}-check32']['pixels']]
        curb_checks.append(dict(side=side, sourceFitSeconds=30, independentSeconds=32,
            perpendicularImageErrorsPixels=err, medianPixels=float(np.median(err)), maxPixels=float(max(err)),
            interpretation='Distance to continuous observed curb trace, not same-corner reprojection; branches/shadow and manual 5px reading remain.'))
    endpoint_checks = []
    for side, endpoint in [('east', end_e), ('west', end_w)]:
        check = points(f'south-curb-{side}-check32')[0]
        endpoint_checks.append(dict(side=side, source34=endpoint.tolist(), independent32=check.tolist(),
            planSeparationMetersApprox=float(np.linalg.norm(endpoint-check)),
            lateralSeparationMetersApprox=float(abs(endpoint[0]-check[0])), originalPixelsRetained=True))
    rim_checks = []
    for row in observations:
        if row['kind'] == 'base_rim':
            p = np.array(row['planPoints'])
            radial = np.linalg.norm(p-center, axis=1)-radius
            uv = project(circle, row['seconds']); uv = np.vstack([uv, uv[0]])
            err = [distance_to_line(np.array(p), uv) for p in row['pixels']]
            used = [i for i in range(len(err)) if i not in row.get('excludedPixelIndices', [])]
            rim_checks.append(dict(id=row['id'], role=row.get('role'), excludedPixelIndices=row.get('excludedPixelIndices', []),
                exclusionReasonZh=row.get('exclusionReasonZh'), radialErrorsMetersApprox=radial.tolist(),
                pixelDistanceToGroundCircle=err, medianPixels=float(np.median(err)),
                usedIndices=used, usedMedianPixels=float(np.median(np.array(err)[used])), usedMaxPixels=float(np.array(err)[used].max()),
                caution='Partial stone-band interpretation under trees; this is not a surveyed footprint or recovered camera pose.'))
    widths = np.linalg.norm(north_e-north_w, axis=1)
    import cv2
    disk_samples = np.array([center + [x,y] for x in np.arange(-radius, radius+.001, .08)
                             for y in np.arange(-radius, radius+.001, .08) if x*x+y*y < (radius-.02)**2])
    road_disk_conflicts = []
    for f in features:
        if f['kind'] != 'road': continue
        poly = np.array(f['polygon'], dtype=np.float32)
        inside = sum(cv2.pointPolygonTest(poly, tuple(map(float,p)), False) > 0 for p in disk_samples)
        if inside: road_disk_conflicts.append(dict(id=f['id'], sampleCount=int(inside)))
    if road_disk_conflicts:
        raise ValueError(f'Road crosses the central obstacle disk: {road_disk_conflicts}')
    validation = dict(status='review_required_approximate_geometry_not_survey', curbChecks=curb_checks, endpointChecks=endpoint_checks, baseRimChecks=rim_checks,
        crossFrameCurbCautionZh='32秒独立内curb候选与30秒原投影相差约11–15px（约1米），保留完整偏差，未调点迎合；树影/内外沿判读及相机误差仍需审查。',
        approximateNorthCarriagewayWidthRange=[float(widths.min()), float(widths.max())],
        interfaceCarriagewayWidthApprox=float(np.linalg.norm(end_e_fixed-end_w_fixed)),
        prior13mCarriagewayClaimWithdrawn=True, noRoadInsideBaseDisk=True,
        roadDiskInteriorSampleCount=len(disk_samples), roadDiskConflicts=road_disk_conflicts,
        globalScaleUncertainty='approximately +/-15%; manual/camera/ground-plane uncertainty is additional')
    output = dict(schemaVersion='reconstructed-north-axis-1', frame=obs['sourceFrame'], axes=frame['axes'],
        sourceModel=obs['sourceModel'], sourceTransform=tr, sourceObservations=str(source.relative_to(ROOT)),
        sourceObservationsSha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        status='approximate_ground_projection_and_labeled_short_occlusion_connections',
        features=features, objects=[], candidates=objects, connectionEndpoints=endpoints,
        interpretation=interpretation, transitions=transitions, validation=validation,
        limitationsZh=['真沥青内curb与砖步道外沿分开；不能把13米走廊全当车道。',
            '道路边缘在树隙/阴影中读取，路口外展与短支路端点约±2.5米。',
            '星台是低石台脚缘近似圆，金属高拱环不用Y0投地；两级高度由全景估计。',
            '全景仅提供路口拓扑和外观，没有接受其精测相机位置。',
            '未延长到未见的宿舍前场，不用旧模型反证道路，未做全局剪切或卫星斜度描摹。'])
    write(ROOT/'src/data/reconstructed-north-axis.json', output)
    write(OUT/'projected-observations.json', dict(sourceTransform=tr, observations=observations))
    write(OUT/'validation.json', validation)
    write(OUT/'connection-endpoints.json', endpoints)
    # Every projected feature is reviewed in independent original frames too.
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 14)
    for sec in [28,30,32,34,36]:
        path = ROOT/f'artifacts/group-sfm/aerial-campus-coarse/images/aerial_f{sec*25:07d}.jpg'
        im = Image.open(path).convert('RGB'); draw = ImageDraw.Draw(im)
        for f in features:
            uv = project(f.get('polygon', f.get('polyline')), sec, .03 if f['kind']=='walkway' else 0)
            color = '#ffe282' if f['kind']=='walkway' else '#32e8f6'
            if f.get('inferred'): color = '#ff8e42'
            draw.line([tuple(p) for p in uv]+([tuple(uv[0])] if 'polygon' in f else []), fill=color, width=2)
        for part in objects[0]['parts']:
            uv = project(part['polygon'], sec, part['baseY']+part['height'])
            draw.line([tuple(p) for p in uv]+[tuple(uv[0])], fill='#eb77ff', width=2)
        for row in observations:
            if row['seconds'] != sec: continue
            for x,y in row['pixels']:
                draw.ellipse((x-3,y-3,x+3,y+3),outline='yellow',width=1)
            x,y=row['pixels'][0];draw.text((x+5,y),row['id'],font=font,fill='red')
        draw.rectangle((0,684,1280,720),fill='#152738')
        draw.text((8,692),f'{sec}s: cyan asphalt curb; pale paving; orange interpreted short junction; purple separate-height plinth',font=font,fill='white')
        im.save(OUT/f'reprojection-{sec}.jpg')
    # Simple coordinate review, independent of the previous display campus model.
    plan = Image.new('RGB',(900,1250),'#e9edf0'); dr=ImageDraw.Draw(plan)
    zh=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',20)
    xy=lambda p:(450+float(p[0])*12,55+(float(p[1])+101)*13.6)
    for x in range(-30,31,5):
        q=xy([x,-101])[0];dr.line((q,55,q,1185),fill='#cad1d6');dr.text((q+2,32),str(x),font=font,fill='#435565')
    for z in range(-100,-19,10):
        q=xy([0,z])[1];dr.line((65,q,835,q),fill='#cad1d6');dr.text((10,q),str(z),font=font,fill='#435565')
    for f in features:
        if 'polygon' in f:
            color='#a6a9ab' if f['kind']=='road' else '#d9bba9'
            if f.get('inferred'):color='#c6b6a2'
            dr.polygon([xy(p)for p in f['polygon']],fill=color,outline='#637986')
        else:dr.line([xy(p)for p in f['polyline']],fill='white',width=3)
    dr.polygon([xy(p)for p in circle],fill='#ded0df',outline='#ae4aba')
    dr.text(xy([2,center[1]]),'圆台候选',font=zh,fill='#873995')
    for side,point in [('E',end_e_fixed),('W',end_w_fixed)]:
        x,y=xy(point);dr.ellipse((x-4,y-4,x+4,y+4),fill='#e54343');dr.text((x+7,y-15),side,font=font,fill='#a32121')
    dr.text((20,1200),'北↑  +X东→；灰：沥青；粉：独立砖带；棕：树挡短接/路口估计；紫：圆台候选',font=zh,fill='#273e51')
    plan.save(OUT/'north-axis-plan.jpg')
    print(json.dumps(dict(features=len(features),objects=0,candidates=len(objects),baseCenter=center.tolist(),baseRadius=radius,
        connectionEndpoints=endpoints,validation=validation),ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
