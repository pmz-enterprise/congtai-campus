import * as THREE from 'three';

const green=new THREE.MeshStandardMaterial({color:'#3c705b',roughness:.95,metalness:.02});
green.name='green-painted-stair-walking-surface';
const walkingRoles=new Set([
  'stair-tread','rounded-half-storey-platform',
  'internal-stair-ground-floor','internal-stair-tread','internal-half-landing','internal-gallery-landing',
]);

/** Paint existing horizontal walking triangles without moving or adding vertices. */
export function paintStairWalkingSurfaces(group) {
  group.traverse(mesh=>{
    if(!mesh.isMesh||!mesh.userData.components?.length)return;
    const geometry=mesh.geometry,normal=geometry.getAttribute('normal');
    const targets=mesh.userData.components.filter(c=>walkingRoles.has(c.role));
    if(!targets.length)return;
    const paint=new Uint8Array(normal.count/3);let triangles=0;
    for(const c of targets)for(let i=c.vertexStart;i<c.vertexStart+c.vertexCount;i+=3){
      if(normal.getY(i)>.9&&normal.getY(i+1)>.9&&normal.getY(i+2)>.9){paint[i/3]=1;triangles++;}
    }
    if(!triangles)return;
    geometry.clearGroups();let start=0,index=paint[0];
    for(let i=1;i<=paint.length;i++)if(i===paint.length||paint[i]!==index){
      geometry.addGroup(start*3,(i-start)*3,index);start=i;index=paint[i];
    }
    mesh.material=[Array.isArray(mesh.material)?mesh.material[0]:mesh.material,green];
    mesh.userData.walkingSurfacePaint={color:'#3c705b',triangleCount:triangles,componentCount:targets.length,
      policy:'Only existing upward-facing stair treads and walking platforms; geometry unchanged'};
  });
  return group;
}
