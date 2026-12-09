import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import observations from './data/entrance-detail-observations.json';

export const entranceObservations = observations;

const MATERIALS = {
  panel: new THREE.MeshStandardMaterial({ color: '#d3d6d1', roughness: .78, metalness: .08 }),
  tile: new THREE.MeshStandardMaterial({ color: '#c3beb0', roughness: .91 }),
  stone: new THREE.MeshStandardMaterial({ color: '#aaa99d', roughness: .91 }),
  seam: new THREE.MeshStandardMaterial({ color: '#68736f', roughness: .88 }),
  metal: new THREE.MeshStandardMaterial({ color: '#8c9895', roughness: .5, metalness: .5 }),
  glass: new THREE.MeshStandardMaterial({ color: '#253b42', roughness: .36, metalness: .08 }),
  red: new THREE.MeshStandardMaterial({ color: '#9c2940', roughness: .8 }),
  book: new THREE.MeshStandardMaterial({ color: '#ae5949', roughness: .83 }),
  blue: new THREE.MeshStandardMaterial({ color: '#284e77', roughness: .78 }),
  gold: new THREE.MeshStandardMaterial({ color: '#ac9562', roughness: .72, metalness: .12 }),
};

function localPoint(x, y, z) {
  const { anchorXZ, localRightDirectionXZ: right, localInsideDirectionXZ: inside } = observations.placement;
  return new THREE.Vector3(anchorXZ[0] + right[0] * x + inside[0] * z, y,
    anchorXZ[1] + right[1] * x + inside[1] * z);
}

function partGeometry(part) {
  const shape = new THREE.Shape(part.polygon.map(([x, z]) => new THREE.Vector2(x, -z)));
  const geometry = new THREE.ExtrudeGeometry(shape, { depth: part.height, bevelEnabled: false, steps: 1, curveSegments: 1 });
  geometry.rotateX(-Math.PI / 2);
  geometry.translate(0, part.baseY, 0);
  return geometry;
}

function decorations(entity, options) {
  const geometryByMaterial = new Map();
  const componentCounts = {};
  const add = (geometry, material) => {
    const source = geometry.index ? geometry.toNonIndexed() : geometry;
    if (source !== geometry) geometry.dispose();
    if (!geometryByMaterial.has(material)) geometryByMaterial.set(material, []);
    geometryByMaterial.get(material).push(source);
    componentCounts[material] = (componentCounts[material] ?? 0) + 1;
  };
  const box = (u, y, v, width, height, depth, material) => {
    const point = localPoint(u, y, v);
    const geometry = new THREE.BoxGeometry(width, height, depth);
    geometry.rotateY(observations.placement.rotationY);
    geometry.translate(point.x, point.y, point.z);
    add(geometry, material);
  };
  if (entity.id === 'main-entrance') {
    for (const frame of observations.gateFrames) {
      const width = frame.postCenterWidth, top = frame.topY, z = frame.localZ;
      for (const sign of [-1, 1]) {
        const u = sign * width / 2;
        for (const face of [-1, 1]) {
          for (let y = 2.0; y < top - frame.beamHeight; y += 1.0) {
            box(u, y, z + face * (frame.depth / 2 + .006), frame.columnWidth, .018, .012, 'seam');
          }
          for (const y of [.55, 1.1]) box(u, y, z + face * (frame.depth / 2 + .068), frame.columnWidth + .1, .018, .012, 'seam');
        }
      }
      for (let x = -width / 2 + .8; x < width / 2; x += 1.05) {
        for (const face of [-1, 1]) box(x, top - frame.beamHeight / 2, z + face * (frame.depth / 2 + .008), .017, frame.beamHeight, .012, 'seam');
      }
    }
    // Scissor diagonals are thin decorative bars on the already recorded
    // folded member parts. No full-width closing gate is generated.
    for (let i = 0; i < 8; i++) {
      const a = localPoint(4.7 + i * 1.35 / 8, .4, 1.47);
      const b = localPoint(4.7 + (i + 1) * 1.35 / 8, 1.45, 1.47);
      for (const reverse of [false, true]) {
        const start = reverse ? localPoint(4.7 + i * 1.35 / 8, 1.45, 1.47) : a;
        const end = reverse ? localPoint(4.7 + (i + 1) * 1.35 / 8, .4, 1.47) : b;
        const delta = end.clone().sub(start), length = delta.length();
        const geometry = new THREE.BoxGeometry(.028, length, .028);
        geometry.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), delta.divideScalar(length)));
        geometry.translate(...start.add(end).multiplyScalar(.5).toArray());
        add(geometry, 'metal');
      }
    }
  } else {
    const west = entity.id === 'gatehouse-west';
    const body = entity.parts.find(part => part.kind === 'gatehouse');
    const { centerXZ: [u, v], width, depth } = body.localBox;
    const north = v - depth / 2 - .025;
    // Exterior corner windows/blue tiled plinth are directly visible in cf539.
    box(u, .43, north, width - .12, .75, .055, 'blue');
    const windowWidth = west ? 3.4 : 2.8;
    box(u, 1.82, north - .02, windowWidth, 1.6, .055, 'glass');
    for (const x of [-windowWidth / 2, 0, windowWidth / 2]) box(u + x, 1.82, north - .06, .065, 1.7, .07, 'metal');
    for (const y of [1.0, 1.82, 2.64]) box(u, y, north - .065, windowWidth + .1, .065, .08, 'metal');
    box(u, 2.73, north - .17, windowWidth + .3, .13, .45, 'panel');
    const inward = west ? u + width / 2 + .026 : u - width / 2 - .026;
    const inwardSign = west ? 1 : -1;
    // Glass band facing the gate opening; opaque main mass remains explicit.
    box(inward, 1.75, v - 3.2, .045, 1.5, 2.8, 'glass');
    for (const offset of [-1.4, 0, 1.4]) box(inward + inwardSign * .035, 1.75, v - 3.2 + offset, .065, 1.6, .065, 'metal');
    // Three rounded book spines, a recognisable but explicitly simplified motif.
    const motifU = west ? u - width / 2 + .95 : u + width / 2 - .95;
    for (let i = 0; i < 3; i++) {
      const x = motifU + (i - 1) * .42;
      box(x, 1.45, north - .21, .42, 2.5, .32, 'book');
      for (const y of [.48, .61, 2.27, 2.4]) box(x, y, north - .38, .42, .025, .014, 'gold');
    }
    if (west && options.labels !== false && typeof document !== 'undefined') {
      const canvas = document.createElement('canvas'); canvas.width = 160; canvas.height = 1024;
      const context = canvas.getContext('2d');
      context.fillStyle = '#d9ccae'; context.fillRect(0, 0, canvas.width, canvas.height);
      context.fillStyle = '#4c3c2d'; context.font = 'bold 56px "Noto Sans CJK SC", sans-serif';
      context.textAlign = 'center'; context.textBaseline = 'middle';
      [...'邯郸市第一中学丛台校区'].forEach((letter, i) => context.fillText(letter, 80, 44 + i * 78));
      const texture = new THREE.CanvasTexture(canvas); texture.colorSpace = THREE.SRGBColorSpace;
      const material = new THREE.MeshStandardMaterial({ map: texture, roughness: .9 });
      const plaque = new THREE.Mesh(new THREE.BoxGeometry(.42, 2.65, .045), material);
      const point = localPoint(u + width / 2 - .48, 1.63, north - .09);
      plaque.position.copy(point); plaque.rotation.y = observations.placement.rotationY;
      plaque.name = `${entity.id}-vertical-school-plaque`;
      plaque.userData = { entityId: entity.id, partId: plaque.name, kind: 'decorative-sign', decorativeOverlay: true,
        sourceData: observations.sourceData, evidence: ['pano:cf53901951b7d8a4:f'], estimatedPlacement: true };
      entity.node.add(plaque);
    }
    // Tile joints on the exterior face, not photograph planes or external maps.
    for (let y = .9; y < 3.0; y += .45) box(u, y, north + .002, width - .04, .012, .012, 'seam');
  }
  for (const [key, geometries] of geometryByMaterial) {
    const merged = mergeGeometries(geometries, false);
    geometries.forEach(geometry => geometry.dispose());
    if (!merged) throw new Error(`Cannot merge entrance decorative ${key}`);
    const mesh = new THREE.Mesh(merged, MATERIALS[key]);
    mesh.name = `${entity.id}-observed-${key}-details`;
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.userData = { entityId: entity.id, partId: mesh.name, kind: 'decorative-overlay', decorativeOverlay: true,
      sourceData: observations.sourceData, evidence: entity.evidence, estimatedPlacement: true,
      notesZh: '接缝、门窗和符号为来源可见薄件；碰撞主实体由objects.parts独立精确记录。' };
    entity.node.add(mesh);
  }
  return componentCounts;
}

/**
 * Independently positioned gate detail module in the current campus frame.
 * Returns {group, objects, metadata}. No scene lighting, roads or existing
 * building mesh is modified. Main collision prisms are exactly the JSON parts.
 */
export function createEntranceDetails(options = {}) {
  const group = new THREE.Group(); group.name = 'video-panorama-main-entrance';
  const objects = [];
  for (const source of observations.objects) {
    const node = new THREE.Group(); node.name = source.name;
    node.userData = { entityId: source.id, name: source.name, type: 'building', evidence: source.evidence,
      sourceData: observations.sourceData, reliability: source.reliability, notesZh: source.notesZh };
    for (const part of source.parts) {
      const mesh = new THREE.Mesh(partGeometry(part), MATERIALS[part.detailMaterial] ?? MATERIALS.panel);
      mesh.name = part.name;
      mesh.castShadow = mesh.receiveShadow = true;
      mesh.userData = { ...node.userData, partId: part.id, polygon: part.polygon, baseY: part.baseY,
        height: part.height, kind: part.kind, evidence: part.evidence, detailMaterial: part.detailMaterial,
        notesZh: part.notesZh, collisionPolicy: 'Exact JSON rectangular prism, not whole gate-frame envelope' };
      node.add(mesh);
    }
    const componentCounts = decorations({ ...source, node }, options);
    node.userData.decorativeComponentCounts = componentCounts;
    group.add(node);
    objects.push({ ...source, object3D: node, position: source.position, sourceData: observations.sourceData });
  }
  const metadata = { schemaVersion: observations.schemaVersion, sourceTransform: observations.sourceTransform,
    canonicalAxisAlignment: observations.canonicalAxisAlignment,
    coordinateSystem: observations.coordinateSystem, sourceData: observations.sourceData,
    evidence: [...new Set(observations.objects.flatMap(object => object.evidence))],
    limitationsZh: observations.limitationsZh, collisionPolicyZh: observations.collisionPolicyZh,
    qualifiedGateTrackCount: 0, status: 'video-panorama-identified-camera-ground-anchored-structural-interpretation',
    generatedGateFrames: observations.gateFrames.length, entityCount: objects.length,
    sourcePolicy: 'Current video frame and same-object panorama appearance, no old map-layout placement' };
  group.userData = { ...metadata, kind: 'observed-entrance-details' };
  return { group, objects, metadata };
}
