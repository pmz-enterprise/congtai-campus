import * as THREE from 'three';
import observedSports from './data/reconstructed-sports.json';

// Coordinates already use the registered aerial campus frame. These are
// observed patches, not a template stadium or regulation-size basketball court.
export function createObservedSports() {
  const group = new THREE.Group();
  group.name = 'observed-sports-ground-details';
  const objects = [];
  for (const feature of observedSports.features) {
    let mesh;
    if (feature.polygon) {
      const shape = new THREE.Shape(feature.polygon.map(([x, z]) => new THREE.Vector2(x, -z)));
      const material = new THREE.MeshStandardMaterial({ color: feature.color, roughness: 1, side: THREE.DoubleSide });
      mesh = new THREE.Mesh(new THREE.ShapeGeometry(shape), material);
      mesh.rotation.x = -Math.PI / 2;
      mesh.position.y = feature.kind === 'paved-apron' ? .075 : .105;
      mesh.receiveShadow = true;
    } else if (feature.points?.length > 1) {
      const geometry = new THREE.BufferGeometry().setFromPoints(feature.points.map(([x, z]) => new THREE.Vector3(x, .145, z)));
      mesh = new THREE.Line(geometry, new THREE.LineBasicMaterial({ color: feature.color }));
    }
    if (!mesh) continue;
    mesh.name = feature.id;
    mesh.userData = { ...feature, entityId: feature.id, partId: feature.id,
      sourceData: 'src/data/reconstructed-sports.json',
      geometryPolicy: observedSports.geometryPolicy };
    group.add(mesh);
    const box = new THREE.Box3().setFromObject(mesh), center = box.getCenter(new THREE.Vector3());
    objects.push({ ...feature, type: feature.kind === 'court' ? 'court' : 'sports-surface',
      object3D: mesh, position: [center.x, box.max.y + 2, center.z] });
  }
  group.userData = { sourceData: 'src/data/reconstructed-sports.json',
    kind: 'video-observed-sports-ground', limitations: observedSports.limitations };
  return { group, objects, metadata: group.userData };
}
