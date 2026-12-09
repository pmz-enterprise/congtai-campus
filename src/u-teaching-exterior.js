import * as THREE from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import observations from './data/u-teaching-exterior.json';

const materials={
  glass:new THREE.MeshStandardMaterial({color:'#385a61',roughness:.40,metalness:.08}),
  frame:new THREE.MeshStandardMaterial({color:'#c3cdc6',roughness:.72,metalness:.10}),
  bars:new THREE.MeshStandardMaterial({color:'#b4c2bb',roughness:.74,metalness:.14}),
  sill:new THREE.MeshStandardMaterial({color:'#c3c6bb',roughness:.92}),
  cabinet:new THREE.MeshStandardMaterial({color:'#c7c8b9',roughness:.87}),
  fan:new THREE.MeshStandardMaterial({color:'#596b65',roughness:.8,metalness:.12}),
  pipe:new THREE.MeshStandardMaterial({color:'#a9b7aa',roughness:.9}),
  vine:new THREE.MeshStandardMaterial({color:'#65705a',roughness:1}),
  ivy:new THREE.MeshStandardMaterial({color:'#3d5b34',roughness:1,side:THREE.DoubleSide}),
  ivyLight:new THREE.MeshStandardMaterial({color:'#5d7543',roughness:1,side:THREE.DoubleSide}),
};

function tiledWallMaterial() {
  if(typeof document==='undefined')return new THREE.MeshStandardMaterial({color:'#c6c6ba',roughness:1});
  const canvas=document.createElement('canvas');canvas.width=512;canvas.height=256;
  const c=canvas.getContext('2d');c.fillStyle='#c4c5ba';c.fillRect(0,0,512,256);
  const colors=['#c2c3b8','#c6c7bc','#c8c8bd','#c1c3b8'];
  for(let y=0;y<4;y++)for(let x=0;x<4;x++){c.fillStyle=colors[(x*7+y*3)%4];c.fillRect(x*128+1,y*64+1,126,62);}
  c.strokeStyle='#a9aea2';c.lineWidth=1;
  for(let x=0;x<=512;x+=128){c.beginPath();c.moveTo(x,0);c.lineTo(x,256);c.stroke();}
  for(let y=0;y<=256;y+=64){c.beginPath();c.moveTo(0,y);c.lineTo(512,y);c.stroke();}
  const map=new THREE.CanvasTexture(canvas);map.colorSpace=THREE.SRGBColorSpace;
  map.wrapS=map.wrapT=THREE.RepeatWrapping;map.anisotropy=4;map.name='teaching-exterior-small-tile-procedural';
  return new THREE.MeshStandardMaterial({color:'#e3e2d8',map,roughness:.98});
}

function wallFrame(part,index){
  const a=part.polygon[index],b=part.polygon[(index+1)%part.polygon.length],dx=b[0]-a[0],dz=b[1]-a[1],length=Math.hypot(dx,dz),tangent=[dx/length,dz/length];
  const center=part.polygon.reduce((s,p)=>[s[0]+p[0]/part.polygon.length,s[1]+p[1]/part.polygon.length],[0,0]);
  let normal=[-tangent[1],tangent[0]];
  if(normal[0]*((a[0]+b[0])/2-center[0])+normal[1]*((a[1]+b[1])/2-center[1])<0)normal=normal.map(v=>-v);
  return{length,tangent,normal,angle:-Math.atan2(dz,dx),at:(t,y,offset=0)=>[a[0]+dx*t+normal[0]*offset,y,a[1]+dz*t+normal[1]*offset]};
}

function batch(entityId){
  const group=new THREE.Group(),buckets=new Map();group.name=`${entityId}-outer-facade-details`;
  group.userData={entityId,sourceData:observations.sourceData,kind:'source-constrained-teaching-exterior',limitationsZh:observations.limitationsZh};
  function add(g,key,component){const geometry=g.index?g.toNonIndexed():g;if(geometry!==g)g.dispose();if(!buckets.has(key))buckets.set(key,{geometries:[],components:[],count:0});
    const b=buckets.get(key);b.geometries.push(geometry);b.components.push({...component,vertexStart:b.count,vertexCount:geometry.attributes.position.count});b.count+=geometry.attributes.position.count;}
  function box(center,size,key,angle,component){const g=new THREE.BoxGeometry(...size);g.rotateY(angle);g.translate(...center);add(g,key,{...component,center,size,rotationY:angle});}
  function member(a,b,width,key,component){const start=new THREE.Vector3(...a),end=new THREE.Vector3(...b),d=end.clone().sub(start);if(d.length()<1e-5)return;
    const g=new THREE.BoxGeometry(width,d.length(),width);g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,1,0),d.normalize()));g.translate(...start.add(end).multiplyScalar(.5).toArray());add(g,key,{...component,from:a,to:b});}
  function finish(){for(const [key,b]of buckets){const geometry=mergeGeometries(b.geometries,false);b.geometries.forEach(g=>g.dispose());geometry.computeBoundingBox();geometry.computeBoundingSphere();const mesh=new THREE.Mesh(geometry,materials[key]);
    mesh.name=`${entityId}-outer-${key}`;mesh.castShadow=!key.startsWith('ivy');mesh.receiveShadow=true;mesh.userData={...group.userData,partId:mesh.name,detailMaterial:key,components:b.components};group.add(mesh);}return group;}
  return{group,add,box,member,finish};
}

function renderFacade(B,spec,part,wallMaterial){
  const F=wallFrame(part,spec.edgeIndex),base={facadeId:spec.id,wallPartId:part.id,edgeIndex:spec.edgeIndex,
    sourceIds:spec.sourceIds,normalXZ:F.normal,confidence:spec.confidence,estimatedDimensions:true};
  const box=(t,y,size,key,offset,role,fields={})=>B.box(F.at(t,y,offset),size,key,F.angle,{...base,role,t,...fields});
  const blocked=[];
  // Keep tile appearance and original panes, but remove the tile backing at
  // real classroom windows so a hollow room never receives a painted-on pane.
  const wallHeight=part.height-.12,centerY=part.height/2+.04;
  let geometry;
  if(part.classroomVoids&&spec.bayFractions.length){
    const w=F.length/2,h=wallHeight/2,shape=new THREE.Shape([
      new THREE.Vector2(-w,-h),new THREE.Vector2(w,-h),new THREE.Vector2(w,h),new THREE.Vector2(-w,h)]);
    for(const row of spec.rows)for(const bay of row.bays){
      const x=(spec.bayFractions[bay]-.5)*F.length,y=row.centerY-centerY,dx=spec.windowWidth/2,dy=spec.windowHeight/2;
      shape.holes.push(new THREE.Path([new THREE.Vector2(x-dx,y-dy),new THREE.Vector2(x-dx,y+dy),
        new THREE.Vector2(x+dx,y+dy),new THREE.Vector2(x+dx,y-dy)]));
    }
    geometry=new THREE.ShapeGeometry(shape);
    const p=geometry.attributes.position,uv=geometry.attributes.uv;
    for(let i=0;i<p.count;i++)uv.setXY(i,(p.getX(i)+w)/(spec.wallTileSize[0]*4),(p.getY(i)+h)/(spec.wallTileSize[1]*4));
  }else{
    geometry=new THREE.PlaneGeometry(F.length,wallHeight);const uv=geometry.attributes.uv;
    for(let i=0;i<uv.count;i++)uv.setXY(i,uv.getX(i)*F.length/(spec.wallTileSize[0]*4),uv.getY(i)*wallHeight/(spec.wallTileSize[1]*4));
  }
  const wall=new THREE.Mesh(geometry,wallMaterial);wall.position.fromArray(F.at(.5,part.height/2+.04,.013));wall.rotation.y=Math.atan2(F.normal[0],F.normal[1]);
  wall.name=`${spec.id}-tile-surface`;wall.receiveShadow=true;
  wall.userData={...B.group.userData,...base,partId:wall.name,role:'outer-tiled-wall-surface'};B.group.add(wall);
  for(const row of spec.rows)for(const bay of row.bays){
    const t=spec.bayFractions[bay],w=spec.windowWidth,h=spec.windowHeight,y=row.centerY;
    const meta={windowId:`${spec.id}-f${row.floorIndex+1}-b${bay+1}`,floorIndex:row.floorIndex,bayIndex:bay,
      inferred:row.inferred,visibility:row.visibility};
    blocked.push([t-(w/2+.10)/F.length,t+(w/2+.10)/F.length,y-h/2-.10,y+h/2+.10]);
    box(t,y,[w,h,.035],'glass',.049,'window-glazing',meta);
    for(let i=0;i<=3;i++)box(t+(i/3-.5)*w/F.length,y,[.045,h+.055,.07],'frame',.086,'window-mullion',meta);
    for(const dy of [-h/2,h/2,h*.23])box(t,y+dy,[w+.05,.045,.07],'frame',.086,'window-transom',meta);
    box(t,y-h/2-.06,[w+.16,.095,.18],'sill',.085,'window-sill',meta);
    if(row.securityBars){const n=Math.ceil(w/.145);for(let i=0;i<=n;i++)box(t+(i/n-.5)*w/F.length,y,[.019,h+.04,.027],'bars',.15,'source-window-security-bar',meta);
      for(const dy of [-h*.35,h*.35])box(t,y+dy,[w,.025,.028],'bars',.15,'source-window-security-crossbar',meta);}
  }
  for(const ac of spec.airConditioners){
    const {t,centerY:y,width:w,height:h}=ac,meta={equipmentId:ac.id,visibility:ac.visibility,fanCount:ac.fanCount};
    blocked.push([t-(w/2+.15)/F.length,t+(w/2+.15)/F.length,y-h/2-.15,y+h/2+.15]);
    box(t,y,[w,h,.31],'cabinet',.24,'air-conditioner-casing',meta);
    for(let i=0;i<ac.fanCount;i++){
      const fy=y+(i-(ac.fanCount-1)/2)*h/ac.fanCount,r=Math.min(w*.34,h/ac.fanCount*.39);
      const g=new THREE.CircleGeometry(r,20);g.rotateY(Math.atan2(F.normal[0],F.normal[1]));g.translate(...F.at(t,fy,.402));B.add(g,'fan',{...base,role:'air-conditioner-fan',...meta,center:F.at(t,fy,.402)});
      for(let j=-2;j<=2;j++)box(t,fy+j*r*.30,[r*1.65,.012,.012],'cabinet',.409,'air-conditioner-fan-grille',meta);
    }
    for(const dt of [-w*.35,w*.35])box(t+dt/F.length,y-h/2-.06,[.045,.10,.39],'fan',.23,'air-conditioner-bracket',meta);
    B.member(F.at(t+w*.38/F.length,y-h*.3,.25),F.at(t+(w*.5+.13)/F.length,y-h*.7,.09),.025,'pipe',{...base,role:'local-air-conditioner-pipe',...meta});
  }
  for(const pipe of spec.pipes){
    B.member(F.at(pipe.t,pipe.bottomY,.09),F.at(pipe.t,pipe.topY,.09),pipe.diameter,'pipe',{...base,role:'source-downpipe',visibility:pipe.visibility});
    for(let y=pipe.bottomY+.4;y<pipe.topY;y+=2)box(pipe.t,y,[pipe.diameter+.07,.04,.08],'fan',.06,'downpipe-wall-clip');
    blocked.push([pipe.t-.10/F.length,pipe.t+.10/F.length,pipe.bottomY,pipe.topY]);
  }
  if(spec.ivy){const I=spec.ivy,[lo,hi]=I.tRange,[bottom,top]=I.heightRange;
    const random=k=>{const v=Math.sin(k*12.9898+spec.seed*7.31)*43758.5453;return v-Math.floor(v);};
    const cols=Math.ceil((hi-lo)*F.length/I.spacing),rows=Math.ceil((top-bottom)/I.spacing);let index=0;
    for(let row=0;row<rows;row++)for(let col=0;col<cols;col++){
      const id=++index,t=lo+(col+.5+(random(id)-.5)*.8)/cols*(hi-lo),y=bottom+(row+.5+(random(id+17)-.5)*.8)/rows*(top-bottom);
      const noise=.12*Math.sin(t*F.length*.7+y*.3)+.10*Math.cos(t*F.length*1.4-y*.83);
      if(random(id+31)>I.density+noise)continue;
      const radius=.23+.045*random(id+49),margin=radius*1.55;
      if(blocked.some(([a,b,c,d])=>t+margin/F.length>a&&t-margin/F.length<b&&y+margin>c&&y-margin<d))continue;
      const centre=F.at(t,y,.14+random(id+71)*.055);
      const verts=[];
      // Several small lobed leaves per cluster, with independently varied
      // tilt and spacing, prevent a repeated ribbon or giant leaf pattern.
      for(let k=0;k<7;k++){
        const dx=(random(id*11+k)-.5)*radius*1.7,dy=(random(id*13+k)-.5)*radius*1.7,s=radius*(.75+.20*random(id*19+k));
        const points=[[0,-.75],[-.6,-.05],[-.47,.45],[-.10,.29],[0,.7],[.10,.29],[.47,.45],[.6,-.05]];
        const c=[centre[0]+F.tangent[0]*dx,centre[1]+dy,centre[2]+F.tangent[1]*dx];
        for(let j=0;j<points.length;j++){
          const a=points[j],b=points[(j+1)%points.length];verts.push(...c,
            c[0]+F.tangent[0]*a[0]*s,c[1]+a[1]*s,c[2]+F.tangent[1]*a[0]*s,
            c[0]+F.tangent[0]*b[0]*s,c[1]+b[1]*s,c[2]+F.tangent[1]*b[0]*s);
        }
      }
      const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(verts,3));g.computeVertexNormals();
      B.add(g,random(id+83)>.42?'ivy':'ivyLight',{...base,role:'source-supported-climber-cluster',center:centre,t,leafSize:radius,
        visibility:I.sourceVisibility,clearancePolicy:'Excluded from window panes, AC bodies and visible services'});
      if(id%13===0)B.member(F.at(t,y-radius,.105),F.at(t+.04/F.length,y+radius,.105),.011,'vine',{...base,role:'climber-stem'});
    }
  }
}

export function createUTeachingExterior(input){
  const objects=Array.isArray(input)?input:input.objects,entityGroups=new Map(),wall=tiledWallMaterial();
  for(const entityId of ['boxue','lizhi']){const entry=objects.find(o=>o.id===entityId);if(!entry)continue;const B=batch(entityId);
    for(const spec of observations.facades.filter(f=>f.entityId===entityId)){const part=entry.parts.find(p=>p.id===spec.wallPartId);if(part)renderFacade(B,spec,part,wall);}
    const group=B.finish();entry.object3D.add(group);entityGroups.set(entityId,group);
  }
  return{entityGroups,userData:{sourceData:observations.sourceData,sourceAudits:observations.sourceAudits,limitationsZh:observations.limitationsZh}};
}
export const uTeachingExteriorEvidence=observations;
