import * as THREE from 'three';
import observations from './data/reconstructed-gardens.json';

const Y_AXIS = new THREE.Vector3(0, 1, 0);

function surface(polygon, material, height) {
  const shape = new THREE.Shape(polygon.map(([x, z]) => new THREE.Vector2(x, -z)));
  const mesh = new THREE.Mesh(new THREE.ShapeGeometry(shape), material);
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.y = height;
  mesh.receiveShadow = true;
  return mesh;
}

function segment(a, b, width, material, round = false) {
  const start = new THREE.Vector3(...a), end = new THREE.Vector3(...b);
  const distance = start.distanceTo(end);
  if (distance < 1e-6) return null;
  const geometry = round
    ? new THREE.CylinderGeometry(width / 2, width / 2, distance, 8)
    : new THREE.BoxGeometry(width, distance, width);
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.copy(start).add(end).multiplyScalar(.5);
  mesh.quaternion.setFromUnitVectors(Y_AXIS, end.sub(start).normalize());
  mesh.castShadow = mesh.receiveShadow = true;
  return mesh;
}

function estimatedShelter(data, materials) {
  const group = new THREE.Group();
  group.name = data.id;
  const roof = data.roofPolygon.map(([x, z]) => new THREE.Vector3(x, data.roofYEstimate, z));
  const center = roof.reduce((sum, point) => sum.add(point), new THREE.Vector3()).multiplyScalar(1 / 3);
  const add = mesh => { if (mesh) group.add(mesh); };
  // Three open beams, deliberately no solid triangular roof or filled glass.
  roof.forEach((a, index) => add(segment(a.toArray(), roof[(index + 1) % 3].toArray(), .18, materials.white)));
  for (let n = 1; n <= 4; n++) {
    const t = n / 5;
    const a = roof[0].clone().lerp(roof[2], t);
    const b = roof[1].clone().lerp(roof[2], t);
    add(segment(a.toArray(), b.toArray(), .065, materials.blue, true));
  }
  // V support and mosaic pier are confirmed in the panorama; their detailed
  // joints and the roof height remain a separate, optional visual estimate.
  const supportBase = roof[1].clone().lerp(center, .25); supportBase.y = data.baseY;
  add(segment(supportBase.toArray(), roof[1].toArray(), .24, materials.white));
  add(segment(supportBase.toArray(), roof[2].toArray(), .24, materials.white));
  const pierBase = roof[0].clone().lerp(center, .22); pierBase.y = data.baseY;
  const pier = segment(pierBase.toArray(), roof[0].toArray(), .48, materials.mosaic);
  add(pier);
  group.userData = { partId: data.id, kind: data.kind, evidence: data.appearanceEvidence,
    reliability: data.heightStatus, heightEstimate: data.roofYEstimate,
    heightRangeEstimate: data.roofHeightRangeEstimate, notesZh: data.noteZh,
    geometryStatus: 'optional-estimate-not-accepted-metric-reconstruction',
    supportFootpointStatus: data.supportFootpointStatus,
    footpointConstructionEstimateZh: data.footpointConstructionEstimateZh };
  group.traverse(child => {
    child.userData = { reliability: data.heightStatus,
      geometryStatus: 'optional-estimate-not-accepted-metric-reconstruction',
      evidence: data.appearanceEvidence, ...child.userData };
  });
  return group;
}

/**
 * Visible garden fragments in the existing video campus frame.
 *
 * Default: registered A ground fragments and partial hedge edges only.
 * includeEstimatedStructures explicitly enables the unvalidated V-shelter
 * visualization. B remains source evidence without invented world placement.
 * The caller chooses its scene layer; no global scene, light or building edits.
 */
export function createGardenDetails(options = {}) {
  const root = new THREE.Group();
  root.name = 'source-observed-garden-details';
  const materials = {
    paving: new THREE.MeshStandardMaterial({ color: '#c9c3b6', roughness: .95, side: THREE.DoubleSide }),
    platform: new THREE.MeshStandardMaterial({ color: '#d1d0c5', roughness: .9, side: THREE.DoubleSide }),
    hedge: new THREE.MeshStandardMaterial({ color: '#667f57', roughness: 1 }),
    white: new THREE.MeshStandardMaterial({ color: '#e1e3da', roughness: .85 }),
    blue: new THREE.MeshStandardMaterial({ color: '#50788b', roughness: .65 }),
    mosaic: new THREE.MeshStandardMaterial({ color: '#9b9587', roughness: 1 }),
  };
  root.userData = { kind: 'source-observed-gardens',
    source: 'src/data/reconstructed-gardens.json', schemaVersion: observations.schemaVersion,
    sourceTransform: observations.sourceTransform, limitationsZh: observations.limitationsZh,
    includeEstimatedStructures: Boolean(options.includeEstimatedStructures),
    unresolvedGardenIds: observations.gardens.filter(g => !g.features.length).map(g => g.id) };
  for (const garden of observations.gardens) {
    if (!garden.features.length) continue;
    const group = new THREE.Group();
    group.name = garden.name;
    group.userData = { entityId: garden.id, id: garden.id, name: garden.name,
      type: 'garden', evidence: garden.evidence, reliability: garden.positionStatus };
    for (const feature of garden.features) {
      if (feature.renderByDefault === false) continue;
      let object;
      if (feature.polygon) {
        object = surface(feature.polygon, feature.kind === 'platform' ? materials.platform : materials.paving,
          feature.kind === 'platform' ? .12 : .075);
      } else if (feature.polyline) {
        object = new THREE.Group();
        // Partial visible hedge edge, not a closed planted island. Thin merged
        // stems keep the evidence readable without filling unseen ground.
        feature.polyline.slice(1).forEach((b, i) => {
          const a = feature.polyline[i];
          const mesh = segment([a[0], .45, a[1]], [b[0], .45, b[1]], .18, materials.hedge, true);
          if (mesh) object.add(mesh);
        });
      }
      if (!object) continue;
      object.name = feature.id;
      object.userData = { partId: feature.id, kind: feature.kind, evidence: feature.evidence,
        notesZh: feature.noteZh, reliability: feature.reliabilityZh,
        sourceImage: feature.sourceImage, sourcePixels: feature.pixels, sourcePlaneY: feature.planeY };
      group.add(object);
    }
    if (options.includeEstimatedStructures) {
      for (const structure of garden.estimatedStructures ?? []) group.add(estimatedShelter(structure, materials));
    }
    group.traverse(child => {
      child.userData = { entityId: garden.id, evidence: garden.evidence,
        reliability: garden.positionStatus, ...child.userData };
    });
    root.add(group);
  }
  return root;
}

export { observations as gardenObservations };
