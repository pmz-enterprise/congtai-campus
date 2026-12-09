#!/usr/bin/env python3
"""Preserve independent physical-identity review of local garden experiments."""
from pathlib import Path
import json
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.optimize import least_squares
from PIL import Image,ImageDraw,ImageFont

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'artifacts/detailed-reconstruction/garden-panorama'
PANO=ROOT/'reference/panorama/cm720-201998c0555be124'


def main():
    auto_path=ROOT/'artifacts/panorama-localization-v2/immersive017-model1-correction-lightglue-results.json'
    auto=json.loads(auto_path.read_text())['scenes'][0]['joint']
    manual_path=OUT/'manual-trackplane/registration.json';manual=json.loads(manual_path.read_text())
    C=np.array(manual['cameraCenterLocal']);R=np.array(manual['panoramaToLocalRotation']);F=Rotation.from_euler('y',180,degrees=True).as_matrix()
    rows=auto['inlierCorrespondences'];X=np.array([r['rawPoint']for r in rows]);uv=np.array([r['queryPixel']for r in rows])/1536*2560
    v=(X-C)@R@F;pred=v[:,:2]/v[:,2,None]*1280+1280
    review={
      16933:('flower-fence','repeated-wire-motif-not-independent-identity','花栏重复拱形；不凭RANSAC当唯一地物'),
      3787:('standing-ac','physical-object-identity-supported','同一双风扇立式空调上沿，部件身份可辨；子像素纹理位置仍自动'),
      3727:('standing-ac','physical-object-identity-supported','同一立式外机右上框，和3787属于同一件物体'),
      6209:('far-pergola','not-unique-enough','远端木/格架点，局部纹理相似不能单独认证'),
      3763:('ivy-wall','cross-season-natural-texture-uncertain','爬山虎根茎/叶片纹理，跨时段变化'),
      21468:('far-pergola','not-unique-enough','远端铺地/木框底，几何近似且不是新独立建筑'),
      6149:('ivy-wall','cross-season-natural-texture-uncertain','窗上叶片纹理，不作固定硬控制'),
      3792:('standing-ac','physical-object-identity-supported','同一立式外机下部，仍属同一件物体'),
      16919:('flower-fence','repeated-wire-motif-not-independent-identity','花栏线交点，重复结构；与3581同query坐标'),
      3581:('flower-fence','duplicate-query-and-nearly-duplicate-track','和16919同query原坐标且源点相同，不能作为独立票'),
      16734:('flower-fence','repeated-wire-motif-not-independent-identity','花栏下部重复横线'),
      18658:('hedge','cross-season-natural-texture-uncertain','绿篱叶片，不是独特固定地标'),
      17837:('ivy-wall','cross-season-natural-texture-uncertain','墙边树根/藤条自然纹理，不能当唯一构件'),
      17576:('ivy-wall','cross-season-natural-texture-uncertain','树干/根茎纹理，原图不能确认同一细点')}
    audit=[]
    for r,p,q in zip(rows,pred,uv):
        family,decision,note=review[r['point3DId']]
        audit.append(dict(point3DId=r['point3DId'],family=family,identityDecision=decision,reviewZh=note,
            queryPixel2560=q.tolist(),originalAutoQueryPixel1536=r['queryPixel'],sourceImages=r['sourceImages'],
            rawPoint=r['rawPoint'],manualRLPredictedPixel2560=p.tolist(),manualRLResidualPixels=float(np.linalg.norm(p-q))))
    # Diagnostic only: independent orientation of b at the same candidate center.
    # It does not modify known cube face yaw or turn weak points into controls.
    bearings=np.c_[(uv-1280)/1280,np.ones(len(uv))];bearings/=np.linalg.norm(bearings,axis=1,keepdims=True)
    def error(p):
        b=(X-C)@Rotation.from_rotvec(p).as_matrix();b/=np.linalg.norm(b,axis=1,keepdims=True);return(b-bearings).ravel()
    o=least_squares(error,Rotation.from_matrix(R@F).as_rotvec(),loss='soft_l1',f_scale=.004)
    rb=Rotation.from_rotvec(o.x).as_matrix();delta=Rotation.from_matrix((R@F).T@rb)
    e=np.linalg.norm(error(o.x).reshape(-1,3),axis=1)
    diagnostic=dict(method='Fit b-face orientation only at fixed manual r/l center, original 90deg intrinsics; diagnostic weak automatic points only',
        relativeRotationAngleDegrees=float(np.degrees(delta.magnitude())),relativeEulerXYZDegrees=delta.as_euler('xyz',degrees=True).tolist(),
        bearingResidualMedianDegrees=float(np.degrees(2*np.arcsin(np.median(e)/2))),
        qualification='Not a correction of cube geometry; discrepancy may arise from point identity, local SfM drift, track-plane depth or image stitching. Does not accept any new camera.')
    im=Image.open(PANO/'scenes/4712c49ee900a84f/l3/pano_b.png').convert('RGB');d=ImageDraw.Draw(im);font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',18)
    for row in audit:
        x,y=row['queryPixel2560'];px,py=row['manualRLPredictedPixel2560'];color='#ffe45b'if row['identityDecision']=='physical-object-identity-supported'else'#f4a477'
        d.ellipse((x-6,y-6,x+6,y+6),outline=color,width=2);d.line((x,y,px,py),fill='#e74cec',width=2);d.text((x+7,y),str(row['point3DId']),font=font,fill='red')
    im.resize((1280,1280)).save(OUT/'b-auto-points-vs-manual-rl.jpg')
    fits=[r for r in manual['correspondences']if r['role']=='fit'];held=[r for r in manual['correspondences']if r['role']=='heldout'];hardheld=[r for r in held if r['object']!='trashcan-independent'];third=[r for r in held if r['object']=='trashcan-independent']
    result=dict(schemaVersion='garden-panorama-review-1',sceneId='4712c49ee900a84f',pose=dict(accepted=False,status='partial-r-l-source-constrained-candidate-only',centerLocal=manual['cameraCenterLocal'],panoramaToLocalRotation=manual['panoramaToLocalRotation'],coordinateFrame='Original immersive017 model1, arbitrary units; no campus registration'),
        actualComponent=dict(model=manual['sourceModel'],registeredImages=71,points3D=23180,correction='Old script used model0 containing only 2 images. Earlier failed reports are preserved; they do not describe selected component1.'),
        sourcePaths=dict(manualControls='artifacts/detailed-reconstruction/garden-panorama/manual-controls-trackplane.json',manualResult=str(manual_path.relative_to(ROOT)),autoCandidate=str(auto_path.relative_to(ROOT)),sourcePlaneSweep='artifacts/detailed-reconstruction/garden-b-stereo/plane-sweep-017-hi/'),
        manualExperiment=dict(fitCount=len(fits),fitObjects=sorted({r['object']for r in fits}),fitMedianAngularDegrees=manual['fitMedianAngularDegrees'],fitMaxAngularDegrees=manual['fitMaxAngularDegrees'],
            withheldHardPartCount=len(hardheld),withheldHardPartMedianDegrees=float(np.median([r['angularErrorDegrees']for r in hardheld])),withheldHardPartMaxDegrees=float(max(r['angularErrorDegrees']for r in hardheld)),
            differentObjectFootCheck=[dict(id=r['id'],minimumRayAngleDegrees=r['minimumRayAngleDegrees'],sourceRmsPixels=r['sourceRmsPixels'],angularErrorDegrees=r['angularErrorDegrees'],panoramaResidualPixels=r['panoramaResidualPixels'],caution='trashcan is movable and visibly dented between sources; a coarse third-object test, never a fixed survey control')for r in third],
            trackPlaneSource='Nine actual AC surface tracks; small SVD plane stabilizes weak 0.6-1.1degree manual two-view depth; not a white-model surface'),
        automaticBReview=dict(rawCount=len(audit),distinctQueryLocations=len({tuple(r['originalAutoQueryPixel1536'])for r in audit}),
            strongPhysicalObjectFamilies=1,strongIdentityCandidatePoints=3,
            correctionZh='14个registered track是14个局部重建ID，不等于14个正确且独立的跨源物件。一个完全重复query坐标、多处相近/重叠SIFT和花栏重复纹理已标记，3个可辨硬件点仍都来自同一外机。',
            medianResidualToManualRLPixels=float(np.median(np.linalg.norm(pred-uv,axis=1))),maximumResidualToManualRLPixels=float(np.max(np.linalg.norm(pred-uv,axis=1))),rows=audit),
        independentFaceOrientationDiagnostic=diagnostic,
        verdictZh='r/l上空调与像台可支持一个近似局部候选；不同物件垃圾桶/接地和b面不能一致验证，整站pose仍accepted=false。不可据此把全景与整个局部扫描称完全重合。',
        canopyCandidate=dict(path='public/reconstruction/detailed/garden-b/canopy-candidate.json',geometry='public/reconstruction/detailed/garden-b/canopy-candidate.glb',type='source-constrained-approximate-canopy',notScan=True,notDependentOnRejectedPanoramaPose=True),
        limitationsZh=['手工两视图AC角交会角弱，初稿失败完整保留在manual-registration；像台原三角化也只有约1.86degree。','不认定b面系统偏移源于cube公式；本轮未改变90degree cube内参/相邻面旋转。','先前初点选相邻窗角错误已显式排除并保留，不为减残差删掉证据。','小面深度/局部相机自标定/自动错配/全景拼接均可能贡献，现证据不足以归因。','图景仍在017原模型单位；无global位置、比例或米制扫描推断。'])
    (OUT/'review.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    # Compact independent different-object card using only originals and explicit overlays.
    board=Image.new('RGB',(1800,1250),'#f0f2f4');draw=ImageDraw.Draw(board);zh=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',22)
    cards=[('r面：Gree外机实角/网罩留出',OUT/'manual-trackplane/panorama-r-controls.jpg',(260,610,550,800)),('l面：孔子像/台座部分留出',OUT/'manual-trackplane/panorama-l-controls.jpg',(560,530,700,755)),('b面：不同物件垃圾桶接地留出',OUT/'manual-trackplane/panorama-b-controls.jpg',(700,680,930,930)),('351.33秒拟合棚缘',OUT/'canopy/free-disk-plane/rim-fit-immersive_f0010540.jpg',(830,15,1280,160)),('354.33秒拟合棚缘',OUT/'canopy/free-disk-plane/rim-fit-immersive_f0010630.jpg',(0,0,700,190)),('353.67秒独立棚缘留出',OUT/'canopy/free-disk-plane/rim-fit-immersive_f0010610.jpg',(500,0,1120,140))]
    draw.text((18,15),'庭园局部真实坐标：全景候选仍未全站通过；单棚圆盘另有视频多视图约束',font=zh,fill='#233b50')
    for i,(title,path,box)in enumerate(cards):
        x=i%3*600;y=i//3*540+65;pic=Image.open(path).crop(box);pic.thumbnail((570,460));board.paste(pic,(x+(600-pic.width)//2,y+42+(460-pic.height)//2));draw.text((x+12,y),title,font=zh,fill='#233b50')
    draw.text((15,1160),'拟合点低误差 ≠ 整站相机已定位；总 pose.accepted=false。圆盘是近似源约束几何，非扫描补面。',font=zh,fill='#9d3227')
    board.save(OUT/'garden-panorama-review-contact.jpg',quality=94)
    print(json.dumps({k:v for k,v in result.items()if k in['pose','actualComponent','manualExperiment','independentFaceOrientationDiagnostic']},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
