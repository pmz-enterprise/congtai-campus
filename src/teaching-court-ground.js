import * as THREE from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import observations from './data/teaching-court-ground.json';
import teachingFacades from './data/u-teaching-facade-details.json';

const materials={
  green:new THREE.MeshStandardMaterial({color:'#3c705b',roughness:.96}),
  riser:new THREE.MeshStandardMaterial({color:'#466e5c',roughness:.95}),
  stone:new THREE.MeshStandardMaterial({color:'#a8a99d',roughness:.97}),
  frame:new THREE.MeshStandardMaterial({color:'#8f9f99',roughness:.7,metalness:.22}),
  wire:new THREE.MeshStandardMaterial({color:'#7a8b82',roughness:.75,metalness:.25}),
  paper:new THREE.MeshStandardMaterial({color:'#b9b7a3',roughness:1}),
  posterRed:new THREE.MeshStandardMaterial({color:'#92615b',roughness:1}),
  posterBlue:new THREE.MeshStandardMaterial({color:'#698c8d',roughness:1}),
};

function pavingMaterial() {
  if(typeof document==='undefined')return new THREE.MeshStandardMaterial({color:'#a6a79d',roughness:1});
  const c=document.createElement('canvas');c.width=c.height=512;
  const ctx=c.getContext('2d'),pixels=ctx.createImageData(512,512);let seed=8971;
  for(let i=0;i<pixels.data.length;i+=4){seed=(Math.imul(seed,1664525)+1013904223)|0;
    const n=152+((seed>>>24)%42);pixels.data.set([n,n+1,n+1,255],i);}
  ctx.putImageData(pixels,0,0);
  ctx.strokeStyle='#7d8278';ctx.lineWidth=1.8;
  for(const v of [0,256,512]){ctx.beginPath();ctx.moveTo(v,0);ctx.lineTo(v,512);ctx.moveTo(0,v);ctx.lineTo(512,v);ctx.stroke();}
  const map=new THREE.CanvasTexture(c);map.colorSpace=THREE.SRGBColorSpace;
  map.wrapS=map.wrapT=THREE.RepeatWrapping;map.anisotropy=4;
  map.name='courtyard-aggregate-square-grid-procedural';
  map.userData={presentationOnly:true,gridSizeEstimated:true,source:'Both teaching courtyard panorama down faces; no baked source shadows'};
  return new THREE.MeshStandardMaterial({color:'#d9dddc',map,roughness:1,side:THREE.DoubleSide});
}

function batch(entityId,evidence) {
  const group=new THREE.Group(),buckets=new Map();group.name=`${entityId}-court-ground-details`;
  group.userData={entityId,kind:'source-constrained-courtyard-ground-details',sourceData:observations.sourceData,
    evidence,limitationsZh:observations.limitationsZh};
  function add(g,key,component) {
    const geometry=g.index?g.toNonIndexed():g;if(geometry!==g)g.dispose();
    if(!buckets.has(key))buckets.set(key,{geometries:[],components:[],count:0});
    const b=buckets.get(key);b.geometries.push(geometry);b.components.push({...component,vertexStart:b.count,vertexCount:geometry.attributes.position.count});b.count+=geometry.attributes.position.count;
  }
  function box(center,size,key,role,fields={},rotationY=0) {
    const g=new THREE.BoxGeometry(...size);g.rotateY(rotationY);g.translate(...center);add(g,key,{role,center,size,rotationY,...fields});
  }
  function member(a,b,width,key,role,fields={}) {
    const start=new THREE.Vector3(...a),end=new THREE.Vector3(...b),delta=end.clone().sub(start);
    if(delta.length()<1e-5)return;
    const g=new THREE.BoxGeometry(width,delta.length(),width);
    g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,1,0),delta.normalize()));
    g.translate(...start.add(end).multiplyScalar(.5).toArray());add(g,key,{role,from:a,to:b,...fields});
  }
  function finish(){for(const [key,b]of buckets){const g=mergeGeometries(b.geometries,false);b.geometries.forEach(g=>g.dispose());g.computeBoundingBox();g.computeBoundingSphere();
    const mesh=new THREE.Mesh(g,materials[key]);mesh.name=`${entityId}-court-ground-${key}`;
    mesh.castShadow=key!=='wire';mesh.receiveShadow=true;
    mesh.userData={...group.userData,partId:mesh.name,detailMaterial:key,components:b.components};group.add(mesh);}return group;}
  return {group,add,box,member,finish};
}

function horizontal(B,polygon,y,key,role,fields={}) {
  const shape=new THREE.Shape(polygon.map(([x,z])=>new THREE.Vector2(x,-z)));
  const geometry=new THREE.ShapeGeometry(shape);geometry.rotateX(-Math.PI/2);geometry.translate(0,y,0);
  B.add(geometry,key,{role,polygon,topY:y,...fields});
}

function courtPaving(polygon,spec,material) {
  const shape=new THREE.Shape(polygon.map(([x,z])=>new THREE.Vector2(x,-z)));
  const geometry=new THREE.ShapeGeometry(shape);geometry.rotateX(-Math.PI/2);geometry.translate(0,spec.courtOverlayY,0);
  const position=geometry.attributes.position,uv=new Float32Array(position.count*2);
  for(let i=0;i<position.count;i++){uv[i*2]=position.getX(i)/(spec.pavingGridMetres*2);uv[i*2+1]=position.getZ(i)/(spec.pavingGridMetres*2);}
  geometry.setAttribute('uv',new THREE.BufferAttribute(uv,2));
  const mesh=new THREE.Mesh(geometry,material);mesh.name=`${spec.entityId}-court-aggregate-paving-overlay`;
  mesh.receiveShadow=true;mesh.userData={entityId:spec.entityId,partId:mesh.name,role:'courtyard-paving-appearance',
    sourceData:observations.sourceData,evidence:spec.sourceIds,polygon,baseSurfaceId:spec.courtSurfaceId,
    preservesBoundary:true,topY:spec.courtOverlayY,gridSizeEstimated:true};return mesh;
}

function greenAprons(B,spec,entry,court) {
  const courtCenter=court.reduce((s,p)=>[s[0]+p[0]/court.length,s[1]+p[1]/court.length],[0,0]);
  for(const partId of spec.galleryPartIds) {
    const part=entry.parts.find(p=>p.id===partId);if(!part)continue;
    horizontal(B,part.polygon,spec.floorPaintTopY,'green','painted-gallery-ground-floor',{partId,notPlanting:true});
    const edges=part.polygon.map((a,i)=>{const b=part.polygon[(i+1)%part.polygon.length],length=Math.hypot(b[0]-a[0],b[1]-a[1]);
      return{a,b,length,mid:[(a[0]+b[0])/2,(a[1]+b[1])/2]};});
    const longest=Math.max(...edges.map(e=>e.length));
    const edge=edges.filter(e=>e.length>longest*.8).sort((a,b)=>Math.hypot(a.mid[0]-courtCenter[0],a.mid[1]-courtCenter[1])-Math.hypot(b.mid[0]-courtCenter[0],b.mid[1]-courtCenter[1]))[0];
    const dx=(edge.b[0]-edge.a[0])/edge.length,dz=(edge.b[1]-edge.a[1])/edge.length;
    let n=[-dz,dx];if(n[0]*(courtCenter[0]-edge.mid[0])+n[1]*(courtCenter[1]-edge.mid[1])<0)n=n.map(v=>-v);
    // Respect the already accepted 108 mm courtyard-to-gallery rise. One
    // intermediate tread plus the gallery gives two shallow risers.
    const angle=-Math.atan2(dz,dx),depth=spec.stepDepth;
    const length=edge.length-.1;
    B.box([edge.mid[0]+n[0]*depth/2,(spec.courtTopY+spec.intermediateStepTopY)/2,edge.mid[1]+n[1]*depth/2],
      [length,spec.intermediateStepTopY-spec.courtTopY,depth],'green','intermediate-gallery-step',
      {partId,topY:spec.intermediateStepTopY,riserCount:2,estimatedDimensions:true},angle);
    B.box([edge.mid[0],(spec.galleryTopY+spec.intermediateStepTopY)/2,edge.mid[1]],
      [length,spec.galleryTopY-spec.intermediateStepTopY,.025],'riser','painted-gallery-step-riser',{partId},angle);
  }
  // Narrow green wallfoot bands on the three classroom walls; their height
  // stays below door thresholds and above the painted gallery floor.
  for(const part of entry.parts.filter(p=>p.id.endsWith('wing')&&!p.id.includes('low-front'))){
    const i=part.id.includes('north-wing')?2:part.id.includes('south-wing')?0:3,a=part.polygon[i],b=part.polygon[(i+1)%part.polygon.length];
    const length=Math.hypot(b[0]-a[0],b[1]-a[1]),angle=-Math.atan2(b[1]-a[1],b[0]-a[0]);
    const facade=teachingFacades.facades.find(f=>f.entityId===spec.entityId&&f.partId===part.id&&f.type==='courtyard-classrooms');
    const display=facade?.display,openings=part.openings?.[0]?.fractionRange;
    let ranges=display?[display.activeRange]:[[.19,.81]];
    const masks=[...(openings?[openings]:[]),...(display?.doorFractions??[]).map(t=>[t-(display.doorWidth/2+.07)/length,t+(display.doorWidth/2+.07)/length])];
    if(display?.stairwellPortal){const p=display.stairwellPortal;masks.push([p.fraction-(p.width/2+.08)/length,p.fraction+(p.width/2+.08)/length]);}
    for(const [start,end]of masks)ranges=ranges.flatMap(([lo,hi])=>end<=lo||start>=hi?[[lo,hi]]:[[lo,Math.max(lo,start)],[Math.min(hi,end),hi]].filter(([a,b])=>b-a>1e-5));
    for(const [lo,hi]of ranges){const t=(lo+hi)/2;B.box([a[0]+(b[0]-a[0])*t,.29,a[1]+(b[1]-a[1])*t],[(hi-lo)*length,.21,.06],
      'green','painted-wallfoot-band',{partId:part.id},angle);}
  }
}

function diamondPanel(B,x,z0,z1,y0,y1,pitch,wire) {
  // Clip both diagonal families to the panel, leaving the gate genuinely open.
  for(const slope of [-1,1])for(let intercept=y0-(z1-z0)-pitch;intercept<y1+(z1-z0)+pitch;intercept+=pitch){
    const candidates=[];
    for(const u of [0,z1-z0]){const y=intercept+slope*u;if(y>=y0&&y<=y1)candidates.push([x,y,z0+u]);}
    for(const y of [y0,y1]){const u=(y-intercept)/slope;if(u>=0&&u<=z1-z0)candidates.push([x,y,z0+u]);}
    if(candidates.length>=2)B.member(candidates[0],candidates[1],wire,'wire','outer-lowspan-diamond-wire');
  }
}

function lowspanFurniture(B,spec,entry) {
  const low=entry.parts.find(p=>p.id===spec.lowspanPartId),f=spec.fence,g=spec.gate;
  const xs=low.polygon.map(p=>p[0]),sign=spec.entityId==='boxue'?1:-1;
  const outer=sign>0?Math.max(...xs):Math.min(...xs),x=outer-sign*f.courtyardOffsetMetres;
  const y0=spec.floorPaintTopY,y1=y0+f.height,[gateLo,gateHi]=g.zRange;
  const sections=[[f.zRange[0],gateLo],[gateHi,f.zRange[1]]];
  for(const [a,b]of sections){diamondPanel(B,x,a,b,y0+.06,y1,f.meshPitch,f.wireWidth);
    for(const y of [y0+.05,y1])B.member([x,y,a],[x,y,b],.04,'frame','outer-fence-horizontal-frame');
    const count=Math.ceil((b-a)/3.5);for(let i=0;i<=count;i++){const z=a+(b-a)*i/count;B.member([x,y0,z],[x,y1,z],.045,'frame','outer-fence-post');}}
  // Fixed upper transom; the central passage below has side-folded leaves.
  const gateTop=y0+g.height;
  for(const z of [gateLo,gateHi])B.member([x,y0,z],[x,gateTop+.34,z],.065,'frame','central-gate-jamb');
  for(const y of [gateTop,gateTop+.34])B.member([x,y,gateLo],[x,y,gateHi],.045,'frame','central-gate-transom');
  for(let z=gateLo+.15;z<gateHi;z+=.16)B.member([x,gateTop,z],[x,gateTop+.34,z],.018,'frame','gate-upper-transom-bar');
  for(let i=0;i<6;i++){
    const z=gateLo+.025+i*g.foldedWidth/6,offset=i%2?.09:0;
    B.member([x-sign*offset,y0+.08,z],[x-sign*offset,gateTop-.05,z],.024,'frame','side-folded-gate-leaf',{state:g.state});
    if(i)B.member([x-sign*(i%2?0:.09),y0+.15,z-g.foldedWidth/6],[x-sign*offset,gateTop-.1,z],.017,'frame','side-folded-gate-crossbrace');
  }
  for(const [runIndex,[a,b]]of spec.benches.zRuns.entries()){
    const bx=x-sign*spec.benches.offsetFromFence,y=spec.floorPaintTopY+spec.benches.seatHeightAboveGallery,t=spec.benches.slabThickness;
    B.box([bx,y-t/2,(a+b)/2],[spec.benches.seatDepth,t,b-a],'stone','lowspan-stone-bench-seat',{runIndex,stopsBeforeGate:true});
    const count=Math.max(2,Math.ceil((b-a)/2.4));for(let i=0;i<=count;i++)B.box([bx,(y-t+spec.floorPaintTopY)/2,a+.18+(b-a-.36)*i/count],
      [.22,y-t-spec.floorPaintTopY,.18],'stone','lowspan-stone-bench-leg',{runIndex});
  }
  for(const [index,t]of spec.bulletinBoards.zFractions.entries()){
    const z=f.zRange[0]+(f.zRange[1]-f.zRange[0])*t,board=spec.bulletinBoards;
    if(z-board.width/2<gateHi&&z+board.width/2>gateLo)continue;
    B.box([x-sign*.025,board.centreY,z],[.035,board.height,board.width],'paper','observed-bulletin-board',{index,textPolicy:'No invented readable notices'});
    for(const dy of [-board.height/2,board.height/2])B.box([x-sign*.05,board.centreY+dy,z],[.04,.035,board.width+.06],'frame','bulletin-board-frame');
    for(const dz of [-board.width/2,board.width/2])B.box([x-sign*.05,board.centreY,z+dz],[.04,board.height+.06,.035],'frame','bulletin-board-frame');
    B.box([x-sign*.051,board.centreY+board.height*.30,z],[.008,.095,board.width-.1],index%2?'posterRed':'posterBlue','bulletin-board-colour-header');
  }
  B.group.userData.lowspan={outerFenceX:x,innerEdgeX:sign>0?Math.min(...xs):Math.max(...xs),gateClearZ:[gateLo+g.foldedWidth,gateHi],
    gateTopY:gateTop,benches:spec.benches.zRuns,access:'Existing gate-controlled boundary; no added exterior paving route'};
}

export function createTeachingCourtGround(input) {
  const objects=Array.isArray(input)?input:input.objects,entityGroups=new Map(),pavingOverlays=new Map(),paving=pavingMaterial();
  for(const spec of observations.entities){
    const entry=objects.find(o=>o.id===spec.entityId),surface=objects.find(o=>o.id===spec.courtSurfaceId);if(!entry||!surface)continue;
    const B=batch(spec.entityId,spec.sourceIds),court=surface.polygon;
    greenAprons(B,spec,entry,court);lowspanFurniture(B,spec,entry);
    const group=B.finish(),overlay=courtPaving(court,spec,paving);
    // Paving belongs to the retained road/ground layer, while gallery
    // furniture belongs to the building. A ground finish is not a roof cap.
    surface.object3D.parent.add(overlay);pavingOverlays.set(spec.entityId,overlay);
    entry.object3D.add(group);entityGroups.set(spec.entityId,group);
  }
  return {entityGroups,pavingOverlays,userData:{sourceData:observations.sourceData,sourceTransform:observations.sourceTransform,
    entityIds:[...entityGroups.keys()],limitationsZh:observations.limitationsZh}};
}

export const teachingCourtGroundEvidence=observations;
