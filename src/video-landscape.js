import * as THREE from 'three';
import { consolidate } from './campus.js';
import { mapPixelToLocal } from './geography.js';
import { videoMaterials, seededRandom, metreUvs } from './video-materials.js';

let leafMaterial, hedgeMaterial, crownMaterial;
function foliageMaterial(hedge = false) {
  if (hedge ? hedgeMaterial : leafMaterial) return hedge ? hedgeMaterial : leafMaterial;
  const canvas = document.createElement('canvas'); canvas.width = canvas.height = 256;
  const ctx = canvas.getContext('2d'), random = seededRandom(hedge ? 42 : 18);
  ctx.clearRect(0, 0, 256, 256);
  for (let i = 0; i < (hedge ? 95 : 57); i++) {
    const x = 128 + (random() - .5) * 215, y = 128 + (random() - .5) * 215;
    ctx.save(); ctx.translate(x, y); ctx.rotate(random() * Math.PI);
    ctx.fillStyle = ['#768e3d', '#4b762f', '#729643', '#315c2d', '#93a54e'][Math.floor(random() * 5)];
    ctx.beginPath(); ctx.ellipse(0, 0, 5 + random() * 9, 3 + random() * 5, 0, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = '#80974c'; ctx.lineWidth = .5; ctx.beginPath(); ctx.moveTo(-7, 0); ctx.lineTo(7, 0); ctx.stroke(); ctx.restore();
  }
  const map = new THREE.CanvasTexture(canvas); map.colorSpace = THREE.SRGBColorSpace; map.anisotropy = 4;
  const material = new THREE.MeshStandardMaterial({ map, alphaTest: .2, alphaToCoverage: true, side: THREE.DoubleSide, roughness: .94, vertexColors: true });
  if (hedge) hedgeMaterial = material; else leafMaterial = material;
  return material;
}

function coloredGeometry(geometry, color) {
  const values = new Float32Array(geometry.attributes.position.count * 3);
  for (let i = 0; i < values.length; i += 3) { values[i] = color.r; values[i + 1] = color.g; values[i + 2] = color.b; }
  geometry.setAttribute('color', new THREE.BufferAttribute(values, 3)); return geometry;
}

function crownCore(group, position, radius, random, conifer = false) {
  crownMaterial ||= new THREE.MeshStandardMaterial({ vertexColors: true, roughness: .98 });
  const geometry = conifer ? new THREE.ConeGeometry(radius, radius * 1.4, 9, 3) : new THREE.SphereGeometry(radius, 10, 7);
  const p = geometry.attributes.position, colors = new Float32Array(p.count * 3);
  for (let i = 0; i < p.count; i++) {
    const distortion = .86 + random() * .24;
    p.setXYZ(i, p.getX(i) * distortion, p.getY(i) * distortion, p.getZ(i) * distortion);
    const color = new THREE.Color().setHSL(conifer ? .27 : .24, .38, .075 + random() * .045);
    colors.set([color.r, color.g, color.b], i * 3);
  }
  geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3)); geometry.computeVertexNormals();
  const mesh = new THREE.Mesh(geometry, crownMaterial); mesh.position.set(...position);
  if (!conifer) mesh.scale.set(1.08, .8, 1);
  mesh.castShadow = mesh.receiveShadow = true; group.add(mesh);
}

function cube(group, size, position, material, rotation = 0) {
  const geometry = new THREE.BoxGeometry(...size); if (material.userData.worldTexture) metreUvs(geometry);
  const mesh = new THREE.Mesh(geometry, material); mesh.position.set(...position); mesh.rotation.y = rotation;
  mesh.castShadow = mesh.receiveShadow = true; group.add(mesh); return mesh;
}

function branch(group, a, b, radius, material) {
  const start = new THREE.Vector3(...a), end = new THREE.Vector3(...b), delta = end.clone().sub(start);
  const geometry = new THREE.CylinderGeometry(radius * .55, radius, delta.length(), 7); metreUvs(geometry);
  const mesh = new THREE.Mesh(geometry, material); mesh.position.copy(start.add(end).multiplyScalar(.5));
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), delta.normalize()); mesh.castShadow = true; group.add(mesh);
}

function leafCard(group, position, scale, random, hedge = false) {
  const color = new THREE.Color().setHSL(.23 + random() * .045, .24 + random() * .15, .36 + random() * .24);
  const geometry = coloredGeometry(new THREE.PlaneGeometry(scale, scale), color);
  const mesh = new THREE.Mesh(geometry, foliageMaterial(hedge)); mesh.position.set(...position);
  mesh.rotation.set((random() - .5) * Math.PI, random() * Math.PI, random() * Math.PI);
  mesh.castShadow = mesh.receiveShadow = true; group.add(mesh);
}

function broadleaf(group, x, z, height, random, radius = 4.3) {
  const m = videoMaterials(), fork = height * .43;
  const trunkRadius = .3 + random() * .08;
  branch(group, [x, 0, z], [x + .18, fork, z + .15], trunkRadius, m.bark);
  // Paint surrounds the bark, rather than a smaller white cylinder hiding
  // inside the tapered trunk. The narrow red ring sits just above the white.
  for (const [top, bottom, h, y, material] of [[trunkRadius, trunkRadius + .025, 1.45, .725, m.white], [trunkRadius + .007, trunkRadius + .012, .115, 1.42, m.red]]) {
    const paint = new THREE.Mesh(new THREE.CylinderGeometry(top, bottom, h, 10), material); paint.position.set(x + .025, y, z + .02); group.add(paint);
  }
  for (let limb = 0; limb < 6; limb++) {
    const angle = limb / 6 * Math.PI * 2 + random() * .5;
    const cx = x + Math.cos(angle) * radius * .53, cz = z + Math.sin(angle) * radius * .53;
    const cy = height * (.7 + random() * .17);
    branch(group, [x + .18, fork, z + .15], [cx, cy - .65, cz], .14, m.bark);
    // A softly irregular opaque interior keeps the canopy present in distant
    // views; fine alpha-cut leaves describe its outer silhouette up close.
    crownCore(group, [cx, cy, cz], radius * (.36 + random() * .07), random);
    for (let j = 0; j < 27; j++) {
      const a = random() * Math.PI * 2, rr = Math.sqrt(random()) * radius * .56;
      leafCard(group, [cx + Math.cos(a) * rr, cy + (random() - .4) * radius * .9, cz + Math.sin(a) * rr], 1.45 + random() * 1.15, random);
    }
  }
  // Cast-iron green tree grates and white kerbs recur throughout the main video.
  cube(group, [1.9, .055, 1.9], [x, .14, z], m.green);
  for (let i = -4; i <= 4; i++) cube(group, [1.8, .035, .026], [x, .18, z + i * .19], m.frame);
}

function cedar(group, x, z, height, random) {
  const m = videoMaterials(); branch(group, [x, 0, z], [x, height, z], .19, m.bark);
  for (let layer = 0; layer < 7; layer++) {
    const y = height * (.25 + layer * .095), r = height * (.23 - layer * .025);
    crownCore(group, [x, y, z], r * .8, random, true);
    for (let j = 0; j < 17; j++) {
      const angle = j / 17 * Math.PI * 2;
      leafCard(group, [x + Math.cos(angle) * r * .65, y + random() * .65, z + Math.sin(angle) * r * .65], Math.max(.7, r * 1.3), random);
    }
  }
}

function hedge(group, aPixel, bPixel, width = 1.0, height = .85) {
  const a = mapPixelToLocal(aPixel), b = mapPixelToLocal(bPixel), random = seededRandom(Math.floor(aPixel[0] * 41 + bPixel[1]));
  const length = Math.hypot(b[0] - a[0], b[1] - a[1]), rotation = -Math.atan2(b[1] - a[1], b[0] - a[0]), m = videoMaterials();
  const green = new THREE.MeshStandardMaterial({ color: '#355d31', roughness: .97 });
  cube(group, [length, height * .65, width * .8], [(a[0] + b[0]) / 2, height * .38, (a[1] + b[1]) / 2], green, rotation);
  cube(group, [length + .15, .25, width + .3], [(a[0] + b[0]) / 2, .16, (a[1] + b[1]) / 2], m.white, rotation);
  const count = Math.ceil(length / .55);
  for (let i = 0; i <= count; i++) {
    const t = i / count;
    for (let j = 0; j < 4; j++) leafCard(group, [a[0] + (b[0] - a[0]) * t + (random() - .5) * width, height * .7 + random() * .3, a[1] + (b[1] - a[1]) * t + (random() - .5) * width], .65 + random() * .3, random, true);
  }
}

function segment(group, aPixel, bPixel, width, material, y = .08, thickness = .05) {
  const a = mapPixelToLocal(aPixel), b = mapPixelToLocal(bPixel), dx = b[0] - a[0], dz = b[1] - a[1];
  cube(group, [Math.hypot(dx, dz) + .05, thickness, width], [(a[0] + b[0]) / 2, y, (a[1] + b[1]) / 2], material, -Math.atan2(dz, dx));
}

function gardenWalk(group, pixels, width = 1.7) {
  const m = videoMaterials();
  for (let i = 1; i < pixels.length; i++) segment(group, pixels[i - 1], pixels[i], width, m.concrete, .14);
}

function pergola(group, start, end) {
  const m = videoMaterials(), a = mapPixelToLocal(start), b = mapPixelToLocal(end), len = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const walk = new THREE.Group(); walk.position.set(a[0], 0, a[1]); walk.rotation.y = -Math.atan2(b[1] - a[1], b[0] - a[0]); group.add(walk);
  const wood = new THREE.MeshStandardMaterial({ color: '#705443', roughness: .9 });
  cube(walk, [len + 1, .12, 2.4], [len / 2, .14, 0], m.brick);
  for (let x = 0; x <= len; x += 3.2) for (const side of [-1, 1]) {
    cube(walk, [.2, 2.8, .2], [x, 1.4, side * 1.1], wood);
    cube(walk, [.4, .25, .4], [x, .125, side * 1.1], m.concrete);
  }
  for (const z of [-1.1, 1.1]) cube(walk, [len + .6, .22, .18], [len / 2, 2.85, z], wood);
  for (let x = -.25; x < len + .5; x += .55) cube(walk, [.12, .15, 3], [x, 3.03, 0], wood);
  const random = seededRandom(162);
  for (let x = 0; x < len; x += .65) for (const z of [-.9, 0, .9]) leafCard(walk, [x, 3.15, z], 1.15, random, true);
  walk.name = '视频参照木廊架 · 细部与落点估算';
}

function lamp(group, pixel) {
  const m = videoMaterials(), [x, z] = mapPixelToLocal(pixel);
  branch(group, [x, 0, z], [x, 4.6, z], .07, m.white);
  for (const offset of [-.55, 0, .55]) {
    branch(group, [x, 3.9, z], [x + offset, offset ? 4.45 : 4.95, z], .035, m.white);
    const mesh = new THREE.Mesh(new THREE.SphereGeometry(.22, 10, 7), m.white); mesh.position.set(x + offset, offset ? 4.6 : 5.1, z); group.add(mesh);
  }
}

function furniture(group, pixel, rotation = 0) {
  const m = videoMaterials(), [x, z] = mapPixelToLocal(pixel), g = new THREE.Group(); g.position.set(x, 0, z); g.rotation.y = rotation; group.add(g);
  // Paired grey waste bins, a small bench and a framed campus noticeboard.
  for (const side of [-1, 1]) {
    cube(g, [.43, .8, .42], [side * .24, .44, 0], m.frame);
    cube(g, [.29, .1, .02], [side * .24, .69, .22], m.dark);
    cube(g, [.15, .15, .025], [side * .24, .43, .22], side > 0 ? m.green : m.red);
  }
  cube(g, [1.05, .08, .55], [0, .91, 0], m.white);
  for (let i = 0; i < 4; i++) cube(g, [1.8, .065, .11], [2.7, .48, -.2 + i * .15], m.bark);
  for (const side of [-1, 1]) cube(g, [.12, .45, .6], [2.7 + side * .63, .23, 0], m.concrete);
}

export function createVideoLandscape() {
  const group = new THREE.Group(); group.name = '浓绿季节的林荫路与庭园';
  group.userData = { id: 'video-landscape', referenceIds: ['video-immersive-season', 'video-immersive-garden'], season: '繁茂绿叶期',
    note: '树种组合、白刷红环、绿篱、花架、砖铺路和日照参照主视频；单株树位、绿化边界和家具落点按画面关系估算。' };
  const m = videoMaterials(), random = seededRandom(8462);
  const axis = [[518, 245], [514, 278], [510, 316], [504, 355], [502, 384]];
  for (let i = 1; i < axis.length; i++) {
    segment(group, axis[i - 1], axis[i], 8.1, m.asphalt, .14, .09);
    for (const side of [-1, 1]) {
      const a = [axis[i - 1][0] + side * 6.7, axis[i - 1][1]], b = [axis[i][0] + side * 6.7, axis[i][1]];
      segment(group, a, b, 4.4, m.brick, .16, .1);
      segment(group, [a[0] - side * 2.1, a[1]], [b[0] - side * 2.1, b[1]], .16, m.white, .23, .23);
    }
    // A fine yellow centre guide is visible on the campus service lanes.
    const line = new THREE.MeshStandardMaterial({ color: '#b9a34d', roughness: .97 });
    segment(group, axis[i - 1], axis[i], .09, line, .2, .012);
  }
  for (let y = 258; y < 379; y += 10.8) {
    const cx = 518 - (y - 245) * .117;
    for (const side of [-1, 1]) {
      const [x, z] = mapPixelToLocal([cx + side * 7.2, y]);
      broadleaf(group, x, z, 12.5 + random() * 3, random, 4.3 + random() * .9);
    }
  }
  for (let y = 281; y < 402; y += 14) {
    const [x, z] = mapPixelToLocal([582 - (y - 281) * .1, y]); cedar(group, x, z, 10 + random() * 3, random);
  }
  for (let y = 270; y < 395; y += 14) {
    const [x, z] = mapPixelToLocal([435 - (y - 270) * .1, y]); cedar(group, x, z, 9 + random() * 3, random);
  }
  for (const [a, b] of [
    [[495, 274], [491, 310]], [[530, 279], [526, 316]],
    [[496, 328], [493, 350]], [[526, 337], [524, 354]],
    [[447, 313], [490, 319]], [[537, 321], [573, 326]],
    [[449, 352], [490, 357]], [[527, 357], [570, 363]],
  ]) hedge(group, a, b, 1.2, .9);
  for (const [a, b] of [[[497, 284], [493, 308]], [[530, 291], [527, 311]], [[500, 332], [498, 347]]]) gardenWalk(group, [a, b]);
  pergola(group, [496, 281], [493, 303]);
  pergola(group, [530, 292], [528, 309]);
  for (let y = 266; y < 379; y += 23) { const cx = 518 - (y - 245) * .117; lamp(group, [cx - 4.8, y]); furniture(group, [cx + 9.7, y + 1]); }
  for (const [px, py] of [[498, 320], [524, 328], [498, 358], [525, 367], [510, 389], [553, 390], [482, 384]]) {
    const [x, z] = mapPixelToLocal([px, py]); broadleaf(group, x, z, 10.5 + random() * 2, random, 3.7);
  }
  return consolidate(group);
}

export function createWallIvy(item) {
  const group = new THREE.Group(); group.name = `${item.name} · 爬山虎与枝蔓`;
  const corners = item.footprintPixels.map(mapPixelToLocal), random = seededRandom(item.id.length * 231), m = videoMaterials();
  // The principal old blocks are heavily overgrown in the chosen season.
  for (const edge of [0, 2]) {
    const a = corners[edge], b = corners[(edge + 1) % corners.length], dx = b[0] - a[0], dz = b[1] - a[1], len = Math.hypot(dx, dz);
    const nx = dz / len * .28, nz = -dx / len * .28;
    for (let vine = 0; vine < Math.floor(len / .9); vine++) {
      const t = (vine + random() * .3) / Math.floor(len / .9), x = a[0] + dx * t + nx, z = a[1] + dz * t + nz;
      const h = 8.5 + random() * 4;
      branch(group, [x, 0, z], [x + (random() - .5) * .4, h, z], .025, m.bark);
      for (let y = .7; y < h; y += .55) {
        if (random() < .2) continue;
        leafCard(group, [x + (random() - .5) * .65, y, z + (random() - .5) * .15], .8 + random() * .7, random, true);
      }
    }
  }
  return consolidate(group);
}
