import * as THREE from 'three';

// Landmark geometry studied from the supplied campus walk-through and aerial videos.
// Architectural dimensions remain estimates; the model is not survey geometry.
let materials;
const unitBox = new THREE.BoxGeometry(1, 1, 1);
const sphere = new THREE.SphereGeometry(1, 12, 8);

function palette() {
  if (materials) return materials;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 256;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#e4e1d6';
  ctx.fillRect(0, 0, 256, 256);
  ctx.strokeStyle = '#bebeb0';
  ctx.lineWidth = 1;
  for (let i = 0; i <= 256; i += 8) {ctx.beginPath(); ctx.moveTo(i, 0); ctx.lineTo(i, 256); ctx.stroke();}
  for (let i = 0; i <= 256; i += 16) {ctx.beginPath(); ctx.moveTo(0, i); ctx.lineTo(256, i); ctx.stroke();}
  const tile = new THREE.CanvasTexture(canvas);
  tile.colorSpace = THREE.SRGBColorSpace;
  tile.wrapS = tile.wrapT = THREE.RepeatWrapping;
  tile.repeat.set(1, 1);
  tile.anisotropy = 4;
  materials = {
    tile: new THREE.MeshStandardMaterial({ map: tile, color: '#f4f0e5', roughness: 0.83 }),
    white: new THREE.MeshStandardMaterial({ color: '#e8e5da', roughness: 0.82 }),
    roof: new THREE.MeshStandardMaterial({ color: '#aeb3b0', roughness: 0.94 }),
    silver: new THREE.MeshStandardMaterial({ color: '#a9b3ad', roughness: 0.42, metalness: 0.48 }),
    ivory: new THREE.MeshStandardMaterial({ color: '#d4c9aa', roughness: 0.8 }),
    dark: new THREE.MeshStandardMaterial({ color: '#29332f', roughness: 0.86 }),
    terracotta: new THREE.MeshStandardMaterial({ color: '#9c6556', roughness: 0.82 }),
    gold: new THREE.MeshStandardMaterial({ color: '#ba9d57', roughness: 0.48, metalness: 0.55 }),
    led: new THREE.MeshStandardMaterial({ color: '#8b3932', emissive: '#7a2018', emissiveIntensity: 0.35, roughness: 0.8 }),
    stone: new THREE.MeshStandardMaterial({ color: '#554d44', roughness: 0.58 }),
    stoneLines: new THREE.MeshStandardMaterial({ color: '#7c7160', roughness: 0.76 }),
    glass: new THREE.MeshStandardMaterial({ color: '#294750', roughness: 0.29, metalness: 0.38 }),
    glassAlt: new THREE.MeshStandardMaterial({ color: '#355969', roughness: 0.35, metalness: 0.32 }),
    frame: new THREE.MeshStandardMaterial({ color: '#4c5754', roughness: 0.55, metalness: 0.3 }),
    stair: new THREE.MeshStandardMaterial({ color: '#8f9489', roughness: 0.92 }),
    dome: new THREE.MeshStandardMaterial({ color: '#9caaa2', roughness: 0.49, metalness: 0.25 }),
    rib: new THREE.MeshStandardMaterial({ color: '#65746c', roughness: 0.62, metalness: 0.3 }),
    bulb: new THREE.MeshStandardMaterial({ color: '#fff7dd', roughness: 0.6 }),
  };
  materials.tile.userData.physicalTileUV = true;
  return materials;
}

function block(parent, material, x, y, z, sx, sy, sz) {
  let geometry = unitBox;
  if (material.userData.physicalTileUV) {
    // Preserve the fine 4 × 8 cm tile grid even on narrow curved facade strips.
    geometry = unitBox.clone();
    const uv = geometry.attributes.uv;
    const dimensions = [[sz, sy], [sz, sy], [sx, sz], [sx, sz], [sx, sy], [sx, sy]];
    for (let face = 0; face < 6; face++) for (let i = 0; i < 4; i++) {
      const n = face * 4 + i;
      uv.setXY(n, uv.getX(n) * dimensions[face][0] / 1.28, uv.getY(n) * dimensions[face][1] / 1.28);
    }
  }
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set(x, y, z);
  mesh.scale.set(sx, sy, sz);
  mesh.castShadow = mesh.receiveShadow = true;
  parent.add(mesh);
  return mesh;
}

function cylinder(parent, material, x, y, z, radius, height, segments = 20) {
  const geometry = new THREE.CylinderGeometry(radius, radius, height, segments);
  if (material.userData.physicalTileUV) {
    const uv = geometry.attributes.uv;
    for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * radius * Math.PI * 2 / 1.28, uv.getY(i) * height / 1.28);
  }
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set(x, y, z);
  mesh.castShadow = mesh.receiveShadow = true;
  parent.add(mesh);
  return mesh;
}

function ball(parent, material, x, y, z, radius) {
  const mesh = new THREE.Mesh(sphere, material);
  mesh.position.set(x, y, z);
  mesh.scale.setScalar(radius);
  mesh.castShadow = true;
  parent.add(mesh);
  return mesh;
}

function textPlane(parent, text, width, height, x, y, z, rotation = 0, color = '#d2b16b') {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 256;
  const ctx = canvas.getContext('2d');
  ctx.font = 'bold 176px "Noto Serif CJK SC", "Songti SC", serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = color;
  ctx.fillText(text, 256, 134, 480);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(width, height), new THREE.MeshStandardMaterial({
    map: texture, transparent: true, roughness: 0.5, metalness: 0.15, side: THREE.DoubleSide,
    alphaTest: 0.04,
  }));
  mesh.position.set(x, y, z);
  mesh.rotation.y = rotation;
  parent.add(mesh);
  return mesh;
}

function windowWall(group, width, height, z, columns, rows, base = 0.8) {
  const m = palette();
  const cellW = width / columns;
  const cellH = height / rows;
  for (let col = 0; col < columns; col++) {
    for (let row = 0; row < rows; row++) {
      block(group, (col + row) % 4 === 0 ? m.glassAlt : m.glass,
        -width / 2 + cellW * (col + 0.5), base + cellH * (row + 0.5), z,
        cellW - 0.16, cellH - 0.15, 0.12);
    }
  }
  for (let i = 0; i <= columns; i++) {
    block(group, m.frame, -width / 2 + i * cellW, base + height / 2, z + 0.03, 0.08, height, 0.15);
  }
  for (let i = 0; i <= rows; i++) {
    block(group, m.frame, 0, base + i * cellH, z + 0.04, width, 0.08, 0.16);
  }
}

function roofLamp(group, x, y, z, radius = 0.21) {
  const m = palette();
  cylinder(group, m.frame, x, y + 0.22, z, 0.06, 0.44, 8);
  ball(group, m.bulb, x, y + 0.58, z, radius);
}

function pipe(group, material, points, radius = 0.035) {
  const path = new THREE.CatmullRomCurve3(points.map(point => new THREE.Vector3(...point)));
  const mesh = new THREE.Mesh(new THREE.TubeGeometry(path, Math.max(8, points.length * 5), radius, 5, false), material);
  group.add(mesh);
  return mesh;
}

function glazedWindow(group, x, y, z, width, height, rotation = 0, guarded = false) {
  const m = palette();
  const window = new THREE.Group();
  window.position.set(x, y, z);
  window.rotation.y = rotation;
  group.add(window);
  block(window, m.dark, 0, 0, -0.07, width + 0.2, height + 0.16, 0.14);
  block(window, m.glassAlt, 0, 0, 0.02, width, height, 0.09);
  [-width / 2, 0, width / 2].forEach(offset => block(window, m.silver, offset, 0, 0.09, 0.06, height + 0.06, 0.06));
  [-height / 2, height / 2, -height * 0.2].forEach(offset => block(window, m.silver, 0, offset, 0.1, width + 0.06, 0.055, 0.07));
  block(window, m.white, 0, -height / 2 - 0.12, 0.12, width + 0.24, 0.14, 0.24);
  if (guarded) {
    for (let offset = -width / 2; offset <= width / 2; offset += 0.2) block(window, m.silver, offset, 0, 0.18, 0.025, height, 0.03);
    block(window, m.silver, 0, 0, 0.2, width, 0.03, 0.03);
  }
  return window;
}

function airConditioner(group, x, y, z, rotation = 0) {
  const m = palette();
  const unit = new THREE.Group();
  unit.position.set(x, y, z);
  unit.rotation.y = rotation;
  group.add(unit);
  block(unit, m.white, 0, 0, 0, 0.95, 0.65, 0.36);
  const grille = new THREE.Mesh(new THREE.CircleGeometry(0.235, 16), m.frame);
  grille.position.set(-0.12, 0, 0.187);
  unit.add(grille);
  for (let i = 0; i < 5; i++) block(unit, m.silver, 0.27, -0.2 + i * 0.1, 0.19, 0.19, 0.018, 0.025);
  block(unit, m.silver, 0, -0.41, -0.02, 1.02, 0.06, 0.53);
}

function roofDetail(group, width, depth, x, z, y) {
  const m = palette();
  block(group, m.roof, x, y, z, width, 0.13, depth);
  for (let offset = -width / 2 + 1; offset < width / 2; offset += 2) block(group, m.stoneLines, x + offset, y + 0.075, z, 0.018, 0.012, depth - 0.2);
  for (let offset = -depth / 2 + 1; offset < depth / 2; offset += 3) block(group, m.stoneLines, x, y + 0.08, z + offset, width - 0.2, 0.012, 0.018);
}

function arcBand(group, material, inner, outer, start, end, height, y, zCenter, segments = 48) {
  const shape = new THREE.Shape();
  for (let i = 0; i <= segments; i++) {
    const angle = start + (end - start) * i / segments;
    const x = outer * Math.sin(angle), z = zCenter + outer * Math.cos(angle);
    if (i === 0) shape.moveTo(x, -z); else shape.lineTo(x, -z);
  }
  for (let i = segments; i >= 0; i--) {
    const angle = start + (end - start) * i / segments;
    shape.lineTo(inner * Math.sin(angle), -(zCenter + inner * Math.cos(angle)));
  }
  shape.closePath();
  const mesh = new THREE.Mesh(new THREE.ExtrudeGeometry(shape, { depth: height, bevelEnabled: false }), material);
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.y = y;
  mesh.castShadow = mesh.receiveShadow = true;
  group.add(mesh);
  return mesh;
}

function entryGrille(group, width, height, z, base = 0.5) {
  const m = palette();
  for (let x = -width / 2; x <= width / 2; x += 0.25) block(group, m.silver, x, base + height / 2, z, 0.03, height, 0.035);
  [0, height * 0.47, height * 0.57, height].forEach(y => block(group, m.silver, 0, base + y, z, width, 0.05, 0.045));
  for (let x = -width / 2 + 0.5; x < width / 2; x += 1.1) {
    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.085, 0.014, 4, 12), m.silver);
    ring.position.set(x, base + height * 0.52, z + 0.03);
    group.add(ring);
  }
}

function lowerScienceStoreys(group) {
  // Correct the early height estimate without flattening the observatory dome.
  // All geometry above the rear roof translates down intact; the lower hall is rebuilt shorter.
  group.updateMatrixWorld(true);
  const meshes = [];
  group.traverse(object => {if (object.isMesh) meshes.push(object);});
  for (const mesh of meshes) {
    const geometry = mesh.geometry.clone().applyMatrix4(mesh.matrixWorld);
    const positions = geometry.attributes.position;
    for (let i = 0; i < positions.count; i++) {
      const y = positions.getY(i);
      positions.setY(i, y <= 14.4 ? y * 11.4 / 14.4 : y - 3.0);
    }
    geometry.computeVertexNormals();
    mesh.geometry = geometry;
    mesh.position.set(0, 0, 0); mesh.rotation.set(0, 0, 0); mesh.scale.set(1, 1, 1);
    group.add(mesh);
  }
  for (const child of [...group.children]) if (!child.isMesh) group.remove(child);
  group.updateMatrixWorld(true);
}

export function createScienceHall() {
  const m = palette();
  const group = new THREE.Group();
  group.name = '科学馆 · 视频参照';
  group.userData = {
    id: 'science', title: '科学馆', kind: 'reference',
    description: '门厅参照沉浸式校园视频约164—188秒：褐色弧形石材檐口、米黄双柱、银色栅门和球灯。后部三层窗墙、屋顶矩形采光顶、圆顶经线及开缝参照2023航拍140秒；建筑尺度为估算。',
    confidence: '实拍视频参照 · 尺寸估算', referenceIds: ['science', 'video-immersive', 'video-aerial-2023'],
    evidenceFrames: ['immersive@164', 'immersive@180', 'aerial-2023@140'],
    domeLocalCenter: [0, 13.55, -2.1], rearBodySizeEstimate: [60, 11.4, 17],
    forehallArcCenterLocal: [0, 0, 18.2], forehallOffsetFromDome: [0, 0, 20.3],
  };
  // Three-storey rear bar is visibly taller than the entrance canopy.
  block(group, m.tile, 0, 7.2, -3, 60, 14.4, 17);
  roofDetail(group, 59.3, 16.3, 0, -3, 14.43);
  block(group, m.white, 0, 14.72, -11.45, 60, 0.5, 0.35);
  [-29.85, 29.85].forEach(x => block(group, m.white, x, 14.72, -3, 0.3, 0.5, 17));
  for (const x of [-27.2, -23.4, -19.6, -15.8, -12.0, -8.2, 8.2, 12.0, 15.8, 19.6, 23.4, 27.2]) {
    [3.0, 7.15, 11.3].forEach((y, floor) => {
      glazedWindow(group, x, y, 5.55, 1.8, 2.0, 0, floor === 0);
      if (floor > 0 && Math.abs(x) !== 8.2) airConditioner(group, x + 0.55, y - 1.35, 5.9);
    });
  }
  for (let x = -26; x <= 26; x += 4.3) for (let floor = 0; floor < 3; floor++) glazedWindow(group, x, 3.0 + floor * 4.15, -11.6, 1.9, 2.35, Math.PI, floor === 0);
  for (const side of [-1, 1]) for (const z of [-8.5, -3.0, 2.4]) for (let floor = 0; floor < 3; floor++) glazedWindow(group, side * 30.08, 3.0 + floor * 4.15, z, 2.1, 2.35, side * Math.PI / 2, floor === 0);
  glazedWindow(group, 0, 11.45, 5.6, 5.9, 2.1);
  // The northern entrance pavilion is separated from the rear observatory bar
  // by the deep, glass-roofed connector visible in the aerial.
  const forehall = new THREE.Group(); forehall.position.z = 13; group.add(forehall);
  // White fore-wings flank a recessed, open glazed hall.
  [-12.25, 12.25].forEach(x => block(forehall, m.tile, x, 4.9, 7.1, 5.6, 9.8, 3.2));
  const inner = new THREE.Group(); windowWall(inner, 18, 6.1, 5.68, 9, 3, 0.6); forehall.add(inner);
  const canopy = new THREE.Mesh(new THREE.CylinderGeometry(9.4, 9.4, 3.1, 64, 1, true, -Math.PI / 2, Math.PI), m.stone);
  canopy.position.set(0, 8.9, 5.2); canopy.castShadow = canopy.receiveShadow = true; forehall.add(canopy);
  arcBand(forehall, m.stone, 0.01, 9.4, -Math.PI / 2, Math.PI / 2, 0.14, 10.38, 5.2);
  // The aerial shows a rectangular rooflight behind the curved parapet.
  block(forehall, m.glass, 0, 10.55, 8.0, 13, 0.13, 5.8);
  for (let x = -6.5; x <= 6.5; x += 1.3) block(forehall, m.silver, x, 10.64, 8.0, 0.045, 0.06, 5.8);
  for (let z = 5.1; z <= 10.95; z += 1.16) block(forehall, m.silver, 0, 10.64, z, 13, 0.06, 0.045);
  for (let i = 0; i <= 18; i++) {
    const theta = -Math.PI / 2 + i * Math.PI / 18;
    const x = 9.43 * Math.sin(theta), z = 5.2 + 9.43 * Math.cos(theta);
    block(forehall, m.stoneLines, x, 8.9, z, 0.021, 3.1, 0.025).castShadow = false;
  }
  [8.05, 8.82, 9.6].forEach(y => {
    const points = [];
    for (let i = 0; i <= 30; i++) {const a = -Math.PI / 2 + i / 30 * Math.PI; points.push([9.435 * Math.sin(a), y, 5.2 + 9.435 * Math.cos(a)]);}
    pipe(forehall, m.stoneLines, points, 0.012);
  });
  [-6.2, 6.2].forEach(x => {
    cylinder(forehall, m.ivory, x, 3.95, 11.5, 0.5, 6.8, 24);
    cylinder(forehall, m.stone, x, 0.7, 11.5, 0.53, 0.45, 20);
  });
  ['科', '学', '馆'].forEach((character, index) => {
    const a = (index - 1) * 0.47;
    textPlane(forehall, character, 2.9, 2.2, 9.49 * Math.sin(a), 9.0, 5.2 + 9.49 * Math.cos(a), a);
  });
  block(forehall, m.dark, 0, 6.15, 6.0, 13.5, 0.8, 0.35);
  // The scrolling words are incomplete in the footage; retain its red dot-matrix appearance.
  for (let column = 0; column < 67; column++) for (let row = 0; row < 5; row++) {
    if ((column * 7 + row * 11 + Math.floor(column / 5)) % 9 < 4) {
      block(forehall, m.led, -5.9 + column * 0.177, 5.98 + row * 0.104, 6.19, 0.06, 0.055, 0.02);
    }
  }
  for (let i = 0; i < 4; i++) block(forehall, m.stair, 0, 0.08 + i * 0.15, 11.9 - i * 0.34, 20.2 - i * 0.1, 0.16, 3.3 - i * 0.68);
  const grille = new THREE.Group(); grille.position.z = 6.7; forehall.add(grille); entryGrille(grille, 17.8, 2.5, 0, 0.62);
  [-2, 0, 2].forEach(x => block(grille, m.frame, x, 1.85, 0.02, 0.06, 2.5, 0.06));
  for (const x of [-27.7, -22.4, -16.7, -12.3, -8.2, 8.2, 12.3, 16.7, 22.4, 27.7]) roofLamp(group, x, 14.72, 5.4, 0.16);
  for (const a of [-1.3, -0.85, -0.4, 0, 0.4, 0.85, 1.3]) roofLamp(forehall, Math.sin(a) * 9.4, 10.52, 5.2 + Math.cos(a) * 9.4, 0.24);
  // Low tiled side wings connect the three-storey bar to the northern forehall.
  [-12.25, 12.25].forEach(x => block(group, m.tile, x, 4.9, 11.95, 5.6, 9.8, 13.5));
  for (const side of [-1, 1]) for (const z of [8.3, 12.4, 16.6]) {
    [2.7, 6.7].forEach(y => glazedWindow(group, side * 15.12, y, z, 2.3, 2.2, side * Math.PI / 2, y < 3));
  }
  block(group, m.glass, 0, 10.55, 11.95, 18.7, 0.13, 13.5);
  for (let x = -9.35; x <= 9.36; x += 1.87) block(group, m.silver, x, 10.65, 11.95, 0.045, 0.055, 13.5);
  for (let z = 5.2; z <= 18.71; z += 1.5) block(group, m.silver, 0, 10.65, z, 18.7, 0.055, 0.045);
  // Keep horizontal dome anchor at (0,-2.1), used by map placement.
  cylinder(group, m.terracotta, 0, 15.1, -2.1, 4.3, 1.15, 48);
  cylinder(group, m.tile, 0, 15.95, -2.1, 3.65, 0.8, 40);
  cylinder(group, m.frame, 0, 16.43, -2.1, 3.62, 0.24, 40);
  const dome = new THREE.Mesh(new THREE.SphereGeometry(3.5, 48, 24, 0, Math.PI * 2, 0, Math.PI / 2), m.dome);
  dome.position.set(0, 16.55, -2.1); dome.scale.y = 1.04; dome.castShadow = true; group.add(dome);
  for (let i = 0; i < 24; i++) {
    const phi = i * Math.PI / 12, points = [];
    for (let j = 0; j <= 20; j++) {const a = j / 20 * Math.PI / 2; points.push([3.525 * Math.sin(a) * Math.cos(phi), 16.55 + 3.66 * Math.cos(a), -2.1 + 3.525 * Math.sin(a) * Math.sin(phi)]);}
    pipe(group, m.rib, points, 0.023);
  }
  const slit = new THREE.Mesh(new THREE.SphereGeometry(3.545, 8, 24, 2.95, 0.105, 0.03, 1.49), m.dark);
  slit.position.set(0, 16.55, -2.1); slit.scale.y = 1.04; group.add(slit);
  // Weathered service pipes and rainwater downpipes visible on the rear bar.
  [-10, 10].forEach(x => pipe(group, m.frame, [[x, 13.5, 5.8], [x, 6.5, 5.8], [x + 0.4, 1.0, 5.8]], 0.04));
  for (let x = -16; x <= 16; x += 4) {
    pipe(group, m.frame, [[x, 14.8, -10.9], [x, 15.3, -10.9]], 0.022);
  }
  lowerScienceStoreys(group);
  return group;
}

export function createLibrary() {
  const m = palette();
  const group = new THREE.Group();
  group.name = '图书馆 · 视频参照';
  group.userData = {
    id: 'library', title: '图书馆', kind: 'reference',
    description: '参照用户提供的校园漫游208秒与2023航拍145—150秒：三层长条楼翼连接弧形大厅、白色细瓷砖、蓝色分格幕墙、竖排金字、弧形台阶和银色防盗栅门。玻璃保留在用户确认的弧形正面左区；未通过整楼镜像或旋转换边。尺寸为比例估算。',
    confidence: '实拍视频参照 · 轮廓与尺度估算', referenceIds: ['library', 'video-immersive', 'video-aerial-2023'],
    evidenceFrames: ['immersive@208', 'aerial-2023@145', 'aerial-2023@150'],
    entranceLocal: [-9.95, 0, 7.49], rearWingDirection: [0, 0, -1],
  };
  // A three-storey long wing, rather than a detached half-round pavilion.
  const floorHeight = 3.85, height = 11.8;
  block(group, m.tile, 0, height / 2, -22.5, 23.8, height, 39);
  block(group, m.dark, 0, 0.38, -22.5, 24.0, 0.76, 39.2);
  roofDetail(group, 23.1, 38.5, 0, -22.5, 11.9);
  block(group, m.white, 0, 12.08, -41.9, 24, 0.45, 0.3);
  [-11.9, 11.9].forEach(x => block(group, m.white, x, 12.08, -22.5, 0.27, 0.45, 39));
  for (let bay = 0; bay < 7; bay++) {
    const z = -37.9 + bay * 4.9;
    for (let floor = 0; floor < 3; floor++) {
      const y = 2.35 + floor * floorHeight;
      glazedWindow(group, -12.02, y, z, 2.35, 2.15, -Math.PI / 2, floor === 0);
      glazedWindow(group, 12.02, y, z, 2.35, 2.15, Math.PI / 2, floor === 0);
      if (bay % 2 === 1 && floor > 0) airConditioner(group, -12.3, y - 1.4, z + 0.9, -Math.PI / 2);
    }
  }
  for (let bay = 0; bay < 5; bay++) for (let floor = 0; floor < 3; floor++) glazedWindow(group, -8.6 + bay * 4.3, 2.35 + floor * floorHeight, -42.07, 2.15, 2.15, Math.PI, floor === 0);
  // Front arc and side stair turret: the latter is visible above the roof in the aerial.
  const radius = 14.4, zCenter = -4.0, start = -Math.PI / 2, end = Math.PI / 2, segments = 48;
  const outline = new THREE.Shape();
  for (let i = 0; i <= segments; i++) {
    const a = start + i / segments * (end - start), x = radius * Math.sin(a), z = zCenter + radius * Math.cos(a);
    if (i === 0) outline.moveTo(x, -z); else outline.lineTo(x, -z);
  }
  outline.closePath();
  const frontRoof = new THREE.Mesh(new THREE.ShapeGeometry(outline), m.roof);
  frontRoof.rotation.x = -Math.PI / 2; frontRoof.position.y = 11.88; frontRoof.receiveShadow = true; group.add(frontRoof);
  for (let i = 0; i < segments; i++) {
    const a = start + (i + 0.5) / segments * Math.PI;
    const x = radius * Math.sin(a), z = zCenter + radius * Math.cos(a);
    // Keep the glazing on the locally confirmed left section of the unchanged facade.
    const glazed = i >= 5 && i <= 21;
    const panelWidth = radius * Math.PI / segments + 0.018;
    const panel = block(group, glazed ? (i % 4 === 0 ? m.glassAlt : m.glass) : m.tile,
      x, glazed ? 5.63 : 5.91, z, panelWidth, glazed ? 10.65 : 11.82, 0.3);
    panel.rotation.y = a;
    const top = block(group, m.white, x, 11.78, z, panelWidth + 0.03, 0.8, 0.54); top.rotation.y = a;
    const plinth = block(group, m.dark, x, 0.4, z + 0.03, panelWidth + 0.025, 0.8, 0.32); plinth.rotation.y = a;
    if (glazed) {
      const normalX = Math.sin(a), normalZ = Math.cos(a);
      const upright = block(group, m.frame, x + normalX * 0.2, 5.7, z + normalZ * 0.2, 0.055, 10.9, 0.07); upright.rotation.y = a;
      [1.1, 3.85, 6.6, 9.35].forEach(y => {
        const rail = block(group, m.silver, x + normalX * 0.2, y, z + normalZ * 0.2, panelWidth + 0.025, 0.06, 0.075); rail.rotation.y = a;
      });
    }
  }
  // Stair tower has an opaque narrow strip and a little rectangular roof enclosure.
  cylinder(group, m.tile, 11.6, 6.05, -3.65, 2.0, 12.1, 28);
  block(group, m.tile, 10.6, 12.85, -5.0, 5.2, 1.9, 7.0);
  roofDetail(group, 4.7, 6.45, 10.6, -5.0, 13.85);
  block(group, m.white, 10.6, 14.05, -8.35, 5.2, 0.4, 0.25);
  [-1, 1].forEach(side => block(group, m.white, 10.6 + side * 2.5, 14.05, -5.0, 0.22, 0.4, 7));
  const slit = block(group, m.glass, 13.62, 6.6, -3.7, 0.06, 8.3, 0.8); slit.rotation.y = 0;
  // Curved, four-tread entrance follows the actual full-width glazed bay.
  const entryStart = -1.18, entryEnd = -0.18;
  for (let i = 0; i < 4; i++) arcBand(group, m.stair, 13.95, 16.05 - i * 0.34, entryStart, entryEnd, 0.18, i * 0.16, zCenter);
  const entryAngle = -0.75, entryRadius = radius + 0.18;
  const entry = new THREE.Group();
  entry.position.set(entryRadius * Math.sin(entryAngle), 0, zCenter + entryRadius * Math.cos(entryAngle)); entry.rotation.y = entryAngle; group.add(entry);
  block(entry, m.frame, 0, 2.0, 0.05, 4.0, 3.0, 0.14);
  block(entry, m.glass, 0, 2.0, 0.14, 3.8, 2.8, 0.08);
  [-1.9, 0, 1.9].forEach(x => block(entry, m.silver, x, 2.0, 0.22, 0.07, 2.8, 0.08));
  entryGrille(entry, 7.0, 2.5, 0.38, 0.68);
  // Transparent strip curtains are suggested geometrically, not painted into a flat facade.
  const curtainMat = new THREE.MeshStandardMaterial({ color: '#bec9bf', roughness: 0.32, transparent: true, opacity: 0.25, side: THREE.DoubleSide });
  for (let i = 0; i < 13; i++) block(entry, curtainMat, -1.75 + i * 0.29, 2.02, 0.29, 0.265, 2.5, 0.018);
  const labelAngle = 0.33, labelRadius = radius + 0.21;
  ['图', '书', '馆'].forEach((character, i) => textPlane(group, character, 2.25, 1.95,
    labelRadius * Math.sin(labelAngle), 9.9 - i * 2.12, zCenter + labelRadius * Math.cos(labelAngle), labelAngle));
  for (let i = 0; i <= 10; i++) {
    const a = start + i / 10 * Math.PI;
    roofLamp(group, radius * Math.sin(a), 12.18, zCenter + radius * Math.cos(a), 0.15);
  }
  // Upper roof pipework remains sparse, as in the supplied aerial.
  [-11.3, 11.3].forEach(x => pipe(group, m.frame, [[x, 12.4, -40.8], [x, 12.4, -6.5]], 0.025));
  group.userData.entranceLocal = entry.position.toArray();
  group.userData.frontCurve = { radius, zCenter, glassAngleRange: [start + 5 / segments * Math.PI, start + 22 / segments * Math.PI] };
  return group;
}

