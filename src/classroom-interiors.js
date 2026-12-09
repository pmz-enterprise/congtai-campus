import * as THREE from 'three';
import layout from './data/classroom-junctions.json';
import facades from './data/u-teaching-facade-details.json';
import exterior from './data/u-teaching-exterior.json';
import policy from './data/classroom-interior-policy.json';
import {insetConvexPlan} from './solid-cuts.js';

export const classroomInteriorPolicy=policy;

const at=(a,b,t)=>a.map((v,k)=>v+(b[k]-v)*t);
function openingPlan(part,index,t,width){
  const a=part.polygon[index],b=part.polygon[(index+1)%4],L=Math.hypot(b[0]-a[0],b[1]-a[1]);
  const p=at(a,b,t-width/2/L),q=at(a,b,t+width/2/L),tangent=b.map((v,k)=>(v-a[k])/L);
  const normal=[-tangent[1],tangent[0]],depth=.38;
  return[p.map((v,k)=>v+normal[k]*depth),q.map((v,k)=>v+normal[k]*depth),
    q.map((v,k)=>v-normal[k]*depth),p.map((v,k)=>v-normal[k]*depth)];
}

function roomsForObject(object){
  const records=[],voids=[];
  for(const wing of layout.wings.filter(w=>w.partId.startsWith(object.id+'-'))){
    const part=object.parts.find(p=>p.id===wing.partId),inner=facades.facades.find(f=>f.id===wing.innerFacade),
      outer=exterior.facades.find(f=>f.id===wing.outerFacade),
      junction=layout.junctions.find(j=>j.galleryPartId===`${object.id}-${wing.partId.includes('-north-')?'north':'south'}-open-gallery`);
    for(const [roomIndex,room]of wing.rooms.entries()){
      const [lo,hi]=room.outerFractionRange;
      // Shared walls are centred on the boundary; terminal walls retain 24cm.
      const W=policy.outerWallThickness,P=policy.wallThickness;
      const interiorPolygonXZ=insetConvexPlan(room.polygonXZ,[W,hi===1?W:P/2,P,lo===0?W:P/2]);
      for(const [floorIndex,floorTopY]of junction.floorTopY.entries()){
        const id=`classroom-${object.id}-${part.id.includes('-north-')?'north':'south'}-f${floorIndex+1}-r${roomIndex+1}`,
          ceilingY=floorIndex===3?part.height-policy.slabThickness:junction.floorTopY[floorIndex+1]-policy.slabThickness;
        const record={id,entityId:object.id,wingPartId:part.id,roomIndex,floorIndex,floorTopY,ceilingY,
          polygonXZ:room.polygonXZ,interiorPolygonXZ,outerBayIndices:room.outerBayIndices,
          roomGroup:`${part.id}-f${floorIndex+1}-exterior${roomIndex*3+1}-${roomIndex*3+3}`,
          wallThickness:P,outerWallThickness:W,estimatedDimensions:true};
        records.push(record);
        voids.push({id,kind:'classroom-cavity',polygon:interiorPolygonXZ,bottomY:floorTopY,topY:ceilingY,roomId:id});
      }
    }
    // Apertures remove masonry behind the existing door and window meshes.
    // The original closed panes/doors, frames, bars and positions are retained.
    for(const row of inner.display.rows)for(const o of row.openings){
      const floor=junction.floorTopY[row.floorIndex],window=o.type==='wide-window';
      if(!window&&o.type!=='door+transom')continue;
      voids.push({id:o.id,kind:window?'classroom-window-aperture':'classroom-door-aperture',
        polygon:openingPlan(part,inner.edgeIndex,o.fraction,o.width),
        bottomY:window?floor+1.53-1.75/2:floor,
        topY:window?floor+1.53+1.75/2:floor+inner.display.doorHeight+.4});
    }
    for(const row of outer.rows)for(const bay of row.bays){
      voids.push({id:`${outer.id}-f${row.floorIndex+1}-b${bay+1}`,kind:'classroom-exterior-window-aperture',
        polygon:openingPlan(part,outer.edgeIndex,outer.bayFractions[bay],outer.windowWidth),
        bottomY:row.centerY-outer.windowHeight/2,topY:row.centerY+outer.windowHeight/2});
    }
  }
  return{records,voids};
}

export function prepareClassroomInteriors(objects){
  return objects.map(object=>{
    if(!['boxue','lizhi'].includes(object.id))return object;
    const {records,voids}=roomsForObject(object);
    return{...object,classroomRooms:records,parts:object.parts.map(part=>{
      if(!layout.wings.some(w=>w.partId===part.id)&&!layout.junctions.some(j=>j.partId===part.id))return part;
      return{...part,classroomVoids:voids,classroomShellPolicy:classroomInteriorPolicy};
    })};
  });
}

export function createClassroomInteriors(objects){
  const rooms=[],entityGroups=new Map(),colors=['#adb5a2','#bbc0ac','#a5b5ae'];
  for(const object of objects.filter(o=>o.classroomRooms)){
    const group=new THREE.Group();group.name=`${object.id}-separate-classrooms`;
    group.userData={entityId:object.id,kind:'separated-classroom-interiors',...classroomInteriorPolicy};
    for(const room of object.classroomRooms){
      const shape=new THREE.Shape(room.interiorPolygonXZ.map(([x,z])=>new THREE.Vector2(x,-z)));
      const geometry=new THREE.ShapeGeometry(shape);geometry.rotateX(-Math.PI/2);geometry.translate(0,room.floorTopY+.002,0);
      const mesh=new THREE.Mesh(geometry,new THREE.MeshStandardMaterial({color:colors[room.roomIndex],roughness:.97,side:THREE.DoubleSide}));
      mesh.name=`${room.id}-floor`;mesh.receiveShadow=true;
      mesh.userData={...room,role:'classroom-interior-floor',roomId:room.id,sourceData:classroomInteriorPolicy.sourceData};
      group.add(mesh);rooms.push(room);
    }
    object.object3D.add(group);entityGroups.set(object.id,group);
  }
  return{rooms,entityGroups,userData:classroomInteriorPolicy};
}
