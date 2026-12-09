import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import observations from './data/reconstructed-north-sports.json';
import detailObservations from './data/north-sports-detail-observations.json';

const MATERIALS = {
  wall: new THREE.MeshStandardMaterial({ color: '#d1c9b5', roughness: .92 }),
  pale: new THREE.MeshStandardMaterial({ color: '#dcdad1', roughness: .88 }),
  roof: new THREE.MeshStandardMaterial({ color: '#8c8c81', roughness: .96 }),
  glass: new THREE.MeshStandardMaterial({ color: '#4b6265', roughness: .42, metalness: .08 }),
  frame: new THREE.MeshStandardMaterial({ color: '#c3c8c2', roughness: .65, metalness: .12 }),
  dark: new THREE.MeshStandardMaterial({ color: '#49483e', roughness: .88 }),
  canopy: new THREE.MeshStandardMaterial({ color: '#637e6b', roughness: .85 }),
  red: new THREE.MeshStandardMaterial({ color: '#7d3f41', roughness: .84 }),
  stone: new THREE.MeshStandardMaterial({ color: '#b3b2a8', roughness: .95 }),
};

function batch(entity) {
  const geometries = new Map();
  const components = [];
  function add(geometry, material, role) {
    const triangles = geometry.index ? geometry.toNonIndexed() : geometry;
    if (triangles !== geometry) geometry.dispose();
    if (!geometries.has(material)) geometries.set(material, []);
    geometries.get(material).push(triangles);
    components.push({ material, role });
  }
  function box(center, size, material, angle = 0, role = 'architectural-detail') {
    const geometry = new THREE.BoxGeometry(...size);
    geometry.rotateY(angle); geometry.translate(...center);
    add(geometry, material, role);
  }
  function along(a, b, t, y, width, height, depth, material, offset = .05, role) {
    const dx = b[0] - a[0], dz = b[1] - a[1], length = Math.hypot(dx, dz);
    const normal = [dz / length, -dx / length];
    box([a[0] + dx * t + normal[0] * offset, y, a[1] + dz * t + normal[1] * offset],
      [width, height, depth], material, -Math.atan2(dz, dx), role);
  }
  function window(a, b, t, bottom, top, width, divisions = 3) {
    const height = top - bottom, centerY = (bottom + top) / 2;
    along(a, b, t, centerY, width, height, .035, 'glass', .042, 'window-glazing');
    const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
    for (let i = 0; i <= divisions; i++) {
      along(a, b, t + (i / divisions - .5) * width / length, centerY, .055, height + .08, .075, 'frame', .085, 'window-mullion');
    }
    for (const y of [bottom, top, bottom + height * .35]) {
      along(a, b, t, y, width + .08, .055, .075, 'frame', .085, 'window-transom');
    }
  }
  function cap(part) {
    const shape = new THREE.Shape(part.polygon.map(([x, z]) => new THREE.Vector2(x, -z)));
    const geometry = new THREE.ExtrudeGeometry(shape, { depth: .045, bevelEnabled: false, steps: 1 });
    geometry.rotateX(-Math.PI / 2); geometry.translate(0, part.height + .008, 0);
    add(geometry, 'roof', 'flat-roof-covering');
  }
  function finish() {
    const group = new THREE.Group(); group.name = `${entity.id}-observed-facades`;
    group.userData = { entityId: entity.id, sourceData: 'src/data/north-sports-detail-observations.json',
      evidence: entity.evidence, kind: 'source-constrained-architectural-details',
      notesZh: detailObservations.limitationsZh, componentCount: components.length };
    for (const [material, list] of geometries) {
      const geometry = mergeGeometries(list, false); list.forEach(g => g.dispose());
      if (!geometry) throw new Error(`Cannot merge ${entity.id} ${material} details`);
      const mesh = new THREE.Mesh(geometry, MATERIALS[material]);
      mesh.name = `${entity.id}-facade-${material}`;
      mesh.castShadow = mesh.receiveShadow = true;
      mesh.userData = { ...group.userData, partId: mesh.name, detailMaterial: material,
        components: components.filter(c => c.material === material), interpretedDetail: true };
      group.add(mesh);
    }
    entity.object3D.add(group);
    return group.userData;
  }
  return { add, box, along, window, cap, finish };
}

export function createNorthSportsDetails(objects) {
  const reports = [];
  for (const source of observations.objects.filter(o => o.renderByDefault !== false)) {
    const entity = objects.find(o => o.id === source.id);
    if (!entity) continue;
    const B = batch(entity), white = entity.id === 'north-sports-white-building';
    const piers = new Map();
    for (const part of entity.parts) B.cap(part);
    for (const facade of observations.facades.filter(f => entity.parts.some(p => p.id === f.partId) && f.edgeIndex !== undefined)) {
      const part = entity.parts.find(p => p.id === facade.partId);
      const a = part.polygon[facade.edgeIndex], b = part.polygon[(facade.edgeIndex + 1) % part.polygon.length];
      const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
      const count = facade.windowBayCount;
      const top = part.frontParapetTopEstimate ?? part.parapetTopEstimate ?? part.height + .28;
      if (!white) {
        if (top > part.height) B.along(a, b, .5, (top + part.height) / 2, length, top - part.height, .23, 'wall', 0, 'front-parapet');
        for (let bay = 0; bay <= count; bay++) {
          const t = bay / count;
          const key = `${(a[0] + (b[0] - a[0]) * t).toFixed(4)},${(a[1] + (b[1] - a[1]) * t).toFixed(4)}`;
          if (!piers.has(key) || piers.get(key).top < top) piers.set(key, { a, b, t, top });
        }
      }
      for (let row = 0; row < facade.windowHeightRangesEstimate.length; row++) {
        const [bottom, upper] = facade.windowHeightRangesEstimate[row];
        for (let bay = 0; bay < count; bay++) {
          if (white && row === 0 && bay === 3) continue;
          B.window(a, b, (bay + .5) / count, bottom, upper,
            white ? Math.min(2.05, length / count * .63) : Math.min(4.35, length / count * .65), white ? 2 : 4);
        }
      }
      if (white) {
        const doorway = 3.5 / count;
        B.along(a, b, doorway, 1.6, 1.85, 2.15, .06, 'dark', .06, 'front-double-door');
        B.along(a, b, doorway, 1.6, .065, 2.15, .09, 'frame', .1, 'door-mullion');
        B.along(a, b, doorway, 2.82, 4.3, .12, 1.6, 'canopy', .75, 'green-entry-canopy');
        for (let i = 0; i < 3; i++) {
          const h = .16 * (3 - i);
          B.along(a, b, doorway, h / 2, 4.1, h, .55, 'stone', .4 + i * .55, 'entrance-step');
        }
      }
    }
    for (const { a, b, t, top } of piers.values()) {
      B.along(a, b, t, top / 2, .42, top, .4, 'pale', .14, 'projecting-facade-pier');
    }
    if (!white) {
      const stair = entity.parts.find(p => p.id === 'dining-east-round-stair');
      if (stair) {
        const { centerXZ, radius, theta, bottomY, topY, widthEstimate } = detailObservations.curvedStairWindow;
        const angleWidth = widthEstimate / radius, segments = 16, archRadius = widthEstimate / 2;
        const springY = topY - archRadius;
        const point = (fraction, y, offset = .045) => {
          const angle = theta + (fraction - .5) * angleWidth;
          return new THREE.Vector3(centerXZ[0] + (radius + offset) * Math.cos(angle), y,
            centerXZ[1] + (radius + offset) * Math.sin(angle));
        };
        const archTop = fraction => springY + Math.sqrt(Math.max(0, archRadius ** 2 - ((fraction - .5) * widthEstimate) ** 2));
        const member = (a, b) => {
          const delta = b.clone().sub(a), length = delta.length();
          const geometry = new THREE.BoxGeometry(.06, length, .065);
          geometry.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), delta.divideScalar(length)));
          geometry.translate(...a.clone().add(b).multiplyScalar(.5).toArray());
          B.add(geometry, 'frame', 'arched-stair-window-frame');
        };
        for (let i = 0; i < segments; i++) {
          const u = i / segments, v = (i + 1) / segments;
          const a = point(u, bottomY), b = point(v, bottomY), c = point(u, archTop(u)), d = point(v, archTop(v));
          const geometry = new THREE.BufferGeometry();
          geometry.setAttribute('position', new THREE.Float32BufferAttribute([...a, ...c, ...d, ...a, ...d, ...b], 3));
          geometry.setAttribute('uv', new THREE.Float32BufferAttribute([0, 0, 0, 1, 1, 1, 0, 0, 1, 1, 1, 0], 2));
          geometry.computeVertexNormals();
          B.add(geometry, 'glass', 'arched-curved-stair-glazing');
          member(point(u, archTop(u), .085), point(v, archTop(v), .085));
          for (let y = bottomY; y < springY; y += 1.25) member(point(u, y, .085), point(v, y, .085));
        }
        for (let i = 0; i <= 3; i++) member(point(i / 3, bottomY, .085), point(i / 3, archTop(i / 3), .085));
        const east = Math.max(...stair.polygon.map(p => p[0]));
        const windowZ = (Math.min(...stair.polygon.map(p => p[1])) + stair.polygon[2][1]) / 2;
        B.box([east + .04, 1.42, windowZ], [.065, 1.45, 1.65], 'glass', 0, 'dining-service-window');
        for (const offset of [-.825, -.275, .275, .825]) B.box([east + .085, 1.42, windowZ + offset], [.08, 1.53, .045], 'frame', 0, 'service-window-mullion');
        for (const y of [.695, 1.42, 2.145]) B.box([east + .085, y, windowZ], [.08, .045, 1.73], 'frame', 0, 'service-window-transom');
        const canopy = new THREE.BoxGeometry(.95, .08, 2.1);
        canopy.rotateZ(-.12); canopy.translate(east + .45, 2.65, windowZ);
        B.add(canopy, 'roof', 'grey-corrugated-service-canopy');
        for (let offset = -.95; offset < 1.0; offset += .16) {
          const ridge = new THREE.BoxGeometry(.95, .03, .025);
          ridge.rotateZ(-.12); ridge.translate(east + .45, 2.7, windowZ + offset);
          B.add(ridge, 'pale', 'service-canopy-rib');
        }
        if (typeof document !== 'undefined') {
          const canvas = document.createElement('canvas'); canvas.width = 160; canvas.height = 768;
          const context = canvas.getContext('2d');
          context.fillStyle = '#47483f'; context.font = 'bold 110px "Noto Sans CJK SC", sans-serif';
          context.textAlign = 'center'; context.textBaseline = 'middle';
          [...'学生餐厅'].forEach((letter, i) => context.fillText(letter, 80, 100 + i * 185));
          const texture = new THREE.CanvasTexture(canvas); texture.colorSpace = THREE.SRGBColorSpace;
          const material = new THREE.MeshStandardMaterial({ map: texture, transparent: true, alphaTest: .1, roughness: .9 });
          const name = new THREE.Mesh(new THREE.PlaneGeometry(.72, 3.25), material);
          const signAngle = .65;
          name.position.set(centerXZ[0] + (radius + .055) * Math.cos(signAngle), 7.7,
            centerXZ[1] + (radius + .055) * Math.sin(signAngle));
          name.rotation.y = Math.PI / 2 - signAngle;
          name.name = 'student-dining-vertical-name';
          name.userData = { entityId: entity.id, partId: name.name, kind: 'source-identified-building-name',
            sourceData: 'src/data/north-sports-detail-observations.json', evidence: ['pano:bc4fb12b3d87ba04:f'],
            notesZh: '字牌文字可直接读清，弧面上的具体贴附角度和截面为照片参照估计。' };
          entity.object3D.add(name);
        }
      }
    }
    reports.push(B.finish());
  }
  return { sourceData: 'src/data/north-sports-detail-observations.json', entities: reports,
    limitationsZh: detailObservations.limitationsZh };
}
