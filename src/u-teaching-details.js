import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import observations from './data/u-teaching-facade-details.json';

const materials = {
  wall: new THREE.MeshStandardMaterial({color:'#cac9c0',roughness:.96}),
  tile: new THREE.MeshStandardMaterial({color:'#bcbeb5',roughness:.88}),
  frame: new THREE.MeshStandardMaterial({color:'#bdc7c1',roughness:.67,metalness:.12}),
  glass: new THREE.MeshStandardMaterial({color:'#35545d',roughness:.4,metalness:.08}),
  dark: new THREE.MeshStandardMaterial({color:'#343c3b',roughness:.9}),
  screenBack: new THREE.MeshStandardMaterial({color:'#929a91',roughness:1}),
  door: new THREE.MeshStandardMaterial({color:'#a2ada6',roughness:.79}),
  stone: new THREE.MeshStandardMaterial({color:'#687974',roughness:.88}),
  gold: new THREE.MeshStandardMaterial({color:'#b29d64',roughness:.65,metalness:.2}),
  red: new THREE.MeshStandardMaterial({color:'#8a4037',roughness:.9}),
  lamp: new THREE.MeshStandardMaterial({color:'#d5d3b8',roughness:.64}),
  ivy: new THREE.MeshStandardMaterial({color:'#526b3b',roughness:1}),
};

function facadeFrame(part, index) {
  const a=part.polygon[index], b=part.polygon[(index+1)%part.polygon.length];
  const dx=b[0]-a[0],dz=b[1]-a[1],length=Math.hypot(dx,dz),tangent=[dx/length,dz/length];
  const center=part.polygon.reduce((s,p)=>[s[0]+p[0]/part.polygon.length,s[1]+p[1]/part.polygon.length],[0,0]);
  let normal=[-tangent[1],tangent[0]];
  if(normal[0]*((a[0]+b[0])/2-center[0])+normal[1]*((a[1]+b[1])/2-center[1])<0)normal=normal.map(n=>-n);
  return {length,normal,tangent,angle:-Math.atan2(dz,dx),
    at:(t,y,offset=0)=>[a[0]+dx*t+normal[0]*offset,y,a[1]+dz*t+normal[1]*offset]};
}

function batch(entityId) {
  const group=new THREE.Group(), buckets=new Map();
  group.name=`u-teaching-details-${entityId}`;
  group.userData={entityId,kind:'source-constrained-facade-details',
    sourceData:'src/data/u-teaching-facade-details.json',sourceTransform:observations.sourceTransform,
    limitationsZh:observations.limitationsZh};
  function add(geometry, material, component) {
    const source=geometry.index?geometry.toNonIndexed():geometry;
    if(source!==geometry)geometry.dispose();
    if(!buckets.has(material))buckets.set(material,{geometries:[],components:[],count:0});
    const bucket=buckets.get(material);
    bucket.geometries.push(source);
    bucket.components.push({...component,vertexStart:bucket.count,vertexCount:source.attributes.position.count});
    bucket.count+=source.attributes.position.count;
  }
  function box(center,size,material,angle,component) {
    const geometry=new THREE.BoxGeometry(...size);geometry.rotateY(angle);geometry.translate(...center);
    add(geometry,material,{...component,center,size,rotationY:angle});
  }
  function sphere(center,radius,material,component) {
    add(new THREE.SphereGeometry(radius,8,6).translate(...center),material,{...component,center,radius});
  }
  function finish() {
    for(const [material,bucket] of buckets) {
      const geometry=mergeGeometries(bucket.geometries,false);
      bucket.geometries.forEach(g=>g.dispose());
      geometry.computeBoundingBox();geometry.computeBoundingSphere();
      const mesh=new THREE.Mesh(geometry,materials[material]);mesh.name=`${entityId}-u-facade-${material}`;
      mesh.castShadow=mesh.receiveShadow=true;
      mesh.userData={...group.userData,partId:mesh.name,detailMaterial:material,
        interpretedDetail:true,components:bucket.components};group.add(mesh);
    }
    group.userData.componentCount=[...buckets.values()].reduce((n,b)=>n+b.components.length,0);
    return group;
  }
  return {group,box,sphere,finish};
}

function label(B,F,facade,text,t,y,width,height,offset,role) {
  if(typeof document==='undefined')return;
  const canvas=document.createElement('canvas');canvas.width=1024;canvas.height=160;
  const c=canvas.getContext('2d');c.clearRect(0,0,1024,160);
  c.fillStyle='#c4ae70';c.textAlign='center';c.textBaseline='middle';
  c.font='600 104px "Noto Sans CJK SC", "Microsoft YaHei", sans-serif';c.fillText(text,512,84,990);
  const texture=new THREE.CanvasTexture(canvas);texture.colorSpace=THREE.SRGBColorSpace;
  const material=new THREE.MeshStandardMaterial({map:texture,transparent:true,roughness:.7,depthWrite:false});
  const mesh=new THREE.Mesh(new THREE.PlaneGeometry(width,height),material);
  mesh.position.fromArray(F.at(t,y,offset));mesh.rotation.y=Math.atan2(F.normal[0],F.normal[1]);
  mesh.name=`${facade.id}-${role}`;
  mesh.userData={...B.group.userData,partId:mesh.name,facadeId:facade.id,role,
    sourceIds:facade.sourceIds,interpretedDetail:true};B.group.add(mesh);
}

function renderFacade(B,facade,part) {
  const F=facadeFrame(part,facade.edgeIndex),d=facade.display;
  const base={facadeId:facade.id,wallPartId:part.id,sourceIds:facade.sourceIds,
    observationConfidence:facade.confidence,estimatedDimensions:true,normalXZ:F.normal};
  const box=(t,y,size,mat,off,role,more={})=>B.box(F.at(t,y,off),size,mat,F.angle,{...base,role,t,...more});
  const barredWindow=(t,centerY,width,height,id,securityBars=true,record={})=>{
    const tag={windowId:`${facade.id}-${id}`,inferred:true,visibility:'source-pattern-interpreted-position',...record};
    box(t,centerY,[width,height,.035],'glass',.045,'window-glazing',tag);
    for(let i=0;i<=2;i++)box(t+(i/2-.5)*width/F.length,centerY,[.045,height+.05,.07],'frame',.085,'window-mullion',tag);
    for(const y of [centerY-height/2,centerY+height/2,centerY+height*.22])box(t,y,[width+.05,.045,.07],'frame',.085,'window-transom',tag);
    box(t,centerY-height/2-.07,[width+.16,.1,.18],'tile',.08,'window-sill',tag);
    if(securityBars)for(let i=1;i<Math.ceil(width/.16);i++)box(t+(-width/2+i*width/Math.ceil(width/.16))/F.length,
      centerY,[.018,height,.025],'frame',.15,'window-security-bar',tag);
  };
  if(facade.type==='screened-entry') {
    const [left,right]=d.screenRange,w=(right-left)*F.length,center=(left+right)/2;
    // This panel is wholly ABOVE the existing three-metre through-passage.
    box(center,(d.screenBottomY+d.screenTopY)/2,[w,d.screenTopY-d.screenBottomY,.045],'screenBack',.04,'screen-shadow-backing');
    const count=Math.round(w/.23);
    for(let i=0;i<=count;i++)box(left+(right-left)*i/count,(d.screenBottomY+d.screenTopY)/2,
      [.075,d.screenTopY-d.screenBottomY,.17],'frame',.17,'entry-vertical-screen');
    for(const y of [d.screenBottomY,d.screenTopY])box(center,y,[w+.14,.13,.22],'tile',.16,'screen-horizontal-edge');
    const panelWidth=w/(d.sloganPanels+1)*.75;
    for(let i=0;i<d.sloganPanels;i++) {
      const t=left+(right-left)*(i+1)/(d.sloganPanels+1);
      box(t,d.screenTopY-1.18,[panelWidth,1.28,.065],'red',.29,'observed-red-slogan-panel',
        {textPolicy:'Partially occluded source lettering is not invented.'});
    }
    for(const [i,t] of d.topWindowFractions.entries())barredWindow(t,part.height-1.42,d.topWindowWidth,1.5,`top-${i}`,false);
    for(const [i,t] of d.groundWindowFractions.entries())barredWindow(t,1.57,d.groundWindowWidth,1.8,`ground-${i}`);
    // Side cladding and piers leave the actual source-model aperture intact.
    const aperture=part.openings?.[0],range=aperture?.fractionRange??[.447,.553];
    for(const [a,b] of [[.06,range[0]-.015],[range[1]+.015,.94]]) {
      box((a+b)/2,.28,[(b-a)*F.length,.42,.07],'stone',.04,'entry-base-stone');
    }
    const nameBandY=d.nameBandY??3.35;
    box(.5,nameBandY,[w+.1,.46,.28],'stone',.13,'entry-stone-lintel');
    label(B,F,facade,d.nameZh,.5,nameBandY+.03,4.3,.43,.285,'observed-building-name');
    for(const t of [range[0]-.014,range[1]+.014])box(t,(nameBandY-.23)/2,[.18,nameBandY-.23,.23],'stone',.1,'entry-side-pier');
    box(.5,2.84,[2.55,.22,.06],'red',.06,'entry-led-band');
    for(const t of [.25,.75]) {
      box(t,1.75,[.065,3.5,.065],'gold',1.1,'entry-lamp-standard');
      for(const [dx,dy] of [[0,.35],[-.32,0],[.32,0],[-.57,-.2],[.57,-.2]]) {
        const p=F.at(t+dx/F.length,3.62+dy,1.1);B.sphere(p,.13,'lamp',{...base,role:'entry-lamp-globe'});
        box(t+dx/2/F.length,3.36+dy/2,[Math.max(.05,Math.abs(dx)),.04,.04],'gold',1.1,'entry-lamp-arm');
      }
    }
    for(const t of [.285,.715]) {
      box(t,part.height-2.1,[.64,.48,.28],'wall',.23,'observed-air-conditioner');
      for(let i=0;i<4;i++)box(t,part.height-2.24+i*.075,[.51,.018,.018],'dark',.38,'air-conditioner-grille');
    }
    return;
  }
  const cross=facade.id.endsWith('court-main'),range=d.activeRange;
  for(const row of d.rows??[]) {
    const floor=row.floorIndex,slabTop=floor===0?.184:floor*d.floorHeight+.09;
    const openings=row.openings??[];
    for(const opening of openings) {
      const t=opening.fraction,width=opening.width;
      const record={openingId:opening.id,openingType:opening.type,roomGroup:opening.roomGroup,
        floorIndex:floor,rowIndex:floor,inferred:opening.inferred,
        visibility:opening.sourceVisibility,sourceBounds:opening.sourceBounds,
        externalFacadeId:opening.externalFacadeId,externalBayIndices:opening.externalBayIndices,
        roomInnerFractionRange:opening.roomInnerFractionRange,roomExposedInnerFractionRange:opening.roomExposedInnerFractionRange,
        roomOpeningLayoutFractionRange:opening.roomOpeningLayoutFractionRange,
        sourceConfidence:row.sourceConfidence};
      if(opening.type==='wide-window'||opening.type==='narrow-window') {
        barredWindow(t,slabTop+1.53,width,1.75,opening.id,d.securityBars&&floor===0,record);
      } else if(opening.type==='door+transom') {
        const tag={...record,doorId:opening.id};
        box(t,slabTop+d.doorHeight/2,[width,d.doorHeight,.045],'door',.045,'classroom-door',tag);
        box(t,slabTop+1.65,[width-.15,.65,.025],'glass',.08,'door-upper-glazing',tag);
        box(t,slabTop+d.doorHeight+.22,[width,.3,.035],'glass',.05,'door-transom-glazing',tag);
        for(const sign of [-1,1])box(t+sign*(width/2+.025)/F.length,slabTop+1.23,[.05,2.46,.075],'frame',.085,'door-jamb',tag);
        for(const dy of [0,d.doorHeight,d.doorHeight+.4])box(t,slabTop+dy,[width+.1,.05,.075],'frame',.085,'door-head',tag);
        box(t+.24/F.length,slabTop+1.02,[.028,.16,.07],'dark',.11,'door-handle',tag);
        box(t-(width/2+.17)/F.length,slabTop+1.78,[.18,.095,.025],'stone',.045,'classroom-number-plate',tag);
      }
      // P/S/O records describe source layout, not dark paint or fake windows.
      // Their actual through-passage/stair recess/enclosure belongs to the
      // structural wing and the separate interior stair module.
    }
    let sections=[range];
    const cut=(lo,hi)=>{sections=sections.flatMap(([a,b])=>hi<=a||lo>=b?[[a,b]]:[[a,Math.max(a,lo)],[Math.min(b,hi),b]].filter(([x,y])=>y-x>1e-5));};
    // Stop corner skirting before the gallery entrance; tiny end fragments
    // otherwise protrude into the edge of the newly opened passage.
    if(facade.id.endsWith('court-north'))cut(range[0],range[0]+.36/F.length);
    if(facade.id.endsWith('court-south'))cut(range[1]-.36/F.length,range[1]);
    for(const recess of part.interiorRecesses??[]) {
      if(recess.id?.includes('-gallery-into-main-')&&recess.edgeIndex===facade.edgeIndex&&
        recess.bottomY<=slabTop+.03&&recess.topY>=slabTop+.30) {
        cut(recess.fractionRange[0],recess.fractionRange[1]);
      }
    }
    for(const opening of openings)if(['door+transom','through-passage','internal-stair-bay','opaque-north-bay'].includes(opening.type))cut(opening.fraction-(opening.width/2+.07)/F.length,opening.fraction+(opening.width/2+.07)/F.length);
    for(const [a,b]of sections)box((a+b)/2,slabTop+.18,[(b-a)*F.length,.24,.03],'tile',.025,'courtyard-tile-skirt',{floorIndex:floor});
  }
}

export function createUTeachingDetails(input,options={}) {
  const objects=Array.isArray(input)?input:input?.objects??[];
  const entityGroups=new Map();
  for(const entityId of ['boxue','lizhi']) {
    const entry=objects.find(o=>o.id===entityId);if(!entry)continue;
    const B=batch(entityId);
    for(const facade of observations.facades.filter(f=>f.entityId===entityId)) {
      const part=entry.parts.find(p=>p.id===facade.partId);
      if(!part)throw new RangeError(`Missing U teaching wall: ${facade.partId}`);
      renderFacade(B,facade,part);
    }
    const group=B.finish();entityGroups.set(entityId,group);
    if(options.attach!==false)entry.object3D?.add(group);
  }
  return {entityGroups,userData:{sourceData:'src/data/u-teaching-facade-details.json',
    sourceTransform:observations.sourceTransform,facadeCount:observations.facades.length,
    limitationsZh:observations.limitationsZh,
    entities:[...entityGroups].map(([entityId,g])=>({entityId,componentCount:g.userData.componentCount}))}};
}

export const uTeachingDetailEvidence=observations;
