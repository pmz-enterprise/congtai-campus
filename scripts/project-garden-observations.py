#!/usr/bin/env python3
"""Project only inspected, visible garden patches through a registered camera.

Ground, hedge tops and the elevated triangular shelter use separate heights.
The weak local reconstruction is retained as a rejected metric constraint.
"""
import json
import os
from pathlib import Path

os.environ.setdefault('OMP_NUM_THREADS', '4')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '2')
import numpy as np
import pycolmap
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reference/spatial-layout/gardens'


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    frame = json.loads((ROOT / 'src/data/reconstructed-frame.json').read_text())
    tf = frame['transform']['rawToCampus']
    scale, rotation, translation = tf['scale'], np.asarray(tf['rotation']), np.asarray(tf['translation'])
    rec = pycolmap.Reconstruction(ROOT / frame['sourceModel'])
    image = next(i for i in rec.images.values() if i.name == 'aerial_f0001700.jpg')
    camera = rec.cameras[image.camera_id]
    center = scale * (rotation @ image.projection_center()) + translation

    def project(pixels, y):
        rays = np.column_stack([camera.cam_from_img(np.asarray(pixels, float)), np.ones(len(pixels))])
        rays = rays @ image.cam_from_world().rotation.matrix() @ rotation.T
        distance = (y - center[1]) / rays[:, 1]
        if np.any(distance <= 0):
            raise ValueError('Ground intersection is behind the source camera')
        return (center + distance[:, None] * rays)[:, [0, 2]].round(3).tolist()

    observations = [
        dict(id='garden-a-east-visible-walk', kind='walkway', planeY=0,
             pixels=[[728,247],[805,224],[831,228],[887,245],[835,266],[786,275],
                     [754,304],[742,358],[728,392],[712,403],[721,350],[727,294]],
             noteZh='仅画三角棚右侧实际露出的六边砖铺地；西侧树冠及棚顶下方未补成完整环路。'),
        dict(id='garden-a-platform-visible-rim', kind='platform', planeY=.1,
             pixels=[[705,352],[720,345],[729,358],[725,374],[712,391],[695,403],
                     [675,404],[655,392],[648,383],[667,389],[690,386],[700,373]],
             noteZh='三角棚前侧可见低地坪边缘，局部枝条遮挡；Y0.10m是台缘近地估计，不是棚顶。'),
        dict(id='garden-a-east-bed-visible-edge', kind='hedge-edge', geometry='polyline', planeY=.55,
             pixels=[[787,275],[810,268],[835,266],[858,271],[877,285]],
             noteZh='棚右种植区临铺地的实际可见局部边线；按约0.55m绿篱顶反投，树冠遮挡侧不闭合成岛。'),
        dict(id='garden-a-southeast-bed-visible-edge', kind='hedge-edge', geometry='polyline', planeY=.55,
             renderByDefault=False,
             pixels=[[733,393],[751,405],[766,420],[779,432]],
             noteZh='东南侧铺地旁的疑似绿化边被枝条遮挡，保留像素候选但默认不渲染，未给完整种植岛或以圆形填空。'),
        dict(id='garden-a-northeast-hedge-edge', kind='hedge-edge', geometry='polyline', planeY=.55,
             pixels=[[746,230],[772,224],[799,215],[824,206]],
             noteZh='北侧步道临绿化的可见局部边线，不作为整个庭园边界。'),
    ]
    evidence = ['aerial:68', 'aerial:68.4', 'immersive:120', 'immersive:138',
                'pano:15f56832827668b7', 'user:2026-10-26:garden-aerial-identities']
    features = []
    for item in observations:
        points = project(item['pixels'], item['planeY'])
        geometry = item.get('geometry', 'polygon')
        features.append({**item, geometry: points, 'sourceImage': image.name,
                         'sourceSeconds': 68, 'sourceImageSize': [1280,720],
                         'sourceModel': frame['sourceModel'], 'entityId': 'garden-lizhi-shiben',
                         'evidence': evidence, 'confidence': 'visible-source-partial-boundary',
                         'reliabilityZh': '真实已注册航拍相机反投；地面/植被高度为分开注明的平面假设。尺度整体约±15%，近树边界另有遮挡误差。',
                         'heightSensitivity': {'minus025m': project(item['pixels'], item['planeY']-.25),
                                               'plus025m': project(item['pixels'], item['planeY']+.25)}})
    # This is a visible shelter roof, explicitly NOT projected onto the ground.
    roof_pixels = [[617,274],[726,289],[666,354]]
    roof_y = 3.2
    shelter = {
        'id': 'garden-a-v-shelter', 'kind': 'v-column-triangular-pergola',
        'center': np.asarray(project(roof_pixels, roof_y)).mean(0).round(3).tolist(),
        'centerDefinitionZh': '候选棚顶三角形平面重心，不是已测柱脚。',
        'groundAnchorPixel': [692,390],
        'groundAnchorKind': 'visible-platform-front-rim-not-identified-column-foot',
        'platformRimAnchor': project([[692,390]], 0)[0],
        'groundAnchorNoteZh': '68秒[692,390]是可见台缘参考，并非确认的V柱或马赛克柱地脚；距棚顶平面重心约3m不能解读为柱的实测倾斜。',
        'columnFootpointPixels': [], 'supportFootpointStatus': 'unidentified-estimate-only',
        'footpointConstructionEstimateZh': '可选示意中V柱脚由棚顶顶点向重心内插25%、马赛克柱脚内插22%构造，均不是从源片量得。树枝遮挡，暂不启用可选棚。',
        'roofPolygon': project(roof_pixels, roof_y), 'roofPixels': roof_pixels,
        'baseY': .10, 'roofYEstimate': roof_y, 'roofHeightRangeEstimate': [2.7,4.1],
        'heightStatus': 'weak-baseline-estimate-not-accepted-metric-fit',
        'renderByDefault': False,
        'heightEvidence': {'localModel': 'artifacts/local-sfm-v1/aerial-012/models/0',
            'candidateBeamTrackIds': [6268,6269,6906],
            'noteZh': '6268/6269为近重复观测，不能当两个独立控制。局部012所有同名配准轨迹视差不足5°，Sim3只作诊断，不作为合格高度测量。3.2m仅为候选梁顶尺度，默认不渲染。'},
        'appearanceEvidence': ['pano:15f56832827668b7:r', 'pano:15f56832827668b7:u', 'immersive:120', 'aerial:68'],
        'noteZh': '白色三角开架、V形支柱与一根碎石马赛克斜柱由视频/全景共同确认。地脚与顶部按不同高度投影；树枝遮挡的梁端/柱脚仍有估计，不把蓝色横条间空洞封成屋板。',
    }
    data = {
        'schemaVersion': 'visible-gardens-1.0', 'sourceTransform': tf,
        'coordinateSystem': frame['axes'], 'sourceModel': frame['sourceModel'],
        'status': 'garden-a-visible-ground-reviewed-garden-b-metric-location-pending',
        'limitationsZh': [
            '只保留源片真正可见的铺地/绿化小块和边线，空白不代表现场没有种植。',
            '0m铺地、0.1m台缘和0.55m绿篱顶是不同平面；绿篱高度不是实测。',
            'A棚候选顶高尚未通过独立视差验证，模块默认关闭；外观身份可靠不能替代米制定位。',
            'B近俯视镜头的原SfM和固定标定PnP均未取得可靠位姿，保留原像素，不复制A的几何到B。'],
        'gardens': [
            {'id': 'garden-lizhi-shiben', 'name': '励志—师本庭园', 'type': 'garden',
             'positionStatus': 'registered-aerial-visible-ground', 'evidence': evidence,
             'features': features, 'estimatedStructures': [shelter]},
            {'id': 'garden-boxue-chaoyue', 'name': '博学—超越庭园', 'type': 'garden',
             'positionStatus': 'identity-confirmed-metric-pose-unresolved',
             'evidence': ['aerial:57.5','immersive:327','immersive:355','immersive:620','pano:4712c49ee900a84f'],
             'features': [], 'estimatedStructures': [],
             'sourcePixelObservations': [
                 {'image': 'reference/spatial-layout/routes/frames/aerial-057500.jpg', 'imageSize': [1920,1080],
                  'kind': 'statue-square-visible-paving', 'pixels': [[693,333],[981,229],[1027,405],[833,519]],
                  'noteZh': '孔子像方形铺地的可见部分；尚无合格相机，不转米制。'},
                 {'image': 'reference/spatial-layout/routes/frames/aerial-057500.jpg', 'imageSize': [1920,1080],
                  'kind': 'three-round-canopies-occlusion', 'pixels': [[910,510],[1004,497],[1079,515],[1112,592],[1077,658],[996,687],[931,667],[899,619]],
                  'noteZh': '三圆棚顶部遮挡区，不能按地面反投。全景确认有三根独立柱/三圆棚，不能从树影补全种植岛。'}]}],
        'diagnostics': {'aerial010Localization': 'reference/spatial-layout/gardens/aerial-garden-localization.json',
                        'aerial012Alignment': 'reference/spatial-layout/gardens/aerial012-alignment.json',
                        'strictAudit': 'reference/spatial-layout/gardens/alignment-review.json'},
    }
    dump(ROOT / 'src/data/reconstructed-gardens.json', data)
    dump(OUT / 'garden-observations.json', data)
    # Audit the original source pixels and the approximate plan independently.
    font_path = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
    font = ImageFont.truetype(font_path, 18)
    board = Image.open(ROOT / 'artifacts/group-sfm/aerial-campus-coarse/images' / image.name).convert('RGB')
    draw = ImageDraw.Draw(board)
    colors = {'walkway':'#2ec8dd','platform':'#ffcd59','planting-patch':'#76ff76','hedge-edge':'#76ff76'}
    for n,item in enumerate(observations):
        p = [tuple(v) for v in item['pixels']]
        draw.line(p + ([] if item.get('geometry')=='polyline' else [p[0]]), fill=colors[item['kind']], width=3)
        draw.text((p[0][0]+5,p[0][1]-22), str(n+1), font=font, fill=colors[item['kind']])
    draw.line([tuple(p) for p in roof_pixels]+[tuple(roof_pixels[0])], fill='#f193e7',width=3)
    draw.rectangle((0,0,1280,31),fill='#132728')
    draw.text((12,2),'68秒：蓝=实露铺地；黄=近地台缘；绿=局部绿篱；紫=高架候选，默认关闭',font=font,fill='white')
    board.save(OUT / 'garden-a-visible-source-068.jpg',quality=95)
    plan = Image.new('RGB',(1000,800),'#f4f3ec');d=ImageDraw.Draw(plan)
    def pt(v): return ((v[0]+65)*19,(v[1]-2)*19)
    for o in frame['objects']:
        if o['id'] not in ['lizhi','shiben']:continue
        for p in o.get('parts',[]):
            if 'gallery' in p['kind']:continue
            d.polygon([pt(q) for q in p['polygon']], fill='#d5d8d5',outline='#88938a')
    for feature in features:
        if 'polygon' in feature:d.polygon([pt(q) for q in feature['polygon']],fill={'walkway':'#bddae0','platform':'#e4cfa3','planting-patch':'#a3b78b'}[feature['kind']],outline='#547267')
        else:d.line([pt(q) for q in feature['polyline']],fill='#4c8161',width=3)
    p=pt(shelter['platformRimAnchor']);d.ellipse((p[0]-5,p[1]-5,p[0]+5,p[1]+5),fill='#bc639f')
    d.text((20,20),'励志—师本：仅可见局部；北向上、东向右',fill='#283a32',font=font)
    d.text((20,50),'灰=已有楼体；其余空白保留未知；紫点为台缘参考，非柱脚',fill='#283a32',font=font)
    plan.save(OUT / 'garden-a-partial-plan.jpg',quality=95)
    print('Wrote',len(features),'visible A patches/edges; B remains source-pixel-only')


if __name__ == '__main__':
    main()
