import * as THREE from 'three';
import policy from './data/teaching-walking-surfaces.json';

const green=new THREE.MeshStandardMaterial({color:policy.color,roughness:.95,metalness:.02});
green.name='green-painted-teaching-walking-surface';

function walkingComponent(part,component){
  if(component.kind==='stair-landing')return true;
  if(component.kind!=='slab')return false;
  if(part.kind==='elevated-bridge')return true;
  if(!['open-gallery','low-gallery','gallery-corner'].includes(part.kind))return false;
  const accessibleTerrace=part.kind==='low-gallery'||part.id.includes('low-span-end-connection');
  return accessibleTerrace||component.level<part.height-1e-4;
}

function paintTopFaces(mesh,components){
  const geometry=mesh.geometry,normal=geometry.attributes.normal;
  if(geometry.index)throw new RangeError('Teaching walking batches must retain their original non-indexed vertices');
  const materials=Array.isArray(mesh.material)?[...mesh.material]:[mesh.material];
  const paintIndex=materials.findIndex(m=>m===green);
  const greenIndex=paintIndex<0?materials.length:paintIndex;
  if(paintIndex<0)materials.push(green);
  const triangleMaterials=new Uint16Array(normal.count/3);
  for(const group of geometry.groups)triangleMaterials.fill(group.materialIndex,group.start/3,(group.start+group.count)/3);
  let count=0;
  for(const component of components)for(let vertex=component.vertexStart;vertex<component.vertexStart+component.vertexCount;vertex+=3){
    if([vertex,vertex+1,vertex+2].every(i=>normal.getY(i)>.9)){
      triangleMaterials[vertex/3]=greenIndex;count++;
    }
  }
  if(!count)return 0;
  geometry.clearGroups();let start=0,index=triangleMaterials[0];
  for(let i=1;i<=triangleMaterials.length;i++)if(i===triangleMaterials.length||triangleMaterials[i]!==index){
    geometry.addGroup(start*3,(i-start)*3,index);start=i;index=triangleMaterials[i];
  }
  mesh.material=materials;
  mesh.userData.teachingWalkingPaint={...policy,triangleCount:count,componentCount:components.length};
  return count;
}

export function paintTeachingWalkingSurfaces(objects){
  const parts=[];
  for(const entry of objects.filter(o=>['boxue','lizhi','lizhi-shiben-elevated-link','boxue-chaoyue-elevated-link'].includes(o.id))){
    const byId=new Map(entry.parts.map(p=>[p.id,p]));
    entry.object3D.traverse(mesh=>{
      if(!mesh.isMesh)return;
      const part=byId.get(mesh.userData.partId);if(!part)return;
      const targets=(mesh.userData.components??[]).filter(c=>walkingComponent(part,c));
      if(!targets.length)return;
      const triangles=paintTopFaces(mesh,targets);
      if(triangles)parts.push({entityId:entry.id,partId:part.id,triangleCount:triangles,
        levels:targets.map(c=>c.level).filter(v=>v!==undefined)});
    });
  }
  return{parts,userData:{...policy,paintedPartCount:parts.length,triangleCount:parts.reduce((sum,p)=>sum+p.triangleCount,0)}};
}
