import * as THREE from 'three';
import data from './data/classroom-junctions.json';

export function prepareClassroomJunctions(objects){
  return objects.map(object=>{
    const junctions=data.junctions.filter(j=>j.entityId===object.id);if(!junctions.length)return object;
    return{...object,parts:object.parts.map(part=>{
      const ports=junctions.filter(j=>j.partId===part.id);if(!ports.length)return part;
      const cuts=ports.flatMap(j=>j.floorTopY.map((level,floor)=>({id:`${j.id}-f${floor+1}`,
        edgeIndex:3,fractionRange:j.fractionRange,depth:j.depth,bottomY:level,topY:level+j.clearHeight,
        sourceData:data.sourceData,evidence:j.sourceIds})));
      return{...part,interiorRecesses:[...(part.interiorRecesses??[]),...cuts]};
    }),classroomPlan:data.wings.filter(w=>w.partId.startsWith(object.id))};
  });
}

const material=new THREE.MeshStandardMaterial({color:'#3c705b',roughness:.95});

export function createClassroomJunctions(input){
  const objects=Array.isArray(input)?input:input.objects,entityGroups=new Map(),records=[];
  for(const id of ['boxue','lizhi']){
    const entry=objects.find(o=>o.id===id);if(!entry)continue;
    const group=new THREE.Group();group.name=`${id}-internal-gallery-junctions`;
    group.userData={entityId:id,sourceData:data.sourceData,kind:'gallery-continuation-into-crosswing',
      classroomGroups:data.wings.filter(w=>w.partId.startsWith(id)),limitationsZh:data.limitationsZh};
    for(const j of data.junctions.filter(j=>j.entityId===id)){
      const part=entry.parts.find(p=>p.id===j.partId),a=part.polygon[3],b=part.polygon[0];
      const dx=b[0]-a[0],dz=b[1]-a[1],L=Math.hypot(dx,dz),tangent=[dx/L,dz/L];
      const inward=id==='boxue'?[-1,0]:[1,0];
      const at=(t,depth)=>[a[0]+dx*t+inward[0]*depth,a[1]+dz*t+inward[1]*depth];
      const [lo,hi]=j.fractionRange,nearA=at(lo,-.025),nearB=at(hi,-.025),farA=at(lo,j.depth),farB=at(hi,j.depth);
      const polygon=[nearA,nearB,farB,farA];
      for(const [floor,top]of j.floorTopY.entries()){
        const shape=new THREE.Shape(polygon.map(([x,z])=>new THREE.Vector2(x,-z)));
        const geometry=new THREE.ExtrudeGeometry(shape,{depth:.10,bevelEnabled:false,steps:1});geometry.rotateX(-Math.PI/2);geometry.translate(0,top-.10,0);
        const mesh=new THREE.Mesh(geometry,material);mesh.name=`${j.id}-floor-${floor+1}`;mesh.castShadow=mesh.receiveShadow=true;
        mesh.userData={entityId:id,partId:mesh.name,role:'internal-corridor-continuation-floor',sourceData:data.sourceData,
          junctionId:j.id,sourceIds:j.sourceIds,polygon,topY:top,floorIndex:floor,width:j.width,depth:j.depth,
          galleryPartId:j.galleryPartId,clearHeight:j.clearHeight,inferredDimensions:true};group.add(mesh);
      }
      records.push({...j,wallStartXZ:at(lo,0),wallEndXZ:at(hi,0),wallCenterXZ:at((lo+hi)/2,0),
        inwardXZ:inward,tangentXZ:tangent,polygon});
    }
    entry.object3D.add(group);entityGroups.set(id,group);
  }
  return{entityGroups,junctions:records,roomPlan:data.wings,userData:{sourceData:data.sourceData,
    authorityZh:data.authorityZh,limitationsZh:data.limitationsZh}};
}
export const classroomJunctionEvidence=data;
