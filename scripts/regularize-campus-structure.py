#!/usr/bin/env python3
"""Apply the user's square-building prior to interpreted geometry, not scans.

Original camera observations and meshes are untouched. Shared wing edges and
the library's genuine curved entrance remain explicitly connected.
"""
from pathlib import Path
import copy
import hashlib
import json
import numpy as np
import cv2

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reference/spatial-layout/regularization'


def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def rectangle(x0,z0,x1,z1):
    # Clockwise order starting at the south-east corner, matching library
    # front-window indexing; individual source parts use their own order below.
    return [[x1,z1],[x0,z1],[x0,z0],[x1,z0]]


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    frame_path=ROOT/'src/data/reconstructed-frame.json'
    landmarks_path=ROOT/'src/data/reconstructed-landmarks.json'
    frame=json.loads(frame_path.read_text());landmarks=json.loads(landmarks_path.read_text())
    suggestions=json.loads((ROOT/'reference/spatial-layout/sports-access-review/building-access-suggestions.json').read_text())
    index=next(i for i,p in enumerate(landmarks['features'])if p['id']=='fieldside-long-building')
    old_lab=landmarks['features'][index]
    if not any(np.asarray(old_lab['polygon']).shape==np.asarray(p).shape and np.allclose(old_lab['polygon'],p)
               for p in [suggestions['originalPart']['polygon'],suggestions['revisedPart']['polygon']]):
        raise ValueError('Unreviewed lab baseline; do not silently replace independent changes')
    landmarks['features'][index]=copy.deepcopy(suggestions['revisedPart'])
    for label,data in [('frame',frame),('landmarks',landmarks)]:
        path=OUT/f'baseline-{label}.json'
        if not path.exists():save(path,data)
    baseline_frame=json.loads((OUT/'baseline-frame.json').read_text())
    baseline_landmarks=json.loads((OUT/'baseline-landmarks.json').read_text())
    raw_parts={p['id']:p for o in baseline_frame['objects']for p in o.get('parts',[])}
    raw_parts.update({p['id']:p for p in baseline_landmarks['features']})
    targets={};reasons={}
    # Preserve the U's shared inner edge, the measured mean outer-wall depth,
    # its independent roof height, and the wing's orthogonal common direction.
    p=np.array(raw_parts['boxue-south-wing']['polygon']);a,b=p[:2]
    unit=(b-a)/np.linalg.norm(b-a);normal=np.array([-unit[1],unit[0]])
    width=float(np.mean([(p[2]-b)@normal,(p[3]-a)@normal]))
    targets['boxue-south-wing']=np.array([a,b,b+normal*width,a+normal*width]).round(6).tolist()
    reasons['boxue-south-wing']='保留内廊接边和实点支持的平均墙深，将两端不等的投影外墙校成矩形；屋面高度不改。'

    # These library wings form one rectilinear return around an open forecourt.
    # The original entrance arc itself is retained, adjusting shared endpoints.
    targets['library-front-long-wing']=rectangle(29.2,58.13,58.3,72.8)
    targets['library-rear-return']=[[58.3,98.4],[45.0,98.4],[45.0,72.8],[58.3,72.8]]
    frame_target=[[53.0,72.8],[30.0,72.8],[30.0,76.4],[53.0,76.4]]
    # The return already owns the x>=45 portion at the same roof height.
    # Keep one roof surface there while the framework spans both same-level wings.
    targets['library-inner-cross-wing']=[[45.0,72.8],[30.0,72.8],[30.0,76.4],[45.0,76.4]]
    targets['library-stair-tower']=[[30.5,64.65],[27.5,64.65],[27.5,58.13],[30.5,58.13]]
    curve=copy.deepcopy(raw_parts['library-curved-entrance']['polygon'])
    curve[0]=[29.2,72.8];curve[1]=[15.871,72.8];curve[-1]=[29.2,58.13]
    targets['library-curved-entrance']=curve
    transform=cv2.getPerspectiveTransform(np.array(raw_parts['library-inner-cross-wing']['polygon'],np.float32),
        np.array(frame_target,np.float32))
    for key,part in raw_parts.items():
        if key.startswith('library-roof-frame-'):
            targets[key]=cv2.perspectiveTransform(np.array([part['polygon']],np.float64),transform)[0].round(6).tolist()
    # Keep the science wing's height tiers and the exterior missing corner.
    # Diagonal hand-traced cutoffs are converted to explicit square returns.
    targets.update({
        'science-east-step-back':[[34.5,97.7],[34.5,109.1],[26.4,109.1],[26.4,97.7]],
        'science-east-step-near':[[34.5,106.7],[34.5,115.0],[26.4,115.0],[26.4,106.7]],
        'science-east-step-back-main-continuation':[[22.84,100.88],[26.4,100.88],[26.4,109.1],[22.84,109.1]],
        'science-east-step-near-main-continuation':[[22.84,109.1],[26.4,109.1],[26.4,115.0],[22.84,115.0]],
        'science-east-two-floor-tip':[[34.5,97.7],[45.0,97.7],[45.0,98.4],[48.0,98.4],[48.0,107.7],[34.5,107.7]],
        'library-science-corner-link':[[48.0,98.4],[53.06,98.4],[53.06,104.164],[48.0,104.164]],
    })
    changes=[]
    all_parts=[p for o in frame['objects']for p in o.get('parts',[])]+landmarks['features']
    for part in all_parts:
        key=part['id']
        if key not in targets:continue
        before=raw_parts[key]['polygon'];after=targets[key]
        current=part['polygon']
        accepted=[before,after]+([frame_target]if key=='library-inner-cross-wing'else[])
        if not any(np.asarray(current).shape==np.asarray(candidate).shape and np.allclose(current,candidate,atol=1e-5)for candidate in accepted):
            raise ValueError(f'Unreviewed geometry changed since regularization baseline: {key}')
        part['polygon']=after
        part['regularizationSource']='src/data/structure-regularization.json'
        part['regularizationPolicyZh']=reasons.get(key,'用户方正先验：墙边平行/直角，保持分翼、退台和露天前场；原影像轮廓保留，不当作新的相机标定。')
        a=np.array(before);b=np.array(after)
        displacement=float(np.linalg.norm(a-b,axis=1).max())if a.shape==b.shape else None
        changes.append(dict(partId=key,beforePolygon=before,afterPolygon=after,maximumVertexDisplacement=displacement,
            reasonZh=part['regularizationPolicyZh']))
    # The triangular/oblique edge of the partially hidden low boundary roof
    # is an observation envelope. Interpret a straight-walled one-storey body.
    north_path=ROOT/'src/data/reconstructed-north-access.json'
    north=json.loads(north_path.read_text());low=north['objects'][0]['parts'][0]
    low_baseline=OUT/'baseline-boundary-low.json'
    if not low_baseline.exists():save(low_baseline,copy.deepcopy(north))
    raw_low=json.loads(low_baseline.read_text())['objects'][0]['parts'][0]
    low['polygon']=[[57.2,-31.6],[64.6,-31.6],[64.6,5.2],[57.2,5.2]]
    low['regularizationSource']='src/data/structure-regularization.json'
    low['notesZh']='用户确认的一层边界楼，屋面高度由38条三维轨迹支持；树遮下墙体按规整矩形解释，保持路侧净空。原不规则屋缘另存，不把投影斜边当歪墙。'
    for f in north['features']:
        if f['id']=='girls-boxue-east-corner-turn':
            f['polygon']=[[50.8,-38.0],[56.8,-38.2],[56.8,-31.6],[55.6,-29.8],[51.4,-29.8]]
            note=' 按规整边界楼保留转弯净空，外侧边界仍属约略路口解释。'
            if note not in f['notesZh']:f['notesZh']+=note
    save(north_path,north)
    # Preserve the real heights of the parapet observations while making the
    # interpreted wall segment follow the now straight rectangular facade.
    facade=np.array(targets['boxue-south-wing'])[[3,2]]
    obs=json.loads((ROOT/'src/data/boxue-parapet-observations.json').read_text())
    detail=dict(partId='boxue-south-observed-parapet-edge',facadeXZ=facade.tolist(),
        policyZh='原三角化顶高保留；解释模型中的水平位置投到规整墙线，原始点与实景网格不改。')
    result=dict(schemaVersion=1,sourceTransform=frame['transform']['rawToCampus'],
        authorization=dict(date='2026-10-27',claimZh='其他楼比较方正，斜可能是视角问题，道路基本直，可以适当想象补全'),
        changes=changes,detailOverrides=[detail],
        boundaryLow=dict(beforePolygon=raw_low['polygon'],afterPolygon=low['polygon'],height=low['height']),
        labRefinement=dict(source='reference/spatial-layout/sports-access-review/building-access-suggestions.json',
            beforePolygon=suggestions['originalPart']['polygon'],afterPolygon=suggestions['revisedPart']['polygon'],
            opening=suggestions['revisedPart']['openings']),
        limitationsZh=['规整的是可编辑建筑解释，不修改COLMAP相机、实际点云或观测网格。',
            '不将每栋楼强行旋转成同一方向；本来已为矩形的楼体保持自身轻微方向差异。',
            '图书馆真实弧形入口保留；后翼、退台、切缺和楼间空地仍分别建模。'])
    save(frame_path,frame);save(landmarks_path,landmarks)
    save(ROOT/'src/data/structure-regularization.json',result)
    save(OUT/'review.json',result)
    print(json.dumps(dict(regularizedParts=len(changes),labWidth=8.6,boundaryBody='rectangular',sourceScansModified=False)))


if __name__=='__main__':main()
