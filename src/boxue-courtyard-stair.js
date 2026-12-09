import * as THREE from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import data from './data/boxue-courtyard-stair.json';
import {paintStairWalkingSurfaces} from './stair-walking-surface.js';

/** Display-only replacement; retain raw frame and source reconstruction. */
export function prepareCourtyardStairDisplay(objects,context=data) {
  const p=context.lower;
  return objects.map(object=>object.id!==context.entityId?object:{...object,
    stairDisplayReview:{sourceData:context.sourceData??'src/data/boxue-courtyard-stair.json',supersededPartIds:context.supersededDisplayPartIds},
    parts:object.parts.filter(part=>!context.supersededDisplayPartIds.includes(part.id)).map(part=>{
      if(!p.enabled||part.id!==p.attachmentPartId)return part;
      const a=part.polygon[1],b=part.polygon[2],dz=b[1]-a[1];
      const railLevels=part.blueRailLevels??[part.height/2,part.height];
      const north=p.mouthXZ[1]-p.width/2,south=p.mouthXZ[1]+p.width/2;
      const opening=(lo,hi,level,access)=>({pathIndex:0,
        fractionRange:[(lo-a[1])/dz,(hi-a[1])/dz].sort((a,b)=>a-b),levels:[level],
        connectsTo:`${context.entityId}-courtyard-switchback-stair`,access,
        notesZh:'按本层实际梯口留缺口，边界对齐梯侧栏，不在无到达梯跑处断栏。'});
      return {...part,blueRailOpenings:[...(part.blueRailOpenings??[]).filter(item=>item.connectsTo!==`${context.entityId}-courtyard-switchback-stair`),
        opening(north,south,railLevels[0],'second-floor-two-flights'),
        opening(north,north+p.flightWidth,railLevels[1],'third-floor-north-return-only')]};
    })});
}

export function prepareBoxueStairDisplay(objects) {
  return prepareCourtyardStairDisplay(objects,data);
}

const materials={
  concrete:new THREE.MeshStandardMaterial({color:'#c4c5bc',roughness:.95}),
  tread:new THREE.MeshStandardMaterial({color:'#a6ada0',roughness:.93}),
  blue:new THREE.MeshStandardMaterial({color:'#347eaf',roughness:.65,metalness:.12}),
  steel:new THREE.MeshStandardMaterial({color:'#347eaf',roughness:.68,metalness:.45}),
  steelTread:new THREE.MeshStandardMaterial({color:'#347eaf',roughness:.82,metalness:.4}),
  canopy:new THREE.MeshStandardMaterial({color:'#73aeb9',roughness:.32,metalness:.05,
    transparent:true,opacity:.52,depthWrite:false,side:THREE.DoubleSide}),
};
function batch(name,system,context=data) {
  const group=new THREE.Group(),buckets=new Map();group.name=name;
  group.userData={entityId:context.entityId,kind:'interpreted-source-constrained-stair',system,
    sourceData:context.sourceData??'src/data/boxue-courtyard-stair.json',evidence:context.sourceIds,
    limitationsZh:context.limitationsZh,confirmedTopologyZh:context.confirmedTopologyZh};
  function add(geometry,material,component) {
    const g=geometry.index?geometry.toNonIndexed():geometry;if(g!==geometry)geometry.dispose();
    if(!buckets.has(material))buckets.set(material,{geometries:[],components:[],count:0});
    const b=buckets.get(material);b.geometries.push(g);
    b.components.push({...component,vertexStart:b.count,vertexCount:g.attributes.position.count});
    b.count+=g.attributes.position.count;
  }
  function box(center,size,material,role,fields={},rotationX=0) {
    const g=new THREE.BoxGeometry(...size);g.rotateX(rotationX);g.translate(...center);
    add(g,material,{role,center,size,rotationX,...fields});
  }
  function member(a,b,width,role,fields={},material='blue') {
    const start=new THREE.Vector3(...a),end=new THREE.Vector3(...b),direction=end.clone().sub(start);
    const g=new THREE.BoxGeometry(width,direction.length(),width);
    g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,1,0),direction.normalize()));
    g.translate(...start.add(end).multiplyScalar(.5).toArray());add(g,material,{role,from:a,to:b,...fields});
  }
  function slab(polygon,top,material,role,fields={}) {
    const thickness=material==='canopy'?.025:material==='steelTread'?.08:.18;
    const s=new THREE.Shape();polygon.forEach(([x,z],i)=>i?s.lineTo(x,-z):s.moveTo(x,-z));s.closePath();
    const g=new THREE.ExtrudeGeometry(s,{depth:thickness,bevelEnabled:false,steps:1});g.rotateX(-Math.PI/2);g.translate(0,top-thickness,0);
    add(g,material,{role,polygon,topY:top,...fields});
  }
  function finish() {
    for(const [key,b] of buckets) {
      const geometry=mergeGeometries(b.geometries,false);b.geometries.forEach(g=>g.dispose());
      geometry.computeBoundingBox();geometry.computeBoundingSphere();
      const mesh=new THREE.Mesh(geometry,materials[key]);mesh.name=`${name}-${key}`;
      mesh.castShadow=key!=='canopy';mesh.receiveShadow=true;
      mesh.userData={...group.userData,partId:mesh.name,detailMaterial:key,components:b.components};group.add(mesh);
    }
    return paintStairWalkingSurfaces(group);
  }
  return {group,add,box,member,slab,finish};
}

function railing(B,a,b,fields={}) {
  for(const dy of [.12,.55,1.0])B.member([a[0],a[1]+dy,a[2]],[b[0],b[1]+dy,b[2]],.042,'stair-handrail',fields);
  const length=Math.hypot(b[0]-a[0],b[2]-a[2]),count=fields.curved?1:Math.max(1,Math.ceil(length/.17));
  for(let i=fields.skipStart?1:0;i<=count;i++) {
    const t=i/count,p=a.map((n,k)=>n+(b[k]-n)*t);
    B.member([p[0],p[1]+.12,p[2]],[p[0],p[1]+1,p[2]],.024,'stair-baluster',fields);
  }
}

function lowerConcreteStair(context=data) {
  const p=context.lower,B=batch(`${context.entityId}-lower-rounded-stair`,'lower-concrete-1-to-3',context);
  const x0=-p.width/2,x1=p.width/2,w=p.flightWidth,z0=0,z1=p.runMetres;
  const arc=Array.from({length:25},(_,i)=>{const a=Math.PI*i/24;return [p.width/2*Math.cos(a),z1+p.width/2*Math.sin(a)];});
  const records=[];
  for(let storey=0;storey<p.fullFloorTopY.length-1;storey++) {
    const bottom=p.fullFloorTopY[storey],top=p.fullFloorTopY[storey+1],half=(bottom+top)/2;
    for(const [flight,xa,xb,za,zb,ya,yb] of [[0,x1-w,x1,z0,z1,bottom,half],[1,x0,x0+w,z1,z0,half,top]]) {
      const count=p.risersPerFlight,rise=(yb-ya)/count,depth=Math.abs(zb-za)/count;
      for(let i=0;i<count;i++) {
        const y=ya+(i+1)*rise,z=za+(zb-za)*(i+.5)/count;
        B.box([(xa+xb)/2,y-(rise+.08)/2,z],[w,rise+.08,depth+.002],'tread','stair-tread',
          {storey,flight,stepIndex:i,topY:y,riser:rise,going:depth});
      }
      B.box([(xa+xb)/2,(ya+yb)/2-.16,(za+zb)/2],[w,.18,Math.hypot(zb-za,yb-ya)],
        'concrete','stair-inclined-soffit',{storey,flight},-Math.atan2(yb-ya,zb-za));
      for(const x of [xa,xb])railing(B,[x,ya,za],[x,yb,zb],{storey,flight});
      records.push({storey,flight,start:[(xa+xb)/2,ya,za],end:[(xa+xb)/2,yb,zb],stepCount:count,riser:rise,going:depth});
    }
    B.slab(arc,half,'concrete','rounded-half-storey-platform',{storey});
    for(let i=1;i<arc.length;i++)railing(B,[arc[i-1][0],half,arc[i-1][1]],[arc[i][0],half,arc[i][1]],{storey,curved:true,skipStart:i>1});
    railing(B,[x0+w,half,z1],[x1-w,half,z1],{storey});
  }
  // Only intermediate floors have both an outgoing and a returning run.
  // At the top the gallery rail protects the unused half and centre gap.
  for(const y of p.fullFloorTopY.slice(1,-1))railing(B,[x0+w,y,0],[x1-w,y,0],{kind:'full-floor-central-void-guard'});
  const supportTop=(p.fullFloorTopY[1]+p.fullFloorTopY[2])/2-.18;
  for(const x of [x0+.2,x1-.2])B.box([x,supportTop/2,z1+.3],[.11,supportTop,.11],'concrete','lower-half-landing-support');
  const group=B.finish();group.rotation.y=-Math.PI/2;group.position.set(p.mouthXZ[0],0,p.mouthXZ[1]);
  group.userData.flightRecords=records;group.userData.floorContactLevels=p.fullFloorTopY;
  group.userData.recordCoordinates='local; use group.matrixWorld';group.userData.reusesPartId=p.attachmentPartId;
  return group;
}

function barrelCanopy(B,xa,xb,za,zb,ya,yb,fields,context=data) {
  const radius=(xb-xa)/2+.08,cx=(xa+xb)/2,base=context.upper.canopySideClearance,vertices=[];
  const point=(t,a)=>[cx+radius*Math.cos(a),ya+(yb-ya)*t+base+radius*Math.sin(a),za+(zb-za)*t];
  for(let j=0;j<12;j++) {
    const a=Math.PI*j/12,b=Math.PI*(j+1)/12,p=point(0,a),q=point(1,a),r=point(1,b),s=point(0,b);
    vertices.push(...p,...q,...r,...p,...r,...s);
  }
  const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.Float32BufferAttribute(vertices,3));geometry.computeVertexNormals();
  B.add(geometry,'canopy',{role:'external-steel-barrel-canopy',...fields});
  for(const t of [0,.5,1]) {
    for(let j=0;j<12;j++)B.member(point(t,Math.PI*j/12),point(t,Math.PI*(j+1)/12),.026,'canopy-curved-rib',fields);
    for(const x of [cx-radius,cx+radius]) {
      const y=ya+(yb-ya)*t,z=za+(zb-za)*t;
      const p=context.upper,entryY=p.floorTopY[0],topY=p.floorTopY[1],half=(entryY+topY)/2;
      const lowerY=entryY+(half-entryY)*Math.max(0,Math.min(1,(z-p.entryZ)/(p.turnZ-p.entryZ)));
      const footY=fields.shared&&x<cx?(z<=p.entryZ+.001?topY:lowerY):y;
      const footX=Math.max(xa,Math.min(xb,x));
      B.member([footX,footY+1,z],[x,y+base,z],.032,'external-canopy-upright',fields);
    }
  }
  for(const a of [0,Math.PI/2,Math.PI])B.member(point(0,a),point(1,a),.035,'external-canopy-longitudinal',fields);
}

function upperSteelStair(context=data) {
  const p=context.upper,B=batch(`${context.entityId}-external-welded-stair`,'upper-welded-steel-3-to-4',context);
  const [bottom,top]=p.floorTopY,half=(bottom+top)/2,records=[];
  const routes=[{flight:0,x:p.westFlightX,z:[p.entryZ,p.turnZ],y:[bottom,half]},
    {flight:1,x:p.eastFlightX,z:[p.turnZ,p.entryZ],y:[half,top]}];
  for(const r of routes) {
    const [xa,xb]=r.x,[za,zb]=r.z,[ya,yb]=r.y,count=p.risersPerFlight,rise=(yb-ya)/count,depth=Math.abs(zb-za)/count;
    for(let i=0;i<count;i++) {
      const y=ya+(i+1)*rise,z=za+(zb-za)*(i+.5)/count;
      B.box([(xa+xb)/2,y-.0225,z],[xb-xa,.045,depth-.018],'steelTread','external-steel-tread',
        {flight:r.flight,stepIndex:i,topY:y,riser:rise,going:depth,openRiser:true});
      for(const dz of [-depth*.28,depth*.28])B.box([(xa+xb)/2,y+.001,z+dz],[xb-xa-.08,.007,.014],
        'steel','steel-tread-grip',{flight:r.flight,stepIndex:i});
    }
    for(const x of [xa+.035,xb-.035])B.member([x,ya-.12,za],[x,yb-.12,zb],.10,'welded-stair-stringer',{flight:r.flight},'steel');
    for(const x of [xa,xb])railing(B,[x,ya,za],[x,yb,zb],{flight:r.flight,system:'upper-steel'});
    records.push({flight:r.flight,start:[(xa+xb)/2,ya,za],end:[(xa+xb)/2,yb,zb],stepCount:count,riser:rise,going:depth});
  }
  const x0=p.westFlightX[0],x1=p.eastFlightX[1];
  B.slab([[x0,p.turnZ],[x1,p.turnZ],[x1,p.turnLandingEndZ],[x0,p.turnLandingEndZ]],half,'steelTread','external-steel-half-landing');
  for(const [a,b] of [[[x0,half,p.turnZ],[x0,half,p.turnLandingEndZ]],
    [[x0,half,p.turnLandingEndZ],[x1,half,p.turnLandingEndZ]],[[x1,half,p.turnLandingEndZ],[x1,half,p.turnZ]]])railing(B,a,b,{system:'upper-steel'});
  railing(B,[p.westFlightX[1],half,p.turnZ],[p.eastFlightX[0],half,p.turnZ],{system:'upper-steel-central-void'});
  // One shared cover follows the visible higher run, north high / south low.
  // The lower run has more headroom beneath it, not a duplicated low canopy.
  barrelCanopy(B,x0,x1,p.turnZ,p.entryZ,half,top,{shared:true,section:'higher-run-envelope'},context);
  barrelCanopy(B,x0,x1,p.turnZ,p.turnLandingEndZ,half,half,{shared:true,section:'south-turn'},context);
  barrelCanopy(B,x0,x1,p.entryZ,p.canopyLandingNorthZ,top,top,{shared:true,section:'fourth-floor-landing'},context);
  // Open access around the wall corner into the existing fourth-floor
  // balcony. The west edge at negative Z stays open; no door or wall cut.
  const contactX=p.balconyContactX;
  B.slab([[contactX,p.topLandingNorthZ],[x1,p.topLandingNorthZ],[x1,p.entryZ],[contactX,p.entryZ]],top,'steelTread','external-fourth-floor-balcony-landing',
    {connectsTo:p.exitPartId,access:'open-balcony-no-door'});
  railing(B,[contactX,top,p.topLandingNorthZ],[x1,top,p.topLandingNorthZ],{system:'upper-steel'});
  railing(B,[x1,top,p.topLandingNorthZ],[x1,top,p.entryZ],{system:'upper-steel'});
  railing(B,[contactX,top,p.entryZ],[p.eastFlightX[0],top,p.entryZ],{system:'upper-steel'});
  const support=p.outerSupportXZ;
  B.box([support[0],half/2,support[1]],[.12,half,.12],'steel','external-stair-ground-column');
  B.box([(p.wallX+support[0])/2,half-.12,support[1]],[support[0]-p.wallX,.18,.12],'steel','welded-half-landing-support-beam');
  for(const z of [p.topLandingNorthZ+.1,p.entryZ-.1])B.box([(p.wallX+x1)/2,top-.13,z],[x1-p.wallX,.18,.12],'steel','welded-wall-landing-bracket');
  // Protect the low terrace end outside the first-flight mouth.
  for(const [a,b] of [[p.wallX,p.westFlightX[0]],[p.westFlightX[1],p.lowSpanOuterX??52.7398]])railing(B,[a,bottom,1.2703],[b,bottom,1.2703],{system:'upper-steel-low-entry'});
  const group=B.finish();group.userData.flightRecords=records;group.userData.floorContactLevels=p.floorTopY;
  group.userData.entryPartId=p.entryPartId;group.userData.exitPartId=p.exitPartId;return group;
}

export function buildCourtyardStairGeometry(context=data) {
  if(context.enabled===false)return null;
  const root=new THREE.Group();root.name=`${context.entityId}-two-independent-stair-systems`;
  root.userData={entityId:context.entityId,sourceData:context.sourceData??'src/data/boxue-courtyard-stair.json',confirmedTopologyZh:context.confirmedTopologyZh,
    limitationsZh:context.limitationsZh,systems:[]};
  if(context.lower.enabled){const g=lowerConcreteStair(context);root.add(g);root.userData.systems.push({system:g.userData.system,floors:[1,2,3],floorTopY:context.lower.fullFloorTopY});}
  if(context.upper.enabled){const g=upperSteelStair(context);root.add(g);root.userData.systems.push({system:g.userData.system,floors:[3,4],floorTopY:context.upper.floorTopY});}
  return root;
}

export function createBoxueCourtyardStair(objects) {
  const entry=objects.find(o=>o.id==='boxue');if(!entry)return null;
  const root=buildCourtyardStairGeometry(data);if(root)entry.object3D.add(root);return root;
}

export const boxueStairEvidence=data;

