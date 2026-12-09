import * as THREE from 'three';
import observations from './data/reconstructed-garden-b.json';

function paving(polygon, material) {
  const shape = new THREE.Shape(polygon.map(([x,z]) => new THREE.Vector2(x,-z)));
  const mesh = new THREE.Mesh(new THREE.ShapeGeometry(shape), material);
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.y = .075;
  mesh.receiveShadow = true;
  return mesh;
}

function paint(points, width, material) {
  const positions=[], indices=[];
  points.slice(1).forEach((b,i) => {
    const a=points[i],dx=b[0]-a[0],dz=b[1]-a[1],length=Math.hypot(dx,dz);
    if (!length) return;
    const nx=-dz/length*width/2,nz=dx/length*width/2,k=positions.length/3;
    positions.push(a[0]+nx,.09,a[1]+nz,a[0]-nx,.09,a[1]-nz,b[0]+nx,.09,b[1]+nz,b[0]-nx,.09,b[1]-nz);
    indices.push(k,k+2,k+1,k+1,k+2,k+3);
  });
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
  geometry.setIndex(indices);geometry.computeVertexNormals();
  return new THREE.Mesh(geometry,material);
}

/** Registered side-view garden B ground only. No extra coordinate transform.
 * Roof outlines and the monument envelope remain evidence in the JSON; neither
 * is manufactured into a sculpture or a canopy by this module. */
export function createGardenBDetails() {
  const group=new THREE.Group();
  group.name=observations.name;
  group.userData={entityId:observations.id,id:observations.id,name:observations.name,type:'garden',
    reliability:observations.status,evidence:observations.evidence,
    sourceData:'src/data/reconstructed-garden-b.json',sourceTransform:observations.sourceTransform,
    limitationsZh:observations.limitationsZh,
    canopyWorldGeometryAccepted:false,monumentSurfaceReconstructed:false};
  const grey=new THREE.MeshStandardMaterial({color:'#bcb9af',roughness:.95,side:THREE.DoubleSide});
  const red=new THREE.MeshStandardMaterial({color:'#895658',roughness:.95,side:THREE.DoubleSide});
  for(const feature of observations.features) {
    const mesh=feature.polygon?paving(feature.polygon,grey):paint(feature.polyline,feature.widthEstimate,red);
    mesh.name=feature.id;
    mesh.userData={...feature,partId:feature.id,reliability:observations.status,
      sourceData:'src/data/reconstructed-garden-b.json'};
    group.add(mesh);
  }
  return group;
}

export { observations as gardenBObservations };
