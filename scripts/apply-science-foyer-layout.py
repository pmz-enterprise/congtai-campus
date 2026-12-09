#!/usr/bin/env python3
"""Reproducible science foyer interpretation: rectangular body + short front arc.
Only science-entry/low roof connection and their interpretation metadata change.
Actual observations, main/tier footprints, observatory measurements stay raw.
"""
from pathlib import Path
import json,math,copy,hashlib
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'reference/spatial-layout/science-foyer-review';PATH=ROOT/'src/data/reconstructed-landmarks.json'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,data):
 text=json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
 if not p.exists()or p.read_text()!=text:p.write_text(text)
def main():
 OUT.mkdir(parents=True,exist_ok=True);data=json.load(open(PATH));old=copy.deepcopy(data)
 baseline=OUT/'before-reconstructed-landmarks.json'
 if not baseline.exists():baseline.write_bytes(PATH.read_bytes())
 axis=-2.519;half=10.25;front=78.25;rear=99.0;rx=6.75;depth=4.95;segments=24
 left,right=axis-half,axis+half
 polygon=[[right,rear],[left,rear],[left,front],[axis-rx,front]]
 for i in range(1,segments+1):
  theta=math.pi*(1-i/segments);polygon.append([round(axis+rx*math.cos(theta),6),round(front-depth*math.sin(theta),6)])
 polygon.append([right,front]);end=3+segments
 layout={'schemaVersion':1,'axisX':axis,'body':{'leftX':left,'rightX':right,'frontZ':front,'rearZ':rear,'width':2*half,'rectangularMainPolygon':[[right,rear],[left,rear],[left,front],[right,front]]},
 'frontArc':{'centerXZ':[axis,front],'radiusX':rx,'depthZ':depth,'startIndex':3,'endIndex':end,'segmentCount':segments,'tipXZ':[axis,front-depth],'shape':'short-half-ellipse','width':2*rx},
 'straightShoulders':{'widthEach':half-rx,'edgeIndices':[2,end]},'straightSideEdgeIndices':[1,len(polygon)-1],
 'skylight':{'leftX':axis-3.7,'rightX':axis+3.7,'frontZ':80.8,'rearZ':97.5},
 'frontColumns':{'x':[axis-4.25,axis+4.25],'z':74.85,'radius':.32,'topY':4.5},
 'mainCurtainWall':{'centerX':axis,'width':5.2,'bottomY':3.55,'topY':12.35},
 'observatoryDisplayCenterX':axis,'observatoryMeasuredCenterXZ':[-4.15660686337707,103.69229333237107],
 'observatoryPolicyZh':'仅解释性primitive视觉轴向主路对齐；源science-observatory.json、实际点云、测量值和原z/y均保留。',
 'sourcePolicyZh':'用户明确前厅矩形主体/两侧直肩/只有最前端短拱；138航拍与门厅全景支持，尺寸为解释性规整，不强调到旧相机误差为零。',
 'evidence':['aerial:118','aerial:138','immersive:164','immersive:190','pano:f9e5567f855fab44','pano:46d527f0fd082167'],
 'sourceFrame':'src/data/reconstructed-frame.json:transform.rawToCampus','sourceTransform':json.load(open(ROOT/'src/data/reconstructed-frame.json'))['transform']['rawToCampus'],
 'applyScript':'scripts/apply-science-foyer-layout.py','mainBodyAndSteppedWingsUnchanged':True}
 parts={p['id']:p for p in data['features']};entry=parts['science-entry'];entry['polygon']=polygon
 entry['notesZh']='矩形主厅宽20.5m、约20.75m长，两前角有各3.5m直肩，中间仅13.5m宽短弧凸出。中轴与主路X=-2.519一致，屋高仍5.971m。源描边与实际轨迹保留，规整坐标为用户与多源影像支持的解释。'
 entry['reviewedFeatureSource']='reference/spatial-layout/science-foyer-review/assembly-proposal.json';entry['interpretationGeometry']='rectangle-two-shoulders-short-front-arc';entry['axisX']=axis
 main=parts['science-main'];frontline=main['polygon'][2:4]
 def main_z(x):
  a,b=frontline;return a[1]+(x-a[0])*(b[1]-a[1])/(b[0]-a[0])
 connection=parts['science-entry-roof-connection'];connection['polygon']=[[right,rear],[left,rear],[left,round(main_z(left),6)],[right,round(main_z(right),6)]]
 connection['notesZh']='同前厅矩形后边直接接主楼北墙；低接缝仍单独开放廊板/边柱，不扩成主楼或穿行巷。前厅本轮规整后接缝随同宽度更新，主楼/退台足迹不动。'
 data['scienceFoyerGeometry']=layout
 assert all(p==next(q for q in data['features']if q['id']==p['id'])for p in old['features']if p['id']not in['science-entry','science-entry-roof-connection'])
 for id_ in['science-entry','science-entry-roof-connection']:
  a=next(p for p in old['features']if p['id']==id_);b=parts[id_]
  for key in['tracedPolygon','heightFit','height','baseY','observedFloors','evidence']:
   assert a.get(key)==b.get(key),(id_,key)
 save(PATH,data)
 proposal={'schemaVersion':1,'status':'applied','axisX':axis,'body':layout['body'],'frontArc':layout['frontArc'],'scienceEntryPolygon':polygon,'lowConnectionPolygon':connection['polygon'],'layout':layout,
 'currentProblems':{'oldRearCenterX':(-14.627+6.777)/2,'oldSkylightCenterX':(-9.65+1.1)/2,'oldSignCenterX':-4.6,'oldFrontColumnCenterX':(-10.1+1.5)/2,'oldCentralCurtainCenterX':(-6.29-1.09)/2},
 'keptSourceKeys':['tracedPolygon','heightFit','sourcePixels','observatory measurements','science-main and all stepped wings'],
 'pipelineZh':'在legacy regularize、align/bilateral后、道路前运行本apply；旧regularizer不覆盖entry，主楼和东退台不动，无需restore或弱化guard。',
 'roadInterfaceZh':'弧顶端X=-2.519/Z73.3，恰接本轮主路末端；前厅主地坪仍高0.14，入口台阶/中央门保持可辨，不把主路延穿玻璃屋顶厅。',
 'uncertaintyZh':'真实138屋面平面投影提示弧前缘约Z72.45，现取73.3保留现主路接口，差约.85m作为屋檐/平面高度与规整估计，未伪称严格重投影。'}
 save(OUT/'assembly-proposal.json',proposal)
 print(json.dumps({'status':'applied','axisX':axis,'entryVertices':len(polygon),'arcRange':[3,end],'bodyWidth':2*half,'shoulderWidths':half-rx,'changed':old!=data,'sourceSha256':sha(PATH)},ensure_ascii=False))
if __name__=='__main__':main()
