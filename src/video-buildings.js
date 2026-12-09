import * as THREE from 'three';
import { consolidate } from './campus.js';
import { mapPixelToLocal } from './geography.js';
import { videoMaterials, metreUvs } from './video-materials.js';

// Counted storeys and architectural types, checked against the supplied aerial
// and ground videos. Heights remain estimates, not camera-calibrated surveys.
export const BUILDING_PROFILES = {
  lizhi: { floors: 4, height: 13.4, courtyard: true },
  boxue: { floors: 4, height: 13.4, courtyard: true },
  shiben: { floors: 4, height: 13.3, ivy: true },
  chaoyue: { floors: 4, height: 13.3, ivy: true },
  lab: { floors: 2, height: 7.5 },
  'dorm-male': { floors: 4, height: 13.6 },
  'dorm-female': { floors: 4, height: 13.6 },
  'laboratory-annex': { floors: 1, height: 10.4, blueRoof: true },
  'south-annex': { floors: 2, height: 7.2 },
  'northwest-annex': { floors: 2, height: 7.2 },
  science: { floors: 3, height: 11.5 },
};

const polygon = points => new THREE.Shape(points.map(([x, z]) => new THREE.Vector2(x, -z)));
function body(group, points, height, material, y = 0, holes = []) {
  const shape = polygon(points); holes.forEach(loop => shape.holes.push(new THREE.Path(loop.map(([x, z]) => new THREE.Vector2(x, -z)))));
  const geometry = new THREE.ExtrudeGeometry(shape, { depth: height, bevelEnabled: false });
  geometry.rotateX(-Math.PI / 2); metreUvs(geometry);
  const mesh = new THREE.Mesh(geometry, material); mesh.position.y = y; mesh.castShadow = mesh.receiveShadow = true; group.add(mesh);
}

function cube(group, material, size, position, rotation = 0) {
  const geometry = new THREE.BoxGeometry(...size); if (material.userData.worldTexture) metreUvs(geometry);
  const mesh = new THREE.Mesh(geometry, material); mesh.position.set(...position); mesh.rotation.y = rotation;
  mesh.castShadow = mesh.receiveShadow = true; group.add(mesh); return mesh;
}

function offsetLoop(loop, distance) {
  const area = loop.reduce((sum, a, i) => { const b = loop[(i + 1) % loop.length]; return sum + a[0] * b[1] - b[0] * a[1]; }, 0);
  const lines = loop.map((a, i) => {
    const b = loop[(i + 1) % loop.length], dx = b[0] - a[0], dz = b[1] - a[1], length = Math.hypot(dx, dz);
    const scale = (area > 0 ? 1 : -1) * distance / length;
    return { a: [a[0] + dz * scale, a[1] - dx * scale], d: [dx, dz] };
  });
  return lines.map((current, i) => {
    const previous = lines[(i + lines.length - 1) % lines.length];
    const [ax, az] = previous.a, [dx, dz] = previous.d, [bx, bz] = current.a, [ex, ez] = current.d;
    const determinant = dx * ez - dz * ex;
    const t = ((bx - ax) * ez - (bz - az) * ex) / determinant;
    return [ax + t * dx, az + t * dz];
  });
}

function wallFrames(group, loop, height, floors, inner = false, skipEdges = []) {
  const m = videoMaterials(), floorH = height / floors;
  const signedArea = loop.reduce((sum, a, i) => { const b = loop[(i + 1) % loop.length]; return sum + a[0] * b[1] - b[0] * a[1]; }, 0);
  loop.forEach((a, i) => {
    if (skipEdges.includes(i)) return;
    const b = loop[(i + 1) % loop.length], dx = b[0] - a[0], dz = b[1] - a[1], length = Math.hypot(dx, dz);
    const rotation = -Math.atan2(dz, dx), sign = (signedArea > 0 ? 1 : -1) * (inner ? -1 : 1);
    const normal = [sign * dz / length, -sign * dx / length];
    const bays = Math.max(1, Math.round(length / 3.5));
    const onWall = (t, y, offset = .1) => [a[0] + dx * t + normal[0] * offset, y, a[1] + dz * t + normal[1] * offset];
    for (let floor = 0; floor < floors; floor++) {
      for (let bay = 0; bay < bays; bay++) {
        const t = (bay + .5) / bays, y = .95 + floor * floorH + 1.0;
        const width = Math.min(2.1, length / bays - .65), wh = 1.65;
        const sill = onWall(t, y - wh / 2 - .08, .22);
        cube(group, m.dark, [width + .12, wh + .16, .12], onWall(t, y, .06), rotation);
        cube(group, (bay + floor) % 4 ? m.glass : m.glassAlt, [width, wh, .09], onWall(t, y, .14), rotation);
        cube(group, m.white, [width + .25, .12, .32], sill, rotation);
        for (const fraction of [-.5, -.16, .16, .5]) {
          const p = onWall(t + fraction * width / length, y, .21);
          cube(group, m.frame, [.045, wh + .08, .06], p, rotation);
        }
        cube(group, m.frame, [width, .055, .07], onWall(t, y + .3, .21), rotation);
        cube(group, m.frame, [width, .055, .07], onWall(t, y - wh / 2, .21), rotation);
        if (!inner && floor < 2) {
          // The old campus has slim exterior security grilles, not solid teal windows.
          for (let bar = 0; bar <= 5; bar++) cube(group, m.frame, [.025, wh + .13, .035], onWall(t + (bar / 5 - .5) * width / length, y, .4), rotation);
          for (const dy of [-.74, .74]) cube(group, m.frame, [width + .1, .025, .035], onWall(t, y + dy, .4), rotation);
        }
        if (!inner && bay % 3 === 1 && length > 12) {
          const p = onWall(t + (width / 2 + .4) / length, y - .55, .35);
          cube(group, m.white, [.78, .52, .39], p, rotation);
          const fan = new THREE.Mesh(new THREE.CylinderGeometry(.19, .19, .025, 12), m.frame);
          fan.rotation.set(Math.PI / 2, 0, rotation); fan.position.set(...onWall(t + (width / 2 + .4) / length, y - .55, .56)); group.add(fan);
        }
      }
    }
    // Separate roof cap, drainpipes and restrained floor belts break up the mass.
    cube(group, m.white, [length + .15, .46, .32], onWall(.5, height + .17, .02), rotation);
    for (let floor = 1; floor < floors; floor++) cube(group, m.trim, [length, .12, .1], onWall(.5, floor * floorH, .14), rotation);
    if (!inner) for (const t of [.02, .98]) cube(group, m.trim, [.085, height, .085], onWall(t, height / 2, .25), rotation);
  });
}

function courtyardGallery(group, holes, coreHoles, height, floors) {
  const m = videoMaterials(), fh = height / floors;
  holes.forEach((court, index) => {
    const expanded = coreHoles[index];
    body(group, court, .1, m.concrete, .09);
    for (let floor = 1; floor < floors; floor++) body(group, expanded, .16, m.concrete, floor * fh, [court]);
    wallFrames(group, expanded, height, floors, true, [1]);
    const center = court.reduce((s, p) => [s[0] + p[0] / court.length, s[1] + p[1] / court.length], [0, 0]);
    court.forEach((a, i) => {
      const b = court[(i + 1) % court.length], dx = b[0] - a[0], dz = b[1] - a[1], len = Math.hypot(dx, dz), rot = -Math.atan2(dz, dx);
      const bays = Math.ceil(len / 3.4);
      const at = (t, y) => [a[0] + dx * t, y, a[1] + dz * t];
      for (let bay = 0; bay <= bays; bay++) cube(group, m.white, [.25, height, .25], at(bay / bays, height / 2));
      for (let floor = 1; floor < floors; floor++) {
        cube(group, m.green, [len, .09, .09], at(.5, floor * fh + 1.05), rot);
        cube(group, m.green, [len, .05, .05], at(.5, floor * fh + .18), rot);
        const bars = Math.ceil(len / .2);
        for (let bar = 0; bar <= bars; bar++) cube(group, m.green, [.025, .83, .025], at(bar / bars, floor * fh + .61));
      }
    });
    // A weathered square court and green base strip read at both aerial and eye level.
    const ring = offsetLoop(court, -.35);
    body(group, court, .035, m.green, .21, [ring]);
    cube(group, m.concrete, [1.5, .02, 1.5], [center[0], .23, center[1]]);
  });
}

function rooftop(group, loop, h, material, holes) {
  body(group, loop, .14, material, h, holes);
  const m = videoMaterials();
  const a = loop[0], b = loop[1], c = loop[2], dx = b[0] - a[0], dz = b[1] - a[1];
  const length = Math.hypot(dx, dz), angle = -Math.atan2(dz, dx);
  for (let i = 1; i < Math.max(2, length / 8); i++) {
    const t = i / Math.max(2, Math.floor(length / 8));
    cube(group, m.trim, [.23, .28, .23], [a[0] + dx * t + (c[0] - b[0]) * .35, h + .14, a[1] + dz * t + (c[1] - b[1]) * .35], angle);
  }
}

export function createVideoBuilding(item) {
  const m = videoMaterials(), profile = BUILDING_PROFILES[item.id] || { floors: 3, height: item.heightEstimate };
  const group = new THREE.Group(); group.name = item.name;
  const height = profile.height;
  const wallMaterial = profile.ivy ? m.brick : m.tile;
  const corners = item.footprintPixels.map(mapPixelToLocal), holes = (item.courtyardHolesPixels || []).map(loop => loop.map(mapPixelToLocal));
  const coreHoles = holes.map(loop => offsetLoop(loop, 1.7));
  group.userData = { id: item.id, title: item.name, kind: 'reference', referenceIds: [...new Set([...item.evidenceIds, 'video-aerial-layout', 'video-immersive-season'])],
    confidence: '视频观察楼层与立面 · 历史影像底图 · 尺寸估算',
    description: `${item.note} 本版参照航拍和地面视频细化窗框、空调、屋顶与走廊；可见层数按${profile.floors}层建模，高度约${height}米为估算。${holes.length ? '内院采用实体楼板、立柱和翠绿栏杆的敞开走廊。' : ''}`,
    footprintPixels: item.footprintPixels, heightEstimate: height, observedFloors: profile.floors, videoRefined: true };
  if (holes.length) {
    // Aerial footage shows three substantial classroom wings and a narrow
    // bridge/gallery on the fourth side, rather than a solid four-wing block.
    for (const edge of [0, 2, 3]) {
      const next = (edge + 1) % 4;
      const wing = [corners[edge], corners[next], coreHoles[0][next], coreHoles[0][edge]];
      body(group, wing, height, wallMaterial);
      rooftop(group, wing, height, m.roof, []);
    }
    wallFrames(group, corners, height, profile.floors, false, [1]);
  } else {
    body(group, corners, height, wallMaterial);
    body(group, corners, .45, m.concrete);
    wallFrames(group, corners, height, profile.floors);
    rooftop(group, corners, height, profile.blueRoof ? new THREE.MeshStandardMaterial({ color: '#5e9da8', roughness: .7, metalness: .2 }) : m.roof, []);
  }
  if (holes.length) {
    courtyardGallery(group, holes, coreHoles, height, profile.floors);
  }
  return consolidate(group);
}
