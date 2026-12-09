#!/usr/bin/env python3
"""Garden B: registered side-view ground fragments and a checked monument anchor.

No camera is borrowed by the unregistered 57.5 s overhead shot. Its three roof
outlines remain source pixels. This does not retry automatic feature matching.
"""
import json
import os
from pathlib import Path

os.environ.setdefault('OMP_NUM_THREADS', '4')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '2')
import numpy as np
import pycolmap
from scipy.optimize import least_squares
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reference/spatial-layout/gardens-b-review'


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    frame = json.loads((ROOT / 'src/data/reconstructed-frame.json').read_text())
    tf = frame['transform']['rawToCampus']
    scale, rotation, translation = tf['scale'], np.asarray(tf['rotation']), np.asarray(tf['translation'])
    rec = pycolmap.Reconstruction(ROOT / frame['sourceModel'])
    images = {image.name: image for image in rec.images.values()}

    def project_ground(seconds, pixels, y=0):
        image = images[f'aerial_f{seconds * 25:07d}.jpg']
        camera = rec.cameras[image.camera_id]
        center = scale * (rotation @ image.projection_center()) + translation
        rays = np.column_stack([camera.cam_from_img(np.asarray(pixels, float)), np.ones(len(pixels))])
        rays = rays @ image.cam_from_world().rotation.matrix() @ rotation.T
        distance = (y - center[1]) / rays[:, 1]
        if np.any(distance <= 0):
            raise ValueError('Behind-camera plane intersection')
        return center + distance[:, None] * rays

    def reproject(seconds, campus):
        image = images[f'aerial_f{seconds * 25:07d}.jpg']
        camera = rec.cameras[image.camera_id]
        raw = (np.asarray(campus) - translation) @ rotation / scale
        return camera.img_from_cam(image.cam_from_world() * raw)

    # The polygon cuts through the visible paving rather than invent the fourth
    # hidden corner. All points use the EXACT registered 50 s camera.
    paving_pixels = [[421,600],[421,642],[478,656],[548,598],[528,592],[489,616],[444,608]]
    paving = project_ground(50, paving_pixels)
    base_pixel, top_pixel = np.array([455.,543.]), np.array([451.,509.])
    anchor = project_ground(54, [base_pixel])[0]
    height_fit = least_squares(lambda h: reproject(54, [anchor + [0,h[0],0]])[0] - top_pixel, [3.4], bounds=(0,10))
    top_y = float(height_fit.x[0])
    # Neither 52 s point participates in either the anchor or height fit.
    held_base, held_top = np.array([469.,574.]), np.array([462.,539.])
    predicted_base = reproject(52, [anchor])[0]
    predicted_top = reproject(52, [anchor + [0,top_y,0]])[0]
    base_error, top_error = float(np.linalg.norm(predicted_base-held_base)), float(np.linalg.norm(predicted_top-held_top))
    if max(base_error, top_error) > 4:
        raise ValueError('Independent monument image does not support this plane/anchor estimate')
    rng = np.random.default_rng(42)
    monte_carlo = []
    for _ in range(250):
        bp = base_pixel + rng.uniform(-2,2,2)
        tp = top_pixel + rng.uniform(-2,2,2)
        ground_y = rng.uniform(-.25,.25)
        point = project_ground(54, [bp], ground_y)[0]
        fit = least_squares(lambda h: reproject(54, [point+[0,h[0],0]])[0]-tp, [top_y], bounds=(0,10))
        monte_carlo.append([*point[[0,2]], float(point[1]+fit.x[0])])
    uncertainty = np.percentile(monte_carlo,[2.5,50,97.5],axis=0).round(3).tolist()
    paving_perturb = []
    for pixels in np.array(paving_pixels):
        p = project_ground(50, pixels[None] + rng.uniform(-2,2,(250,2)))
        paving_perturb.append(np.percentile(p[:,[0,2]],[2.5,50,97.5],axis=0).round(3).tolist())
    source_observations = {
        'schemaVersion': 1, 'sourceModel': frame['sourceModel'], 'sourceTransform': tf,
        'coordinateSystem': frame['axes'],
        'ground': {'image':'aerial_f0001250.jpg','seconds':50,'imageSize':[1280,720],
                   'planeY':0,'pixels':paving_pixels,
                   'policyZh':'只取红框前方实际可辨的局部铺地；树遮后角不闭合成整个方形广场。'},
        'monument': {'fitImage':'aerial_f0001350.jpg','fitSeconds':54,'basePixel':base_pixel.tolist(),
                     'topPixel':top_pixel.tolist(),'heldOutImage':'aerial_f0001300.jpg','heldOutSeconds':52,
                     'heldOutBasePixel':held_base.tolist(),'heldOutTopPixel':held_top.tolist(),
                     'heightAssumptionZh':'像台脚近地Y0，像体大体竖直；只解锚点和竖向包络，不作雕塑表面扫描。'},
        'homographyReview': {'status':'not_accepted_insufficient_unoccluded_common_ground_controls',
            'reasonZh':'57.5秒红框至少一个接近圆棚的角被树冠/枝条遮住；50秒对应后角同样遮挡。可辨三角/推测交点不能替代4个独立地面控制，本轮不发布该帧的地面单应。'},
        'canopiesSourceOnly': [
            {'id':'canopy-west','centerPixel':[946,548],'ellipseRadiiPixels':[40,43]},
            {'id':'canopy-east','centerPixel':[1034,551],'ellipseRadiiPixels':[39,42]},
            {'id':'canopy-front','centerPixel':[1007,612],'ellipseRadiiPixels':[55,54]}],
        'canopiesImage':'reference/spatial-layout/routes/frames/aerial-057500.jpg',
        'canopiesImageSize':[1920,1080],
        'canopiesPolicyZh':'三个独立圆棚顶部，前棚比后侧两棚略大；此处只有图像位置关系，无合格全校米制屋顶坐标，不按Y0投。',
    }
    dump(OUT/'observations.json',source_observations)
    evidence=['aerial:50','aerial:52','aerial:54','aerial:57.5','immersive:327','immersive:355','pano:4712c49ee900a84f']
    paint_pixels=[[418,606],[418,642],[478,656],[551,596]]
    paint=project_ground(50,paint_pixels)
    features=[{'id':'garden-b-statue-forecourt-visible-paving','entityId':'garden-boxue-chaoyue',
       'name':'博学—超越庭园像前可见铺地','kind':'walkway','polygon':paving[:,[0,2]].round(3).tolist(),
       'planeY':0,'sourceImage':'aerial_f0001250.jpg','sourcePixels':paving_pixels,'sourceSeconds':50,
       'color':'#bcb9af',
       'evidence':evidence,'height':.075,'partial':True,
       'notesZh':'已注册50秒相机反投近地平面；仅为可见铺地片段，红框完整后角和植被下步道仍未定。',
       'pixelPerturbation2Pixels95Percent':paving_perturb},
       {'id':'garden-b-red-paving-border-visible','entityId':'garden-boxue-chaoyue',
        'name':'像前铺地红边可见三侧','kind':'paint-line','polyline':paint[:,[0,2]].round(3).tolist(),
        'sourceImage':'aerial_f0001250.jpg','sourcePixels':paint_pixels,'sourceSeconds':50,
        'planeY':0,'widthEstimate':.12,'evidence':evidence,'partial':True,
        'color':'#895658',
        'notesZh':'红边只记录两条整侧与一条局部侧；树后第四角不补，线宽0.12m为外观估计。'}]
    result={'schemaVersion':'garden-b-visible-1.0','id':'garden-boxue-chaoyue','name':'博学—超越庭园',
        'sourceModel':frame['sourceModel'],'sourceTransform':tf,'coordinateSystem':frame['axes'],
        'status':'registered-side-view-ground-fragment-with-held-out-monument-check',
        'features':features,
        'monument':{'id':'garden-b-confucius-anchor','center':anchor[[0,2]].round(3).tolist(),
          'baseY':0,'topYEstimate':round(top_y,3),'verticalEnvelopeFitPixels':height_fit.fun.tolist(),
          'positionAndHeightP025MedianP975':uncertainty,'appearanceSource':'pano:4712c49ee900a84f:l',
          'evidence':evidence,'renderByDefault':False,
          'geometryPolicyZh':'位置/竖向包络可供校核，像台宽度与人物表面未量；默认仅地面铺地，不自动生成雕塑。'},
        'canopiesSourceOnly':source_observations['canopiesSourceOnly'],
        'sourceObservations':'reference/spatial-layout/gardens-b-review/observations.json',
        'evidence':evidence,
        'limitationsZh':['近地平面以操场解得的Y0为假设，庭园局部高差另留±0.25m敏感性；整体尺度约±15%。',
          '阴影增强仅用于读点，坐标始终对应原始1280×720帧；图像未产生新像素结构。',
          '52秒像台脚/像顶完全留出；低残差只支持这一局部锚，不证明完整广场或圆棚高度。',
          '三圆棚只保留57.5秒像素位置关系，不套地面单应、不复制A棚、不补整庭园种植岛。']}
    dump(ROOT/'src/data/reconstructed-garden-b.json',result)
    report={'status':'accepted-local-ground-fragment-monument-envelope-only',
        'independentImage':'aerial_f0001300.jpg','heldOutBase':{'observed':held_base.tolist(),'predicted':predicted_base.tolist(),'residualPixels':base_error},
        'heldOutTop':{'observed':held_top.tolist(),'predicted':predicted_top.tolist(),'residualPixels':top_error},
        'monumentFitTopResidualPixels':float(np.linalg.norm(height_fit.fun)),
        'monumentTopYEstimate':top_y,'baseAnchor':anchor.tolist(),
        'pixelAndGroundHeightPerturbation':{'samples':250,'pixelsUniformPlusMinus':2,'groundPlaneUniformPlusMinus':.25,
            'positionXZAndTopYP025MedianP975':uncertainty,'notIncluded':'Global camera/systematic calibration and approx +/-15% uniform scale uncertainty'},
        'homographyAccepted':False,'canopyWorldGeometryAccepted':False}
    dump(OUT/'validation.json',report)
    font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',18)
    for sec in [50,52,54]:
        src=ROOT/'artifacts/group-sfm/aerial-campus-coarse/images'/f'aerial_f{sec*25:07d}.jpg'
        image=Image.open(src).convert('RGB');draw=ImageDraw.Draw(image)
        uv=reproject(sec,paving);draw.line([tuple(p)for p in uv]+[tuple(uv[0])],fill='#5df5c0',width=3)
        draw.line([tuple(p)for p in reproject(sec,paint)],fill='#ff8e99',width=2)
        for point,color in [(reproject(sec,[anchor])[0],'#ffbd55'),(reproject(sec,[anchor+[0,top_y,0]])[0],'#ffbd55')]:
            x,y=point;draw.ellipse((x-4,y-4,x+4,y+4),outline=color,width=2)
        if sec==52:
            for point in [held_base,held_top]:
                x,y=point;draw.rectangle((x-3,y-3,x+3,y+3),outline='#ff6fe0',width=2)
        draw.rectangle((0,0,1280,32),fill='#15302b')
        draw.text((10,2),f'{sec}秒：绿=局部铺地；黄=像台/像顶包络；52秒紫点完全留出',font=font,fill='white')
        image.save(OUT/f'accepted-reprojection-{sec}.jpg',quality=96)
    overhead=Image.open(ROOT/'reference/spatial-layout/routes/frames/aerial-057500.jpg').convert('RGB')
    draw=ImageDraw.Draw(overhead)
    for n,canopy in enumerate(source_observations['canopiesSourceOnly']):
        x,y=canopy['centerPixel'];rx,ry=canopy['ellipseRadiiPixels'];draw.ellipse((x-rx,y-ry,x+rx,y+ry),outline='#f9b757',width=4);draw.text((x-10,y-15),str(n+1),font=font,fill='#f9b757')
    draw.rectangle((0,0,1920,36),fill='#15302b');draw.text((10,3),'57.5秒：三个圆棚仅记录源像素相对关系，尚无全校米制屋顶定位',font=font,fill='white')
    overhead.save(OUT/'three-canopies-source-only.jpg',quality=96)
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__': main()
