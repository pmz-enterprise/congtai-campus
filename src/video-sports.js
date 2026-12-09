import * as THREE from 'three';
import layout from './data/map-layout.json';
import { mapPixelToLocal } from './geography.js';
import { consolidate } from './campus.js';
import { videoMaterials, metreUvs } from './video-materials.js';

// Dimensions follow the historic ground footprint; details follow the supplied
// green-season walkthrough and the running aerial. Heights remain estimates.
const OUTER_RADIUS = 45;
const INNER_RADIUS = 35.8;
const HALF_STRAIGHT = 40;
const TRACK_LANES = 8;

function box(parent, size, position, material, rotation = 0) {
  const geometry = new THREE.BoxGeometry(...size);
  if (material.userData.worldTexture) metreUvs(geometry);
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set(...position); mesh.rotation.y = rotation;
  mesh.castShadow = mesh.receiveShadow = true; parent.add(mesh);
  return mesh;
}

function rod(parent, a, b, radius, material, segments = 7) {
  const from = new THREE.Vector3(...a), to = new THREE.Vector3(...b), delta = to.clone().sub(from);
  const mesh = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, delta.length(), segments), material);
  mesh.position.copy(from.add(to).multiplyScalar(0.5));
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), delta.normalize());
  mesh.castShadow = true; parent.add(mesh); return mesh;
}

function stadiumPoints(radius, segments = 64) {
  const points = [];
  for (let i = 0; i <= segments; i++) {
    const angle = i / segments * Math.PI;
    points.push([radius * Math.cos(angle), HALF_STRAIGHT + radius * Math.sin(angle)]);
  }
  for (let i = 0; i <= segments; i++) {
    const angle = Math.PI + i / segments * Math.PI;
    points.push([radius * Math.cos(angle), -HALF_STRAIGHT + radius * Math.sin(angle)]);
  }
  return points;
}

function surface(parent, points, material, y = 0.1) {
  const shape = new THREE.Shape(points.map(([x, z]) => new THREE.Vector2(x, -z)));
  const geometry = new THREE.ShapeGeometry(shape);
  // A ground plane's UVs are in metre space before rotating it horizontal.
  const uv = geometry.attributes.uv, position = geometry.attributes.position;
  for (let i = 0; i < uv.count; i++) uv.setXY(i, position.getX(i), -position.getY(i));
  const mesh = new THREE.Mesh(geometry, material); mesh.rotation.x = -Math.PI / 2; mesh.position.y = y;
  mesh.receiveShadow = true; parent.add(mesh); return mesh;
}

function line(parent, points, material, radius = 0.045, y = 0.19, closed = false) {
  const vectors = points.map(([x, z]) => new THREE.Vector3(x, y, z));
  if (closed) vectors.push(vectors[0].clone());
  // Linear curves keep straight markings straight and semicircles circular.
  const curve = new THREE.CurvePath();
  for (let i = 1; i < vectors.length; i++) curve.add(new THREE.LineCurve3(vectors[i - 1], vectors[i]));
  const mesh = new THREE.Mesh(new THREE.TubeGeometry(curve, Math.max(1, points.length * 2), radius, 4, false), material);
  parent.add(mesh); return mesh;
}

function arc(parent, cx, cz, radius, start, end, material, y = 0.19, width = 0.045) {
  const points = [];
  for (let i = 0; i <= 64; i++) {
    const a = start + i / 64 * (end - start); points.push([cx + radius * Math.cos(a), cz + radius * Math.sin(a)]);
  }
  line(parent, points, material, width, y);
}

function circle(parent, x, z, radius, material, y = 0.19) { arc(parent, x, z, radius, 0, Math.PI * 2, material, y); }
function rectangle(parent, x, z, width, depth, material, y = 0.19) {
  line(parent, [[x - width / 2, z - depth / 2], [x + width / 2, z - depth / 2],
    [x + width / 2, z + depth / 2], [x - width / 2, z + depth / 2]], material, 0.045, y, true);
}

function goal(parent, centerZ, inward, m) {
  const width = 6.4, height = 2.2, rearZ = centerZ - inward * 1.6;
  [-width / 2, width / 2].forEach(x => {
    rod(parent, [x, 0.2, centerZ], [x, height + 0.2, centerZ], 0.055, m.white);
    rod(parent, [x, 0.2, rearZ], [x, height + 0.2, centerZ], 0.035, m.white);
    rod(parent, [x, 0.2, rearZ], [x, 0.2, centerZ], 0.03, m.white);
  });
  rod(parent, [-width / 2, height + 0.2, centerZ], [width / 2, height + 0.2, centerZ], 0.055, m.white);
  // Open mesh back and sides, with slender strands rather than solid walls.
  for (let x = -width / 2; x <= width / 2 + 0.01; x += 0.4) rod(parent, [x, 0.2, rearZ], [x, height + 0.2, centerZ], 0.008, m.net);
  for (let row = 1; row <= 5; row++) {
    const y = 0.2 + row * height / 6, z = rearZ + inward * 1.6 * row / 6;
    rod(parent, [-width / 2, y, z], [width / 2, y, z], 0.008, m.net);
  }
}

function football(parent, m) {
  const pitchWidth = 64, pitchLength = 78;
  for (let stripe = 0; stripe < 12; stripe++) box(parent, [pitchWidth, 0.035, pitchLength / 12],
    [0, 0.17, -pitchLength / 2 + (stripe + 0.5) * pitchLength / 12], stripe % 2 ? m.turfLight : m.turfDark);
  rectangle(parent, 0, 0, pitchWidth, pitchLength, m.paint, 0.205);
  line(parent, [[-32, 0], [32, 0]], m.paint, 0.045, 0.21);
  circle(parent, 0, 0, 7.3, m.paint, 0.21);
  const center = new THREE.Mesh(new THREE.CircleGeometry(0.17, 12), m.paint);
  center.rotation.x = -Math.PI / 2; center.position.y = 0.215; parent.add(center);
  for (const side of [-1, 1]) {
    const end = side * 39;
    line(parent, [[-18, end], [-18, end - side * 12.5], [18, end - side * 12.5], [18, end]], m.paint, 0.045, 0.21);
    line(parent, [[-8.5, end], [-8.5, end - side * 4.7], [8.5, end - side * 4.7], [8.5, end]], m.paint, 0.045, 0.21);
    // Only the exposed penalty arc appears beyond the small ground's box line.
    arc(parent, 0, end - side * 9.3, 6.2, side > 0 ? Math.PI * 1.17 : Math.PI * 0.17,
      side > 0 ? Math.PI * 1.83 : Math.PI * 0.83, m.paint, 0.21);
    goal(parent, end, -side, m);
    for (const x of [-32, 32]) {
      rod(parent, [x, 0.2, end], [x, 1.35, end], 0.025, m.white);
      const pennant = new THREE.Mesh(new THREE.PlaneGeometry(0.42, 0.26), m.pennant);
      pennant.position.set(x + 0.2, 1.2, end); parent.add(pennant);
    }
  }
}

function basketballHoop(parent, x, z, towardCenter, m) {
  const group = new THREE.Group(); group.position.set(x, 0.2, z); group.rotation.y = towardCenter * Math.PI / 2; parent.add(group);
  box(group, [1.4, 0.32, 1.9], [0, 0.16, -0.35], m.hoop);
  rod(group, [-0.37, 0.3, -0.95], [-0.37, 3.55, 0.6], 0.065, m.hoop);
  rod(group, [0.37, 0.3, -0.95], [0.37, 3.55, 0.6], 0.065, m.hoop);
  rod(group, [-0.37, 3.55, 0.6], [-0.37, 3.55, 1.48], 0.06, m.hoop);
  rod(group, [0.37, 3.55, 0.6], [0.37, 3.55, 1.48], 0.06, m.hoop);
  box(group, [1.8, 1.05, 0.06], [0, 3.55, 1.5], m.board);
  box(group, [1.84, 0.055, 0.075], [0, 4.07, 1.54], m.white);
  box(group, [1.84, 0.055, 0.075], [0, 3.03, 1.54], m.white);
  [-0.9, 0.9].forEach(x => box(group, [0.055, 1.1, 0.075], [x, 3.55, 1.54], m.white));
  rectangleOnBoard(group, m.white);
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.235, 0.022, 6, 20), m.rim);
  ring.rotation.x = Math.PI / 2; ring.position.set(0, 3.05, 1.81); group.add(ring);
  for (let i = 0; i < 10; i++) {
    const a = i / 10 * Math.PI * 2;
    rod(group, [0.235 * Math.cos(a), 3.04, 1.81 + 0.235 * Math.sin(a)],
      [0.13 * Math.cos(a + 0.3), 2.65, 1.81 + 0.13 * Math.sin(a + 0.3)], 0.007, m.net, 5);
  }
}

function rectangleOnBoard(group, material) {
  box(group, [0.59, 0.035, 0.025], [0, 3.49, 1.55], material);
  box(group, [0.59, 0.035, 0.025], [0, 3.07, 1.55], material);
  [-0.28, 0.28].forEach(x => box(group, [0.035, 0.46, 0.025], [x, 3.28, 1.55], material));
}

function basketballCourt(parent, x, z, m) {
  const group = new THREE.Group(); group.position.set(x, 0, z); parent.add(group);
  box(group, [26, 0.025, 13.4], [0, 0.14, 0], m.court);
  rectangle(group, 0, 0, 25, 12.8, m.paint, 0.18);
  line(group, [[0, -6.4], [0, 6.4]], m.paint, 0.037, 0.18);
  circle(group, 0, 0, 1.65, m.paint, 0.18);
  for (const side of [-1, 1]) {
    box(group, [4.8, 0.028, 4.5], [side * 10.1, 0.16, 0], m.key);
    rectangle(group, side * 10.1, 0, 4.8, 4.5, m.paint, 0.19);
    circle(group, side * 7.7, 0, 1.65, m.paint, 0.19);
    const points = [];
    for (let i = 0; i <= 48; i++) {
      const a = -Math.PI / 2 + i / 48 * Math.PI;
      points.push([side * (11 - Math.cos(a) * 5.8), Math.sin(a) * 5.8]);
    }
    line(group, points, m.paint, 0.035, 0.19);
    basketballHoop(group, side * 12.1, 0, -side, m);
  }
}

function fenceTexture() {
  const canvas = document.createElement('canvas'); canvas.width = canvas.height = 128;
  const ctx = canvas.getContext('2d'); ctx.clearRect(0, 0, 128, 128);
  ctx.strokeStyle = '#788c79'; ctx.lineWidth = 2.1;
  for (let x = -128; x <= 256; x += 32) {
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x + 128, 128); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x - 128, 128); ctx.stroke();
  }
  const map = new THREE.CanvasTexture(canvas); map.wrapS = map.wrapT = THREE.RepeatWrapping;
  map.colorSpace = THREE.SRGBColorSpace; return map;
}

function perimeter(parent, m) {
  const points = stadiumPoints(45.65, 96), positions = [], uvs = [], indices = [];
  points.push(points[0]); let distance = 0;
  for (let i = 0; i < points.length; i++) {
    const [x, z] = points[i];
    if (i) distance += Math.hypot(x - points[i - 1][0], z - points[i - 1][1]);
    positions.push(x, 0.24, z, x, 1.65, z); uvs.push(distance, 0, distance, 1.41);
    if (i) {const a = (i - 1) * 2; indices.push(a, a + 1, a + 2, a + 1, a + 3, a + 2);}
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2)); geometry.setIndex(indices); geometry.computeVertexNormals();
  const net = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ map: fenceTexture(), alphaTest: 0.4,
    side: THREE.DoubleSide, roughness: 0.8, metalness: 0.18 }));
  net.castShadow = false; parent.add(net);
  for (let i = 0; i < points.length - 1; i += 4) {
    const [x, z] = points[i]; rod(parent, [x, 0.1, z], [x, 1.78, z], 0.035, m.fence);
  }
  line(parent, points, m.fence, 0.028, 1.68);
}

function lighting(parent, m) {
  for (const x of [-33.7, 33.7]) for (const z of [-35, 35]) {
    rod(parent, [x, 0.15, z], [x, 12.8, z], 0.095, m.white);
    box(parent, [1.35, 0.085, 0.12], [x, 12.6, z], m.frame);
    for (const offset of [-0.48, 0, 0.48]) {
      const lamp = box(parent, [0.35, 0.42, 0.12], [x + offset, 12.6, z], m.frame);
      lamp.rotation.x = x > 0 ? -0.3 : 0.3;
      box(parent, [0.27, 0.32, 0.035], [x + offset, 12.6, z + 0.08], m.lamp);
    }
  }
}

function flags(parent, m) {
  // Three poles between the east straight and the football touchline are visible in the aerial.
  [-3.0, 0, 3.0].forEach((z, index) => {
    const height = index === 1 ? 12 : 10.8;
    rod(parent, [34.4, 0.2, z], [34.4, height, z], 0.045, m.frame);
    const geometry = new THREE.PlaneGeometry(2.25, 1.35, 10, 3), p = geometry.attributes.position;
    for (let i = 0; i < p.count; i++) {
      const x = p.getX(i), y = p.getY(i); p.setXYZ(i, -x - 1.125, y, Math.sin((x + 1.125) * 3.5) * 0.12);
    }
    geometry.computeVertexNormals();
    const flag = new THREE.Mesh(geometry, index === 1 ? m.flag : m.pennant); flag.position.set(34.4, height - 1.05, z); parent.add(flag);
  });
}

function laneNumbers(parent, m) {
  for (let lane = 0; lane < TRACK_LANES; lane++) {
    const x = INNER_RADIUS + (lane + 0.5) * (OUTER_RADIUS - INNER_RADIUS) / TRACK_LANES;
    const canvas = document.createElement('canvas'); canvas.width = canvas.height = 128;
    const ctx = canvas.getContext('2d'); ctx.clearRect(0, 0, 128, 128);
    ctx.fillStyle = '#e7e3d7'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.font = 'bold 104px sans-serif'; ctx.fillText(String(lane + 1), 64, 67);
    const map = new THREE.CanvasTexture(canvas); map.colorSpace = THREE.SRGBColorSpace;
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(0.78, 1.35), new THREE.MeshStandardMaterial({ map, alphaTest: 0.4, roughness: 1, side: THREE.DoubleSide }));
    mesh.rotation.x = -Math.PI / 2; mesh.rotation.z = -Math.PI / 2; mesh.position.set(x, 0.205, -21); parent.add(mesh);
  }
  box(parent, [OUTER_RADIUS - INNER_RADIUS, 0.014, 0.11], [(OUTER_RADIUS + INNER_RADIUS) / 2, 0.205, -23], m.paint);
}

export function createVideoSports() {
  const shared = videoMaterials();
  const m = { ...shared,
    track: new THREE.MeshStandardMaterial({ color: '#b27362', roughness: 0.98 }),
    apron: new THREE.MeshStandardMaterial({ color: '#b79580', roughness: 0.98 }),
    court: new THREE.MeshStandardMaterial({ color: '#a4b6a1', roughness: 0.94 }),
    key: new THREE.MeshStandardMaterial({ color: '#bd8e7a', roughness: 0.98 }),
    paint: new THREE.MeshStandardMaterial({ color: '#dddcca', roughness: 0.98 }),
    hoop: new THREE.MeshStandardMaterial({ color: '#579789', roughness: 0.55, metalness: 0.3 }),
    board: new THREE.MeshStandardMaterial({ color: '#c0d3c9', roughness: 0.35, metalness: 0.12 }),
    rim: new THREE.MeshStandardMaterial({ color: '#a6694b', roughness: 0.65 }),
    net: new THREE.MeshStandardMaterial({ color: '#bdc4b8', roughness: 0.88 }),
    fence: new THREE.MeshStandardMaterial({ color: '#6c806b', roughness: 0.66, metalness: 0.2 }),
    lamp: new THREE.MeshStandardMaterial({ color: '#dedecb', roughness: 0.45 }),
    flag: new THREE.MeshStandardMaterial({ color: '#bc302c', roughness: 0.86, side: THREE.DoubleSide }),
    pennant: new THREE.MeshStandardMaterial({ color: '#d7b36d', roughness: 0.9, side: THREE.DoubleSide }),
    turfLight: shared.grass.clone(), turfDark: shared.grass.clone(),
  };
  m.turfLight.color.set('#f0eab9'); m.turfDark.color.set('#b7cc9d');
  const group = new THREE.Group(); group.name = '西侧田径场 · 视频参照';
  group.userData = { id: 'field', title: '西侧田径场', kind: 'reference',
    sourceIDs: ['video-pitch', 'video-running-aerial', 'video-aerial-layout', 'esri-wayback-2017'],
    referenceIds: ['video-pitch', 'video-field-fence', 'video-running-aerial', 'video-aerial-layout', 'esri-wayback-2017'],
    confidence: '视频确认八条跑道 · 整体边界依历史影像 · 设施尺寸估算',
    description: '按浓绿季校园漫游008秒还原红色直道与半圆弯道、交替草带足球场、南北端浅绿篮球场和移动篮球架。跑操视频180秒可见终点标号1—8，采用八道；2023航拍110秒确认东侧三旗杆。场地总体沿历史影像定位，跑道圈长、球场尺寸、围网与灯具位置为比例估算。',
    videoEvidence: [{ sourceFile: 'reference/video/沉浸式带你回到邯郸一中丛台校区.mp4', seconds: 8 },
      { sourceFile: 'reference/video/【航拍】邯郸一中丛台校区（致远中学）某次跑操实拍   看简介.mp4', seconds: 180 },
      { sourceFile: 'reference/video/鸟瞰邯郸市第一中学（2023年）航拍.mp4', seconds: 110 }],
    dimensionsEstimate: { outerWidth: 90, outerLength: 170, trackLanes: 8, laneWidth: 1.15,
      football: [64, 78], basketballCourts: 4, lightPoles: 4, fenceHeight: 1.65 },
  };
  surface(group, stadiumPoints(45.9), m.apron, 0.09);
  surface(group, stadiumPoints(OUTER_RADIUS), m.track, 0.13);
  surface(group, stadiumPoints(INNER_RADIUS), m.apron, 0.15);
  for (let lane = 0; lane <= TRACK_LANES; lane++) {
    line(group, stadiumPoints(INNER_RADIUS + lane * (OUTER_RADIUS - INNER_RADIUS) / TRACK_LANES), m.paint, 0.035, 0.185, true);
  }
  football(group, m);
  for (const z of [-54.8, 54.8]) for (const x of [-14, 14]) basketballCourt(group, x, z, m);
  laneNumbers(group, m); perimeter(group, m); lighting(group, m); flags(group, m);
  // Consolidation bakes mesh transforms: do it at identity, then place the root once.
  consolidate(group);
  const location = layout.features.find(item => item.id === 'athletics').ellipsePixels;
  const [x, z] = mapPixelToLocal(location.center);
  group.position.set(x, 0, z); group.rotation.y = -location.rotationRadians;
  group.updateMatrixWorld(true);
  return group;
}
