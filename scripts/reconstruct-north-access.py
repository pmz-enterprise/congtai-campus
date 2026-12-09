#!/usr/bin/env python3
"""North dormitory cross lanes and Boxue's exterior lane, with source scope."""
from pathlib import Path
import hashlib
import json
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from campus_geometry import CampusSources, ROOT

OUT = ROOT / 'reference/spatial-layout/north-access-review'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    source = CampusSources()
    image = source.image(50)
    roof_tracks = {}
    # Source 50 s ROI contains the single-storey boundary building roof, not
    # the dark walking lane. Every accepted observation retains its real ID.
    for observation in image.points2D:
        if not observation.has_point3D():
            continue
        u, v = observation.xy
        if not (890 < u < 980 and 280 < v < 530):
            continue
        point = source.reconstruction.points3D[observation.point3D_id]
        if point.track.length() < 3 or point.error > 2:
            continue
        world = source.scale * (source.rotation @ point.xyz) + source.translation
        roof_tracks[int(observation.point3D_id)] = dict(pointId=int(observation.point3D_id),
            campusXYZ=world.tolist(), sourcePixel=observation.xy.tolist(),
            trackLength=point.track.length(), reprojectionError=point.error)
    if len(roof_tracks) < 15:
        raise ValueError('Insufficient real boundary-roof tracks')
    roof_height = float(np.median([p['campusXYZ'][1] for p in roof_tracks.values()]))
    if not 2.5 < roof_height < 4:
        raise ValueError('Boundary roof height contradicts the observed one-storey building')
    roof_pixels = [[919, 250], [985, 253], [1000, 489], [936, 558], [815, 541]]
    roof_polygon = source.unproject(50, roof_pixels, roof_height)
    roof = dict(id='boxue-boundary-low-main', entityId='boxue-boundary-low',
        name='博学外巷一层边界楼', kind='low-wing', polygon=roof_polygon.round(4).tolist(),
        height=round(roof_height, 3), baseY=0, floors=1,
        image=source.image(50).name, seconds=50, outlinePixels=roof_pixels,
        evidence=['aerial:50', 'aerial:54', 'immersive:70', 'user:boxue-boundary-low-building'],
        reliability='三维屋面高度与原帧屋缘投影；平直墙脚、檐口退距及遮挡边界含估算',
        notesZh='一层矮楼作为校园边界。灰色平面是约3.3米高的屋面，不能当道路。仅建当前可见北段，南侧其他屋顶不自动并入。')
    objects = [dict(id='boxue-boundary-low', name='博学外侧一层边界楼', type='building',
        parts=[roof], evidence=roof['evidence'], reliability=roof['reliability'],
        notesZh=[roof['notesZh'], '墙脚暂按屋缘竖直外推；没有凭一侧影像推定背面通路。'])]
    features = []

    def add(id, name, polygon, evidence, notes, **extra):
        features.append(dict(id=id, name=name, kind='road', polygon=np.round(polygon, 4).tolist(),
            surfaceY=.066, materialRole='carriageway', evidence=evidence,
            sourceData='src/data/reconstructed-north-access.json',
            sourceAnnotations='reference/spatial-layout/north-access-review/observations.json',
            reliability='已确认通行关系与真实相机约束；树下边线和路宽仍为约略解释',
            notesZh=notes, **extra))

    # Full lane connectivity is supported by the continuous turn and the
    # user's explicit confirmation. Hidden edges are NOT called measured.
    xs = np.array([2., 10., 20., 35., 49., 55.4])
    north = -37.0 - .025 * (xs - 20)
    south = north + 5.9
    girls = np.r_[np.c_[xs, north], np.c_[xs[::-1], south[::-1]]]
    add('north-girls-dorm-crosslane', '女生宿舍—博学楼之间横巷', girls,
        ['aerial:30', 'aerial:50', 'aerial:54', 'pano:a70ff37256b19d6d', 'immersive:36', 'immersive:50', 'user:girls-boxue-corner-connection'],
        '全景宿舍台阶、对侧爬山虎墙与连续视频对应，用户确认转角通向博学外侧巷。沥青通行子集约5.9米宽；树下整段边线未直接量出，约±1.5米，不铺满两栋楼之间的空间。',
        inferred=True, estimatedBoundaryUncertaintyMetres=1.5,
        boundaryBasis='Visible 50 s east corner plus separate north/south building envelopes; panorama and user provide continuity, not a solved panorama pose')
    xs = np.array([-64.6, -56., -40., -23., -8.5])
    north = -37.5 + .006 * (xs + 40)
    south = north + 5.7
    boys = np.r_[np.c_[xs, north], np.c_[xs[::-1], south[::-1]]]
    add('north-boys-dorm-crosslane', '男生宿舍—励志楼之间横巷', boys,
        ['aerial:30', 'aerial:34', 'pano:2e9ca732d7691873', 'pano:bc4fb12b3d87ba04', 'immersive:450', 'immersive:565'],
        '宿舍门前路、餐厅岔口和未来之星方向由全景与连续走镜共同约束。路宽约5.7米，树挡外沿是解释；西端接场边巷的短遮挡连接单列，不把宿舍整体挪到路边。',
        inferred=True, estimatedBoundaryUncertaintyMetres=1.5)
    # Visible dark road is west of the cypress strip and low roof. Pixel
    # controls are read at the paving/step and planting-island boundary.
    controls = [dict(id='boxue-east-west-curb', seconds=50, role='visible_shadowed_step_to_asphalt_edge', uncertaintyPixels=5,
                    pixels=[[817, 332], [802, 410], [778, 548]]),
                dict(id='boxue-east-east-margin-review', seconds=50, role='ambiguous_roof_or_planting_margin_not_accepted_as_ground_control', uncertaintyPixels=5,
                    pixels=[[837, 484], [809, 549]])]
    for row in controls:
        row['campusXZ'] = source.unproject(row['seconds'], row['pixels']).tolist()
        row['acceptedAsGroundControl'] = row['id'] == 'boxue-east-west-curb'
        row['heightSensitivity'] = {str(h): source.unproject(row['seconds'], row['pixels'], h).tolist() for h in [-.25, .25]}
    west = np.asarray(controls[0]['campusXZ'])
    coef = np.polyfit(west[:, 1], west[:, 0], 1)
    # User correction, 2026-10-28: this alley is straight. Retain the
    # source-constrained western line and make the interpreted opposite
    # edge parallel, instead of copying tree/roof occlusion into its outline.
    zs = np.array([-33.2, 17.])
    wx = np.polyval(coef, zs) + .18
    lane_width = 4.2
    ex = wx + lane_width * np.sqrt(1 + coef[0] ** 2)
    east_lane = np.r_[np.c_[wx, zs], np.c_[ex[::-1], zs[::-1]]]
    add('boxue-east-service-lane', '博学楼—一层边界楼外侧巷', east_lane,
        ['aerial:50', 'aerial:52', 'aerial:54', 'immersive:70', 'immersive:82', 'user:girls-boxue-corner-connection', 'user:boxue-boundary-lane-straight'],
        '按用户2026-10-28说明改为平行直边的巷道，向北仍接女生宿舍横巷。西侧保留50秒阴影台缘的拟合方向，东侧不再沿树影、屋缘误差折弯或突然收窄；约4.2米法向净宽为合理建模估计。南端保持z17接口，与后续图书馆方向短接段重新共边，不绕科学馆后侧。',
        inferred=True, measuredSubsections=['west shadowed step/asphalt edge, manually read in 50 s'], estimatedBoundaryUncertaintyMetres=1.0,
        sourceSections=controls,
        regularization=dict(date='2026-10-28',form='straight-parallel',
            userAnchor='user:boxue-boundary-lane-straight',widthMetres=lane_width,
            centerline=np.c_[(wx+ex)/2,zs].round(6).tolist(),
            westLineCoefficients=[float(coef[1]+.18),float(coef[0])],
            estimatedWidth=True,originalObservationsUnchanged=True))
    # A separately labelled junction makes the 90-degree turn traversable.
    add('girls-boxue-east-corner-turn', '女生宿舍横巷转博学外巷',
        [[50.8, -38.0], [58.0, -38.2], [58.0, -31.6], [55.6, -29.8], [51.4, -29.8]],
        ['aerial:50', 'aerial:54', 'immersive:60', 'immersive:70', 'user:girls-boxue-corner-connection'],
        '连续转弯与用户确认的转角；端面在宿舍台阶/围墙阴影下，边界约±1.5米。转弯保守子集，不据此铺整个楼间前场。',
        inferred=True, estimatedBoundaryUncertaintyMetres=1.5)
    add('boys-dorm-sports-lane-turn', '男宿横巷接场边巷转角',
        [[-65.2, -34.0], [-60.0, -33.9], [-60.0, -29.0], [-64.4, -29.0]],
        ['aerial:82', 'pano:bc4fb12b3d87ba04', 'immersive:535', 'immersive:565'],
        '男宿门前至餐厅岔口的连续走镜支持通行；与82秒场边巷原投影之间约1–2米树/檐遮段按短转角连接，原控制点保留。',
        inferred=True, estimatedBoundaryUncertaintyMetres=1.5)
    observations = dict(sourceModel=source.source_model, sourceTransform=source.transform,
        controls=controls, boundaryBuilding=dict(roofPixels=roof_pixels, roofHeight=roof_height,
            revisedRoofSouthWestCorner=dict(previousPixel=[868,546],currentPixel=[815,541],reason='First read stopped at an interior colour/white stripe; full tan roof corner is visible in both 50 and independent 54 s. Edge under trees remains interpreted.'),
            heightQuantiles=np.percentile([p['campusXYZ'][1]for p in roof_tracks.values()],[10,50,90]).tolist(),
            uniqueTracks=list(roof_tracks.values()), wallBasePolicy='Roof outline vertically extrapolated; eave inset not measured'),
        userConfirmation=dict(date='2026-10-27', claim='女生宿舍与博学之间停车巷，转弯接博学与一层矮楼外巷',
            questionImage='artifacts/road-network-review/questions/girls-dorm-boxue-lane-question.jpg'),
        cameras={str(sec): source.snapshot(sec)for sec in [30,34,50,52,54]})
    result = dict(schemaVersion=1, sourceTransform=source.transform, coordinateSystem=source.frame['axes'],
        sourceModel=source.source_model, features=features, objects=objects,
        supersededGroundFeatureIds=['star-east-short-outlet','star-west-short-outlet'],
        withdrawnInterpretations=[dict(ids=['star-east-short-outlet','star-west-short-outlet'],
            reasonZh='旧短支路z=-29..-23太靠教学楼北翼，未随已确认宿舍门前横巷对齐；改用两宿舍南侧真实通廊，保留原数据。')],
        unresolved=[dict(id='boxue-east-lane-south-end', questionZh='东外巷南端是否能绕到超越楼/两馆后侧？',
            modeledUntilZ=17, connectedToSouthCampus=False)],
        limitationsZh=['隐藏树下边缘为约略解释，不能将拓扑确认当作精确路缘。',
            '边界楼墙脚按屋缘竖直外推，檐口未缩；平屋面3.3米上下有局部坡差。',
            '所有米值仍受全校约±15%尺度先验影响。'])
    for filename, value in [(OUT/'observations.json', observations), (ROOT/'src/data/reconstructed-north-access.json', result)]:
        filename.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n')
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 15)
    for sec in [30,34,50,52,54]:
        im = Image.open(source.path(sec)).convert('RGB'); draw = ImageDraw.Draw(im)
        for f in features:
            uv = source.project(sec, f['polygon'])
            if np.isfinite(uv).all() and abs(uv).max() < 20000:
                draw.line([tuple(p)for p in uv]+[tuple(uv[0])], fill='#ffba58', width=2)
        for h, color in [(roof_height,'#20e9d2'),(0,'#a8e5f4')]:
            uv = source.project(sec, roof['polygon'], h)
            if np.isfinite(uv).all() and abs(uv).max()<20000:draw.line([tuple(p)for p in uv]+[tuple(uv[0])],fill=color,width=2)
        draw.rectangle((0,687,1280,720),fill='#16362c')
        draw.text((10,694),'ORANGE: visible/occluded road interpretation; CYAN: low roof at measured height; PALE: extrapolated wall base',font=font,fill='white')
        im.save(OUT/f'reprojection-{sec}.jpg')
    print(json.dumps(dict(features=len(features),newBuildings=len(objects),boundaryRoofHeight=roof_height,roofTracks=len(roof_tracks)),ensure_ascii=False))


if __name__ == '__main__':
    main()
