#!/usr/bin/env python3
"""Source-constrained northern sports buildings; no edits to shared geometry.

Uses the real aerial-014 selected local reconstruction, independently aligned
to campus, for roof heights. Original coarse registered cameras project the
visible roof/parapet outlines. Hidden rear walls and orthogonal simplification
are explicitly interpreted. The white building is user-confirmed school
property; its function is unknown and its height remains estimated.
"""
import json
import os
from pathlib import Path
os.environ.setdefault('OMP_NUM_THREADS', '4')
import numpy as np
import pycolmap
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reference/spatial-layout/north-sports-review'
DATA=ROOT/'src/data/reconstructed-north-sports.json'


def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def inside(point,poly):
    x,y=point;yes=False
    for a,b in zip(poly,poly[1:]+poly[:1]):
        if (a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:yes=not yes
    return yes


def rectangle(x0,x1,z0,z1):return [[x0,z0],[x1,z0],[x1,z1],[x0,z1]]


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    frame=json.load(open(ROOT/'src/data/reconstructed-frame.json'))
    al=json.load(open(OUT/'local-alignment/alignment.json'))
    if al['status']!='accepted-local-alignment':raise ValueError('Actual local reconstruction alignment not accepted')
    rec=pycolmap.Reconstruction(ROOT/frame['sourceModel'])
    byname={x.name:x for x in rec.images.values()}
    tf=frame['transform']['rawToCampus'];s=tf['scale'];R=np.array(tf['rotation']);T=np.array(tf['translation'])
    local=pycolmap.Reconstruction(ROOT/al['sourceModel'])
    ltf=al['localToCampus'];ls=ltf['scale'];lr=np.array(ltf['rotation']);lt=np.array(ltf['translation'])
    lim=next(x for x in local.images.values() if x.name=='aerial_f0002000.jpg')
    tracks=[]
    for point in lim.points2D:
        if not point.has_point3D():continue
        q=local.points3D[point.point3D_id]
        tracks.append(dict(localPointId=int(point.point3D_id),sourcePixel=point.xy.tolist(),
            campusXYZ=(ls*(lr@q.xyz)+lt).tolist(),trackLength=q.track.length(),reprojectionErrorPixels=float(q.error)))

    def unproject(pixels,name,y):
        im=byname[name];cam=rec.cameras[im.camera_id];c=s*(R@im.projection_center())+T
        rays=np.c_[cam.cam_from_img(np.asarray(pixels,float)),np.ones(len(pixels))]@im.cam_from_world().rotation.matrix()@R.T
        d=(y-c[1])/rays[:,1]
        if np.any(d<=0):raise ValueError('Plane behind camera')
        return (c+d[:,None]*rays)[:,[0,2]].round(5).tolist()

    def project(polygon,name,y):
        p=np.asarray(polygon,float);xyz=np.c_[p[:,0],np.full(len(p),y),p[:,1]]
        im=byname[name];cam=rec.cameras[im.camera_id]
        raw=(xyz-T)@R/s;v=raw@im.cam_from_world().rotation.matrix().T+im.cam_from_world().translation
        return cam.img_from_cam(v)

    fits=[]
    for fid,roi,band,note in [
        ('west-roof',[[450,0],[600,0],[638,24],[591,53],[450,22]],[9.15,10.15],
         '西段灰色平屋面内区；高女儿墙/前壁柱点另留，不将墙顶当整片屋面。'),
        ('east-roof',[[611,63],[830,106],[803,150],[767,138],[737,115],[686,127],[641,103]],[10.2,11.4],
         '东段露出平屋面；ROI与圆弧筒檐部分交叠，高约13m点归圆筒，不混入该屋面。'),
        ('round-stair-roof',[[727,125],[780,130],[758,163],[712,179],[680,170],[704,138]],[12.8,13.7],
         '较高圆弧楼梯筒屋面，前缘高差/檐口并入完整尾部分布；不是按竖窗分格计楼层。')]:
        candidates=[p for p in tracks if inside(p['sourcePixel'],roi) and p['trackLength']>=4 and p['reprojectionErrorPixels']<=1]
        retained=[p for p in candidates if band[0]<=p['campusXYZ'][1]<=band[1]]
        if len(retained)<4:raise ValueError(f'{fid}: insufficient actual roof tracks')
        y=np.array([p['campusXYZ'][1] for p in retained])
        fits.append(dict(id=fid,sourceModel=al['sourceModel'],sourceImage=lim.name,sourceSeconds=80,
            roiPixels=roi,selectionMethod='manually distinguished roof component; explicit height band excludes adjacent wall/tower, all candidates retained',
            acceptedHeightBand=band,notesZh=note,candidateCount=len(candidates),retainedCount=len(retained),
            heightMedian=float(np.median(y)),heightP10P90=np.quantile(y,[.1,.9]).tolist(),
            allCandidateTracks=[dict(p,retained=p in retained) for p in candidates]))
    roof_heights={x['id']:x['heightMedian'] for x in fits}
    wh=roof_heights['west-roof'];eh=roof_heights['east-roof'];sh=roof_heights['round-stair-roof']
    # Source observations remain separate from the orthogonal assembly.
    # West roof's high front parapet is not its lower internal flat surface.
    traces=[
        dict(id='dining-west-outline',sourceImage='aerial_f0002050.jpg',seconds=82,planeY=10.95,
             planeRole='front-parapet-and-roof-perimeter-height-approximation',
             pixels=[[329,96],[379,45],[580,86],[526,137]],
             notesZh='西主段外围高墙/檐顶轮廓，按10.95m轮廓层反投；内平屋面实际约9.6m，分开记录。'),
        dict(id='dining-east-outline',sourceImage='aerial_f0002050.jpg',seconds=82,planeY=eh,
             planeRole='east-flat-roof',pixels=[[540,150],[589,86],[842,142],[790,203]],
             notesZh='东主段实际可见平屋面包络；前东角被高圆筒遮住，取可见边延长交点，仍为解释。'),
        dict(id='dining-round-stair-outline',sourceImage='aerial_f0002050.jpg',seconds=82,planeY=sh,
             planeRole='higher-round-stair-roof',pixels=[[670,222],[675,207],[722,162],[765,172],[761,192],[717,237],[690,246]],
             notesZh='高圆弧筒的独立屋缘，与主屋面分层；曲面前端按多折点而非整圆占地。'),
        dict(id='dining-low-attached-roof',sourceImage='aerial_f0002050.jpg',seconds=82,planeY=3.6,
             planeRole='low-attached-roof-estimated',pixels=[[713,349],[741,336],[775,351],[750,368]],
             notesZh='圆筒东南侧近地低附体露出屋面；3.6m取邻近实际局部点约3–4m范围的截面估计，不声称独立屋面拟合。'),
        dict(id='north-white-outline',sourceImage='aerial_f0002050.jpg',seconds=82,planeY=11.2,
             planeRole='estimated-height-not-reconstructed-white-roof',pixels=[[67,25],[278,69],[356,28],[169,0]],
             notesZh='白楼三排窗，后屋缘被画框截断；11.2m为三层楼高/屋缘关系估计，没有真实屋面轨迹支持。用户已确认属于学校，用途仍未知。'),
    ]
    for tr in traces:
        tr['rawCampusXZ']=unproject(tr['pixels'],tr['sourceImage'],tr['planeY'])
        tr['planeSensitivity']={str(h):unproject(tr['pixels'],tr['sourceImage'],tr['planeY']+h) for h in [-.5,.5]}

    # Axis-aligned parts follow the explicit user regularity prior.  Shared
    # middle edge replaces a sub-2m roof-plane readout gap, not a real lane.
    wp=np.asarray(traces[0]['rawCampusXZ']);ep=np.asarray(traces[1]['rawCampusXZ'])
    joint=round((wp[:,0].max()+ep[:,0].min())/2,3)
    x0=round(wp[:,0].min(),3);x1=round(ep[:,0].max(),3)
    z0=round(np.median([wp[1,1],wp[2,1],ep[1,1],ep[2,1]]),3)
    z1=round(np.median([wp[0,1],wp[3,1],ep[0,1],ep[3,1]]),3)
    evidence=['aerial:76','aerial:80','aerial:82','pano:bc4fb12b3d87ba04:f','pano:e00e6c91ece85ab5','pano:525d922b025a6f58']
    reliability='真实局部三维屋面点及注册相机轮廓约束；方正墙脚、背侧和窗/檐口截面含估计，整体尺度约±15%'
    def part(pid,name,poly,h,floors,kind='high-wing',**extras):
        return dict(id=pid,name=name,polygon=poly,height=round(h,4),baseY=0,floors=floors,kind=kind,
            evidence=evidence,reliability=reliability,**extras)
    # Rounded southern end of the eastern stair tower.  Back meets dining
    # body; its observed outline is not replaced by a full cylinder.
    sp=np.asarray(traces[2]['rawCampusXZ']);cx=float((sp[:,0].min()+sp[:,0].max())/2)
    radius=float((sp[:,0].max()-sp[:,0].min())/2);back=z1-.25
    front=float(np.max(sp[:,1]));cz=front-radius
    stair=[[round(cx-radius,4),back],[round(cx+radius,4),back]]
    stair += [[round(cx+radius*np.cos(a),4),round(cz+radius*np.sin(a),4)] for a in np.linspace(0,np.pi,9)]
    lowp=np.asarray(traces[3]['rawCampusXZ']);low=rectangle(round(lowp[:,0].min(),3),round(lowp[:,0].max(),3),round(lowp[:,1].min(),3),round(lowp[:,1].max(),3))
    parts=[part('dining-west-hall','餐厅西段两层大厅',rectangle(x0,joint,z0,z1),wh,2,
                roofHeight=wh,frontParapetTopEstimate=10.95,
                notesZh='屋面低于前缘壁柱/高檐；大厅为两层高窗空间，不作三四层普通教室。'),
           part('dining-east-hall','餐厅东段两层大厅',rectangle(joint,x1,z0,z1),eh,2,roofHeight=eh),
           part('dining-east-round-stair','餐厅东端圆弧楼梯筒',stair,sh,2,
                notesZh='楼梯筒比主屋顶高，正面连续竖窗不能按分格数认定4层。'),
           part('dining-east-low-annex','餐厅东端低附体',low,3.6,1,kind='low-wing',
                heightStatus='photo-proportion-and-nearby-local-points-estimate',
                notesZh='小附体可见面，不扩成绕餐厅通路；不能堵北操场围网入口。')]
    # The initial axis-aligned roof rectangle projected 0.1--0.5m beyond
    # the real southern wall. Fit that facade from actual local 82.08s tracks,
    # independently of the pre-existing apron; do not cut a wall to a road.
    wi=next(i for i in local.images.values() if i.name=='aerial_f0002052.jpg')
    wall_roi=[[80,76],[278,121],[308,178],[101,137]]
    wall_points=[]
    for point in wi.points2D:
        if not point.has_point3D() or not inside(point.xy,wall_roi):continue
        q=local.points3D[point.point3D_id];v=ls*(lr@q.xyz)+lt
        if q.track.length()<4 or q.error>1 or not 1.2<v[1]<10.5:continue
        wall_points.append(dict(localPointId=int(point.point3D_id),sourcePixel=point.xy.tolist(),
            campusXYZ=v.tolist(),trackLength=q.track.length(),reprojectionErrorPixels=float(q.error)))
    wp3=np.array([p['campusXYZ'] for p in wall_points]);xz=wp3[:,[0,2]]
    rng=np.random.default_rng(22);permutation=rng.permutation(len(xz));train_idx=permutation[:int(len(xz)*.7)];hold_idx=permutation[int(len(xz)*.7):]
    train=xz[train_idx];best=None
    for _ in range(1000):
        a,b=train[rng.choice(len(train),2,replace=False)];v=b-a
        if np.linalg.norm(v)<3:continue
        normal=np.array([-v[1],v[0]])/np.linalg.norm(v);keep=np.abs((train-a)@normal)<.25
        if best is None or keep.sum()>best.sum():best=keep
    if best is None or best.sum()<30:raise ValueError('White wall lacks actual 3D support')
    centre=train[best].mean(0);_,_,vt=np.linalg.svd(train[best]-centre);u=vt[0]
    if u[0]<0:u=-u
    n=np.array([-u[1],u[0]]);distance=-centre@n
    white=np.asarray(traces[4]['rawCampusXZ']);along=white@u
    back=float(np.median(white[[2,3]]@n));front=float(-distance)
    whitepoly=np.array([u*along.min()+n*back,u*along.max()+n*back,
                        u*along.max()+n*front,u*along.min()+n*front]).round(5).tolist()
    residual=np.abs(xz@n+distance)
    wall_fit=dict(sourceModel=al['sourceModel'],sourceImage=wi.name,seconds=82.08,roiPixels=wall_roi,
        method='vertical-plane RANSAC in horizontal XZ, then PCA on training inliers; 30 percent track holdout',
        candidates=len(wall_points),trainingCount=len(train_idx),trainingInliers=int(best.sum()),
        horizontalNormal=n.tolist(),planeOffset=float(distance),planeConvention='nX*x+nZ*z+d=0',
        directionDegrees=float(np.degrees(np.arctan2(u[1],u[0]))),
        holdoutResidualMetres={'count':len(hold_idx),'median':float(np.median(residual[hold_idx])),
            'p95':float(np.quantile(residual[hold_idx],.95)),'within03m':int((residual[hold_idx]<.3).sum())},
        records=[dict(p,residualToPlaneMetres=float(residual[i]),split='train' if i in train_idx else 'holdout') for i,p in enumerate(wall_points)],
        notesZh='真实窗框/墙面点的近竖直立面，窗口凹进与离群未删；后墙深度仍由屋缘近似。没有使用旧操场铺地轮廓来拟合或裁切白楼。')
    whitepart=part('north-white-main','操场北侧白楼（用途待核）',whitepoly,11.2,3,
        heightStatus='estimated-no-roof-point-fit',renderByDefault=True,
        wallFitSource='reference/spatial-layout/north-sports-review/observations.json:whiteFrontWallFit',
        roofHeightEstimate=11.2,
        notesZh='前墙线由实际局部三维立面点独立拟合，前后墙保持平行、两侧正交；北侧后墙与11.2m楼高仍估计。旧北端铺地有窗点误投地问题，不据此缩白楼。')
    facade=[
        dict(partId='dining-west-hall',edgeIndex=2,endpoints=[parts[0]['polygon'][2],parts[0]['polygon'][3]],
             orientation='south / +Z / sports-facing',windowRows=2,windowBayCount=5,
             sourceImage='aerial_f0002050.jpg',sourceSeconds=82,
             sourceFrontTopEndpoints=[[328,94],[534,141]],
             sourceFrontBaseEndpoints=[[337,174],[539,274]],
             windowHeightRangesEstimate=[[1.4,4.1],[5.8,8.6]],pilasters='white/pale projecting strips at bay boundaries; taller than actual recessed roof',
             notesZh='两排大窗、约5个可辨开间；受透视与遮挡，列数不当作精确柱网。'),
        dict(partId='dining-east-hall',edgeIndex=2,endpoints=[parts[1]['polygon'][2],parts[1]['polygon'][3]],
             orientation='south / +Z / sports-facing',windowRows=2,windowBayCount=3,
             sourceImage='aerial_f0002050.jpg',sourceSeconds=82,
             sourceFrontTopEndpoints=[[540,150],[669,204]],sourceFrontBaseEndpoints=[[548,281],[661,345]],
             windowHeightRangesEstimate=[[1.4,4.8],[6.4,9.4]],
             notesZh='靠圆筒一端约三组大窗及独立窄端窗，背侧不按镜像复制。'),
        dict(partId='dining-east-round-stair',surface='southern-round-front',windowRows=None,windowBayCount=1,
             sourceImage='aerial_f0002050.jpg',sourceSeconds=82,sourceVerticalWindowEndpoints=[[681,285],[676,375]],
             notesZh='一条竖向窄窗分格带；全景bc4/f弧墙“学生餐厅”字牌及右侧带小檐窗口可补。'),
        dict(partId='north-white-main',edgeIndex=2,endpoints=[whitepoly[2],whitepoly[3]],
             windowRows=3,windowBayCount=6,windowHeightRangesEstimate=[[.8,2.5],[4.1,5.9],[7.6,9.3]],
             sourceImage='aerial_f0002050.jpg',sourceSeconds=82,
             sourceFrontTopEndpoints=[[67,27],[280,75]],sourceFrontBaseEndpoints=[[94,137],[313,180]],
             entryCanopy='small green shed over central double-door and three/four visible front steps',
             notesZh='三排窗由放大原图直接确认；用户已确认归学校，用途仍未知；前墙采用实际局部三维立面线。')]
    objects=[dict(id='student-dining',name='学生餐厅',type='building',parts=parts,
         renderByDefault=True,evidence=evidence,reliability=reliability,
         identity=dict(status='directly-readable-sign',sceneId='bc4fb12b3d87ba04',face='f',text='学生餐厅'),
         notesZh=['餐厅由至少两层高窗大厅、较高东端圆弧楼梯筒及低附体组成，不能以外接矩形统一高程。',
                  '原屋面边/退台与画框截断保留；背墙按可见平屋面与用户方正先验解释，不含校外住宅高层。']),
        dict(id='north-sports-white-building',name='操场北侧白楼（用途待核）',type='building',
             parts=[whitepart],renderByDefault=True,identityStatus='school-confirmed-function-unknown',
             campusOwnership='user-confirmed-school-building',
             evidence=['aerial:82','user:north-sports-white-school-building'],
             reliability='用户确认属于学校、三排窗可见；实际三维墙面拟合，后屋缘及高程为估计',
             notesZh=['用户2026-10-28回复：也属于学校，具体做什么不知道。仅建已圈定白楼，不将后方住宅高层纳入校园。'])]
    whitepart['evidence']=['aerial:82','user:north-sports-white-school-building']
    source_cameras=[]
    for name in ['aerial_f0002000.jpg','aerial_f0002050.jpg']:
        im=byname[name];cam=rec.cameras[im.camera_id]
        source_cameras.append(dict(image=name,imageId=im.image_id,cameraId=im.camera_id,size=[cam.width,cam.height],
            cameraModel=cam.model.name,params=cam.params.tolist(),cameraFromWorldRotation=im.cam_from_world().rotation.matrix().tolist(),
            cameraFromWorldTranslation=im.cam_from_world().translation.tolist()))
    result=dict(schemaVersion='north-sports-buildings-1.0',coordinateSystem=frame['axes'],sourceTransform=tf,
        sourceModel=frame['sourceModel'],actualLocalModel=al['sourceModel'],localToCampus=ltf,
        sourceObservations='reference/spatial-layout/north-sports-review/observations.json',
        objects=objects,features=[],facades=facade,
        userConfirmations=[dict(id='user:north-sports-white-school-building',date='2026-10-28',
            replyZh='也属于，具体是干什么的不知道',appliesTo='north-sports-white-building',
            establishes='school-ownership-only-not-function-or-dimensions')],
        unresolved=[dict(id='north-white-function',notesZh='用户确认白楼归校，但用途未知；不阻止已见楼体建模。'),
                    dict(id='dining-back-and-west-connection',notesZh='背侧街墙与餐厅后附体不全可见；不据形体接近断言楼内互通。')],
        limitationsZh=['高度来自真实aerial014局部点经独立Sim3到校园；留出中位0.139m/P95约0.795m不代表绝对米制精度，最大离群保留。',
            '整体校园尺度仍约±15%；墙脚由屋缘向下解释，檐口退距、后侧和正交规整含近似。',
            '西内屋面与较高女儿墙分开记录；小附体与白楼无独立合格屋面拟合，明确为估计。白楼前墙有真实三维立面点，但不能据此声称屋顶实测。',
            '全景用于身份、门窗、瓷砖、通行语义，未把未通过的全景pose当三维测量。'])
    save(DATA,result)
    save(OUT/'observations.json',dict(sourceCameras=source_cameras,roofTraces=traces,heightFits=fits,whiteFrontWallFit=wall_fit,
        localAlignment='reference/spatial-layout/north-sports-review/local-alignment/alignment.json',
        assemblyInterpretation=dict(sharedMainJointX=joint,frontZ=z1,backZ=z0,
            notesZh='两主段原反投轮廓有约1–2米差，按同一餐厅连续墙及方正先验共边；不是抹去已证街巷。白楼与餐厅仍独立。'),facades=facade))
    # Review projections use the exact registered source cameras. They include
    # the draft hidden candidate explicitly, not the public production model.
    font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',18)
    for name,sec in [('aerial_f0002000.jpg',80),('aerial_f0002050.jpg',82),('aerial_f0001900.jpg',76)]:
        board=Image.open(ROOT/'artifacts/group-sfm/aerial-campus-coarse/images'/name).convert('RGB');d=ImageDraw.Draw(board)
        for obj in objects:
            for q in obj['parts']:
                p=project(q['polygon'],name,q['height']);color='#ffc94b' if obj['id']=='student-dining' else '#f095e7'
                d.line([tuple(v) for v in p]+[tuple(p[0])],fill=color,width=2)
                mid=p.mean(0)
                if 0<mid[0]<1280 and 30<mid[1]<720:d.text(tuple(mid),q['id'],font=font,fill=color)
        d.rectangle((0,0,1280,30),fill='#183432');d.text((10,2),f'{sec}秒：黄=餐厅分体；紫=三层白楼（用户确认归校、用途未知）；含规整近似',font=font,fill='white')
        board.save(OUT/f'assembly-projection-{sec:03d}.jpg',quality=95)
    print(json.dumps({'objects':[(o['id'],o['renderByDefault']) for o in objects],
        'parts':[(p['id'],p['height'],p['polygon']) for p in parts],
        'actualRoofFits':[(q['id'],q['retainedCount'],q['heightMedian']) for q in fits]},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
