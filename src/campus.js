import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const material = (color, options = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.83, ...options });
const M = {
  white: material('#e7e3d7'), trim: material('#c6c8bc'), dark: material('#454d46'),
  red: material('#a54e43'), brick: material('#a28870'), glass: material('#455e60', { roughness: 0.32, metalness: 0.15 }),
  frame: material('#d7ded4'), brass: material('#9d8350', { metalness: 0.3 }),
  soil: material('#b8b99f'), grass: material('#a6b18a'), lawn: material('#81996e'),
  paving: material('#d6d1be'), asphalt: material('#a3a89b'), bark: material('#968976'),
  leaf1: material('#718b5c'), leaf2: material('#8b9e72'), leaf3: material('#5f7c54'),
  ivory: material('#e1d7bb'), pitch: material('#7f9970'), line: material('#dfe4c9'),
};

function tileMaterial() {
  const canvas = document.createElement('canvas'); canvas.width = canvas.height = 128;
  const ctx = canvas.getContext('2d'); ctx.fillStyle = '#e8e5da'; ctx.fillRect(0, 0, 128, 128);
  ctx.strokeStyle = '#bfc1b8'; ctx.lineWidth = 1;
  for (let p = 0; p <= 128; p += 32) { ctx.beginPath(); ctx.moveTo(p, 0); ctx.lineTo(p, 128); ctx.moveTo(0, p); ctx.lineTo(128, p); ctx.stroke(); }
  const map = new THREE.CanvasTexture(canvas); map.wrapS = map.wrapT = THREE.RepeatWrapping;
  map.repeat.set(2, 3); map.colorSpace = THREE.SRGBColorSpace;
  return material('#ffffff', { map });
}

function box(parent, w, h, d, x, y, z, mat, name = '') {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
  mesh.position.set(x, y, z); mesh.castShadow = true; mesh.receiveShadow = true; mesh.name = name;
  parent.add(mesh); return mesh;
}

function cylinder(parent, top, bottom, h, x, y, z, mat, segments = 10) {
  const mesh = new THREE.Mesh(new THREE.CylinderGeometry(top, bottom, h, segments), mat);
  mesh.position.set(x, y, z); mesh.castShadow = true; mesh.receiveShadow = true; parent.add(mesh); return mesh;
}

function sphere(parent, r, x, y, z, mat, detail = 1) {
  const mesh = new THREE.Mesh(new THREE.IcosahedronGeometry(r, detail), mat);
  mesh.position.set(x, y, z); mesh.castShadow = true; parent.add(mesh); return mesh;
}

function sign(parent, text, width, height, x, y, z, color = '#79613b', vertical = false) {
  const canvas = document.createElement('canvas'); canvas.width = vertical ? 128 : 1024; canvas.height = vertical ? 1024 : 160;
  const ctx = canvas.getContext('2d'); ctx.clearRect(0, 0, canvas.width, canvas.height); ctx.fillStyle = color;
  ctx.font = `600 ${vertical ? 87 : 92}px "Noto Serif CJK SC", "SimSun", serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  if (vertical) [...text].forEach((letter, i, letters) => ctx.fillText(letter, 64, 1024 * (i + 0.5) / letters.length));
  else ctx.fillText(text, 512, 80, 1000);
  const map = new THREE.CanvasTexture(canvas); map.colorSpace = THREE.SRGBColorSpace;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(width, height), new THREE.MeshStandardMaterial({ map, transparent: true, roughness: 0.85, depthWrite: false, side: THREE.DoubleSide }));
  mesh.position.set(x, y, z); parent.add(mesh); return mesh;
}

// 合并同材质的静态细节，保留建筑分组与档案信息，减少绘制调用。
export function consolidate(group) {
  group.updateMatrixWorld(true);
  const batches = new Map();
  group.traverse(obj => {
    if (!obj.isMesh || Array.isArray(obj.material) || obj.material.transparent) return;
    const geometry = obj.geometry.index ? obj.geometry.toNonIndexed() : obj.geometry.clone();
    geometry.applyMatrix4(obj.matrixWorld);
    if (!batches.has(obj.material.uuid)) batches.set(obj.material.uuid, { material: obj.material, meshes: [], geometries: [] });
    const batch = batches.get(obj.material.uuid); batch.meshes.push(obj); batch.geometries.push(geometry);
  });
  for (const batch of batches.values()) {
    const combined = mergeGeometries(batch.geometries, false);
    if (combined) {
      batch.meshes.forEach(mesh => mesh.removeFromParent());
      const mesh = new THREE.Mesh(combined, batch.material); mesh.castShadow = true; mesh.receiveShadow = true; group.add(mesh);
    }
    batch.geometries.forEach(g => g.dispose());
  }
  return group;
}

export function createGate() {
  const group = new THREE.Group(); group.name = '多重方框老校门';
  group.userData = { id: 'gate', title: '多重方框校门', kind: 'reference', referenceIds: ['gate', 'campus'], confidence: '视频与照片参照 · 尺寸仍为估算', description: '早期照片中可见三重方框，当前视频可辨认四个递进红色连接块。现按视频补最内侧第四重，保留前三重的位置与尺度；灰白面板接缝、石纹柱脚、两侧门房和收拢的金属伸缩门也参照视频。门框间距、整体尺寸与门房背面仍有估算；视频中未见的彩旗没有保留。', videoEvidence: [{ sourceFile: 'reference/video/#邯郸一中#邯郸一中丛台校区.mp4', seconds: 92 }, { sourceFile: 'reference/video/回老家探望母校 邯郸市第一中学（2023年） 回顾严重内卷前我的一些高中时的老视频资料.mp4', seconds: 40 }] };
  const tile = tileMaterial();
  const panel = material('#cdd0cb'), seam = material('#7c837e'), metal = material('#7f8887', { roughness: 0.4, metalness: 0.7 });
  const panelEdge = material('#9aa09b'), black = material('#292e2d'), sill = material('#a7aaa3');
  const stoneCanvas = document.createElement('canvas'); stoneCanvas.width = stoneCanvas.height = 128;
  const stoneContext = stoneCanvas.getContext('2d'); stoneContext.fillStyle = '#b4aea0'; stoneContext.fillRect(0, 0, 128, 128);
  let stoneSeed = 81;
  for (let i = 0; i < 2600; i++) {
    stoneSeed = (stoneSeed * 1664525 + 1013904223) >>> 0; const x = stoneSeed % 128;
    stoneSeed = (stoneSeed * 1664525 + 1013904223) >>> 0; const y = stoneSeed % 128;
    stoneContext.fillStyle = i % 3 ? '#aaa394' : '#d0c9b8'; stoneContext.fillRect(x, y, 1.5, 1);
  }
  stoneContext.strokeStyle = '#777b72'; stoneContext.lineWidth = 1.3;
  for (let y = 32; y < 128; y += 32) { stoneContext.beginPath(); stoneContext.moveTo(0, y); stoneContext.lineTo(128, y); stoneContext.stroke(); }
  const stoneMap = new THREE.CanvasTexture(stoneCanvas); stoneMap.colorSpace = THREE.SRGBColorSpace;
  const stone = material('#ffffff', { map: stoneMap, bumpMap: stoneMap, bumpScale: 0.035 });
  [0, 1, 2, 3].forEach((n) => {
    const w = 15.2 - n * 0.55, h = 9.8 - n * 0.5, z = 3.7 - n * 4.1, thickness = 1.05;
    [-1, 1].forEach(side => {
      box(group, thickness, h, 1.1, side * w / 2, h / 2, z, panel);
      box(group, w / 2 - 0.55, 1.48, 1.1, side * (w / 4 + 0.55), h - 0.74, z, panel);
      box(group, 1.35, 0.22, 1.45, side * w / 2, 0.11, z, M.trim);
      box(group, 1.15, 2.15, 1.2, side * w / 2, 1.075, z, stone);
      for (const face of [-1, 1]) {
        for (let y = 2.35; y < h - 1.5; y += 1.45) box(group, thickness, 0.025, 0.018, side * w / 2, y, z + face * 0.56, seam);
        for (let i = 1; i < 5; i++) box(group, 0.025, 1.47, 0.018, side * (0.6 + (w / 2 - 0.6) * i / 5), h - 0.74, z + face * 0.56, seam);
      }
    });
    box(group, 1.15, 0.85, 0.7, 0, h - 0.77, z, material('#a53340'));
  });
  [-1, 1].forEach(side => {
    box(group, 8, 3.35, 5.5, side * 12.1, 1.675, -1, tile);
    box(group, 8.6, 0.2, 6, side * 12.1, 3.45, -1, M.trim);
    box(group, 2.7, 2.1, 0.1, side * 11, 1.7, 1.8, M.glass);
    for (let i = 0; i < 3; i++) box(group, 0.075, 2.1, 0.14, side * 11 - 1.35 + i * 1.35, 1.7, 1.86, M.frame);
    box(group, 2.9, 0.12, 0.3, side * 11, 0.6, 1.9, sill);
    box(group, 2.9, 0.13, 0.65, side * 11, 2.81, 2, M.trim);
    box(group, 0.1, 2.5, 1.05, side * 8.05, 1.25, -0.65, black);
    box(group, 0.11, 1.25, 2.05, side * 8.05, 2, 0.95, M.glass);
    for (let i = 0; i < 4; i++) box(group, 0.14, 1.3, 0.045, side * 8.03, 2, 0.1 + i * 0.56, metal);
    box(group, 0.13, 0.055, 2.1, side * 8.03, 1.84, 0.95, metal);
    box(group, 1.1, 0.62, 0.4, side * 14, 2.55, 1.98, M.white);
    for (let i = 0; i < 7; i++) box(group, 0.7, 0.023, 0.025, side * 14 + 0.05, 2.32 + i * 0.065, 2.2, panelEdge);
    [-0.45, 0.45].forEach(offset => box(group, 0.06, 0.2, 0.5, side * 14 + offset, 2.2, 2, metal));
    box(group, 0.8, 3.3, 0.16, side * 15, 1.7, 1.85, M.ivory);
    if (side > 0) sign(group, '邯郸市第一中学', 0.54, 2.9, side * 15, 1.85, 1.95, '#8c713e', true);
  });
  sign(group, '勤 奋', 3.4, 0.7, -12.4, 4.1, 0.9, '#a13c31');
  sign(group, '求 是', 3.4, 0.7, 12.4, 4.1, 0.9, '#a13c31');
  // 视频中的伸缩门收在一侧；保留通行口，不添加整幅关闭栏门。
  const gateZ = -3.05, packedStart = 3.2, packedLength = 3.25;
  function diagonal(x1, y1, x2, y2, z, thickness = 0.035) {
    const length = Math.hypot(x2 - x1, y2 - y1);
    const rail = box(group, length, thickness, thickness, (x1 + x2) / 2, (y1 + y2) / 2, z, metal);
    rail.rotation.z = Math.atan2(y2 - y1, x2 - x1);
  }
  for (let i = 0; i <= 15; i++) {
    const x = packedStart + i / 15 * packedLength;
    box(group, 0.055, 1.75, 0.055, x, 0.98, gateZ, metal);
    if (i < 15) for (const z of [gateZ - 0.22, gateZ + 0.22]) {
      const next = x + packedLength / 15;
      diagonal(x, 0.35, next, 1.55, z); diagonal(x, 1.55, next, 0.35, z);
    }
    if (i % 3 === 0) {
      const wheel = cylinder(group, 0.1, 0.1, 0.08, x, 0.12, gateZ, black, 10); wheel.rotation.x = Math.PI / 2;
    }
  }
  box(group, 0.4, 1.8, 0.65, packedStart - 0.14, 0.95, gateZ, panelEdge);
  box(group, 0.22, 1.7, 0.035, packedStart - 0.14, 0.98, gateZ + 0.34, M.red);
  box(group, 13, 0.015, 0.09, 0, 0.02, gateZ, metal);
  // 原图门框两侧可见砖铺人行带和路缘，宽度受原门房边界约束。
  [-1, 1].forEach(side => {
    box(group, 1.55, 0.1, 7, side * 7, 0.05, -0.3, M.paving);
    box(group, 0.12, 0.16, 7, side * 6.2, 0.08, -0.3, M.trim);
  });
  return consolidate(group);
}

