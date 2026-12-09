#!/usr/bin/env python3
"""One visible Boxue parapet edge: manual multiview triangulation + holdout.

49.92/54.08 s are their own registered local cameras. The 52 s observations
never fit the corner points. Roof deck Y14.165 is separate from parapet tops.
"""
import os
os.environ.setdefault('OPENBLAS_NUM_THREADS','2')
os.environ.setdefault('OMP_NUM_THREADS','4')
from pathlib import Path
import json
import numpy as np
import pycolmap
from scipy.optimize import least_squares
from PIL import Image,ImageDraw,ImageFont

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'artifacts/detailed-reconstruction/boxue'
OUT=BASE/'parapet-review'


def main():
    OUT.mkdir(exist_ok=True)
    alignment=json.load(open(BASE/'alignment.json'));tf=alignment['localToCampus']
    scale,R,t=tf['scale'],np.array(tf['rotation']),np.array(tf['translation'])
    reconstruction=pycolmap.Reconstruction(ROOT/alignment['sourceModel'])
    images={int(im.name[8:15]):im for im in reconstruction.images.values()}
    observations={
       'west-visible-corner':{1248:[276,332],1300:[319,308],1352:[362,281]},
       'east-visible-corner':{1248:[718,398],1300:[682,428],1352:[631,435]},
       'middle-roof-ridge-front-intersection':{1248:[570,373],1300:[554,383],1352:[535,376]},
    }
    def project(frame,raw):
        im=images[frame];camera=reconstruction.cameras[im.camera_id]
        return camera.img_from_cam(im.cam_from_world()*raw)
    def solve(observed):
        rays=[];centres=[]
        for frame in [1248,1352]:
            im=images[frame];camera=reconstruction.cameras[im.camera_id]
            ray=im.cam_from_world().rotation.matrix().T@np.r_[camera.cam_from_img(np.array(observed[frame],float)),1]
            ray/=np.linalg.norm(ray);rays.append(ray);centres.append(im.projection_center())
        A=np.vstack([np.eye(3)-np.outer(ray,ray)for ray in rays])
        b=np.concatenate([(np.eye(3)-np.outer(ray,ray))@centre for ray,centre in zip(rays,centres)])
        start=np.linalg.lstsq(A,b,rcond=None)[0]
        fit=least_squares(lambda raw:np.r_[project(1248,raw)-observed[1248],project(1352,raw)-observed[1352]],start)
        return fit,scale*(R@fit.x)+t,float(np.degrees(np.arccos(np.clip(rays[0]@rays[1],-1,1))))
    rng=np.random.default_rng(42);results=[]
    for identity,observed in observations.items():
        fit,campus,parallax=solve(observed)
        held=project(1300,fit.x)
        trials=[]
        for _ in range(350):
            perturbed={f:np.array(p)+rng.uniform(-1.5,1.5,2)for f,p in observed.items()}
            _,point,_=solve(perturbed);trials.append(point)
        results.append({'id':identity,'observations':[{ 'image':images[f].name,'seconds':f/25,'pixel':p,
              'role':'independent-held-out-view'if f==1300 else 'triangulation-fit'}for f,p in observed.items()],
            'rawLocalPoint':fit.x.tolist(),'campusPoint':campus.tolist(),
            'fitResidualPixels':fit.fun.tolist(),'fitRmsPixels':float(np.sqrt(np.mean(fit.fun**2))),
            'triangulationAngleDegrees':parallax,'heldOutPredictionPixel':held.tolist(),
            'heldOutResidualPixels':float(np.linalg.norm(held-observed[1300])),
            'pixelPerturbation':{'trials':350,'uniformPixelPlusMinus':1.5,
                'campusP025MedianP975':np.percentile(trials,[2.5,50,97.5],axis=0).tolist(),
                'maximumDistanceFromNominalMetres':float(np.max(np.linalg.norm(np.array(trials)-campus,axis=1)))}})
    west,east,middle=[np.array(p['campusPoint'])for p in results]
    fraction=float(np.dot(middle-west,east-west)/np.dot(east-west,east-west))
    nearest=west+fraction*(east-west)
    distance=float(np.linalg.norm(middle-nearest))
    # A separate midpoint checks the end-defined segment; it never pulls it
    # toward a forced straight wall or creates an artificial concave corner.
    line_checks=[]
    for frame in [1248,1300,1352]:
        a,b=project(frame,results[0]['rawLocalPoint']),project(frame,results[1]['rawLocalPoint'])
        p=np.array(observations['middle-roof-ridge-front-intersection'][frame])
        delta=b-a;f=float(np.dot(p-a,delta)/np.dot(delta,delta))
        q=a+f*delta
        line_checks.append({'image':images[frame].name,'pointId':'middle-roof-ridge-front-intersection',
            'fittedIntoEndSegment':False,'perpendicularResidualPixels':float(np.linalg.norm(p-q))})
    base_y=14.165;thickness=.12
    direction=east[[0,2]]-west[[0,2]];direction/=np.linalg.norm(direction)
    normal=np.array([-direction[1],direction[0]])*thickness/2
    vertices=[]
    for point in [west,east]:
        for offset in [-normal,normal]:
            for y in [base_y,point[1]]:vertices.append([point[0]+offset[0],y,point[2]+offset[1]])
    # Two side strips plus top/bottom/end faces. The thickness is an explicit
    # cross-section estimate, not a triangulated face or hidden roof completion.
    faces=[[0,4,1],[4,5,1],[2,3,6],[3,7,6],[1,5,3],[5,7,3],
           [0,2,4],[2,6,4],[0,1,2],[1,3,2],[4,6,5],[6,7,5]]
    accepted=max(r['heldOutResidualPixels']for r in results)<3 and max(c['perpendicularResidualPixels']for c in line_checks)<5
    result={'schemaVersion':1,'entityId':'boxue','id':'boxue-south-front-visible-parapet',
      'status':'multiview-supported-visible-edge-approximate-thin-wall'if accepted else 'needs-review',
      'sourceAlignment':'artifacts/detailed-reconstruction/boxue/alignment.json',
      'sourceModel':alignment['sourceModel'],'sourceTransform':alignment['sourceTransform'],'localToCampus':tf,
      'points':results,'independentMiddlePointToEndLineDistanceMetres':distance,
      'independentMiddlePointResidualXYZMetres':(middle-nearest).tolist(),'middleImageLineChecks':line_checks,
      'proposedThinWall':{'baseY':base_y,'thicknessEstimate':thickness,
          'observedTopEdge':[west.tolist(),east.tolist()],
          'vertices':vertices,'triangles':faces,'endpointHeightsAboveBase':[float(west[1]-base_y),float(east[1]-base_y)],
          'renderByDefault':False,'kind':'observed-parapet-edge-with-estimated-thickness'},
      'evidence':['aerial:49.92','aerial:52','aerial:54.08','local-detail:boxue'],
      'limitationsZh':['只观察正面一段檐口/女儿墙顶边，不延到背面或整圈，不从单墙面射线推全部最高沿。',
          '两端用49.92/54.08真实同名角点三角化，52整帧留出；中间屋脊相交点独立检查端点定义线，不参与端点拟合。',
          '手工角点约±1.5px扰动另存，薄墙截面0.12m是估计；细黑边与白角混像会影响读点。',
          '中间点与端线约0.24m差异包含屋脊交接宽度和观测误差，未强弯墙或声称厘米级边线。',
          '可见东端x约47.28，未延长到现白模末端48.27；两者仍有单体几何差异，真实观测mesh用于核对。',
          '底Y14.165来自内屋面近似，不是周边最高沿。此薄wall是受约束的解释性细部，不是全表面扫描。',
          '西端高度95%范围跨过内屋面Y14.165，只能看作渐薄边段；东端高出基面约0.657m的证据更强，不把西端正高73mm称为精密实测。']}
    for path in[ROOT/'src/data/boxue-parapet-observations.json',OUT/'observations.json']:
        path.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',18)
    for frame in [1248,1300,1352]:
        board=Image.open(ROOT/'artifacts/local-sfm-v1/aerial-009/images'/images[frame].name).convert('RGB');draw=ImageDraw.Draw(board)
        endpoints=[tuple(project(frame,p['rawLocalPoint']))for p in results[:2]]
        draw.line(endpoints,fill='#67ffb1',width=3)
        for point in results:
            xy=project(frame,point['rawLocalPoint']);x,y=xy;draw.ellipse((x-3,y-3,x+3,y+3),outline='#67ffb1',width=2)
            observed=np.array(observations[point['id']][frame]);x,y=observed;draw.rectangle((x-3,y-3,x+3,y+3),outline='#ff89d1',width=1)
        draw.rectangle((0,0,1280,32),fill='#17372b');draw.text((10,2),f'{frame/25:.2f}秒：绿=两端实景三角化边；粉=人工观测；52秒整帧留出',font=font,fill='white')
        board.save(OUT/f'edge-check-{frame/25:.2f}.jpg',quality=96)
    print(result['status'],'midline distance',distance,'line checks',line_checks)
    print([(r['id'],r['campusPoint'],r['heldOutResidualPixels'],r['pixelPerturbation']['campusP025MedianP975'])for r in results])


if __name__=='__main__':main()
