import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import observations from './data/panorama-detail-observations.json';
import boxueParapet from './data/boxue-parapet-observations.json';
import shapePriors from './data/structure-regularization.json';
import localDecisions from './data/local-refinement-decisions.json';
import scienceLandmarks from './data/reconstructed-landmarks.json';

// Detail coordinates follow the video-reconstructed parts. Panorama cube face
// labels never supply world directions, and no photograph is used as a facade.
const UNIT_BOX = new THREE.BoxGeometry(1, 1, 1);
const UP = new THREE.Vector3(0, 1, 0);
const MATERIALS = {
  white: new THREE.MeshStandardMaterial({ color: '#e8e7df', roughness: .83 }),
  stone: new THREE.MeshStandardMaterial({ color: '#c8ccc7', roughness: .73 }),
  frame: new THREE.MeshStandardMaterial({ color: '#afb8b5', roughness: .55, metalness: .32 }),
  blueFrame: new THREE.MeshStandardMaterial({ color: '#347eaf', roughness: .62, metalness: .12 }),
  glass: new THREE.MeshStandardMaterial({ color: '#173e62', roughness: .24, metalness: .13, side: THREE.DoubleSide }),
  paleGlass: new THREE.MeshStandardMaterial({ color: '#83aeb9', roughness: .28, metalness: .08, transparent: true, opacity: .43, depthWrite: false, side: THREE.DoubleSide }),
  dark: new THREE.MeshStandardMaterial({ color: '#26352f', roughness: .82 }),
  brown: new THREE.MeshStandardMaterial({ color: '#65554d', roughness: .78 }),
  gold: new THREE.MeshStandardMaterial({ color: '#aa9159', roughness: .6, metalness: .25 }),
  floor: new THREE.MeshStandardMaterial({ color: '#c3bbb0', roughness: .88 }),
  doorRed: new THREE.MeshStandardMaterial({ color: '#875347', roughness: .82 }),
};

function registry(input) {
  const rows = Array.isArray(input) ? input : input?.objects;
  if (rows) return new Map(rows.filter(o => o.parts?.length).map(o => [o.id, { ...o, node: o.object3D }]));
  const root = input?.isObject3D ? input : input?.group;
  const result = new Map();
  root?.traverse(node => {
    if (!node.isMesh || !node.userData.partId || !node.userData.polygon) return;
    const id = node.userData.entityId;
    if (!result.has(id)) result.set(id, { id, parts: [], node: node.parent });
    result.get(id).parts.push({ ...node.userData, id: node.userData.partId });
  });
  return result;
}

function batch(entityId, title, evidence) {
  const geometries = new Map();
  const group = new THREE.Group();
  group.name = `panorama-details-${entityId}`;
  group.userData = { entityId, name: title, kind: 'observed-architectural-details', evidence,
    reliability: observations.metricUncertainty, geometrySource: 'src/data/panorama-detail-observations.json',
    sourcePolicy: '视频定位与全景同物件核对；构件截面估算，无整图立面贴片' };
  let componentCount = 0;
  const add = (geometry, material) => {
    if (!geometries.has(material)) geometries.set(material, []);
    const source = geometry.index ? geometry.toNonIndexed() : geometry;
    if (source !== geometry) geometry.dispose();
    geometries.get(material).push(source); componentCount += 1;
  };
  const box = (center, size, material, angle = 0) => {
    const transform = new THREE.Matrix4().compose(new THREE.Vector3(...center),
      new THREE.Quaternion().setFromAxisAngle(UP, angle), new THREE.Vector3(...size));
    add(UNIT_BOX.clone().applyMatrix4(transform), material);
  };
  const member = (a, b, width, material, depth = width) => {
    const start = new THREE.Vector3(...a), end = new THREE.Vector3(...b), delta = end.clone().sub(start);
    const length = delta.length();
    if (length < 1e-5) return;
    const q = new THREE.Quaternion().setFromUnitVectors(UP, delta.divideScalar(length));
    add(UNIT_BOX.clone().applyMatrix4(new THREE.Matrix4().compose(start.add(end).multiplyScalar(.5), q,
      new THREE.Vector3(width, length, depth))), material);
  };
  const sphere = (center, radius, material) => {
    add(new THREE.SphereGeometry(radius, 10, 7).translate(...center), material);
  };
  const finish = () => {
    for (const [material, list] of geometries) {
      const merged = mergeGeometries(list, false);
      list.forEach(g => g.dispose());
      if (!merged) throw new Error(`Cannot merge ${entityId} detail components`);
      merged.computeBoundingBox(); merged.computeBoundingSphere();
      const mesh = new THREE.Mesh(merged, MATERIALS[material]);
      mesh.name = `${entityId}-observed-${material}`;
      mesh.castShadow = material !== 'paleGlass'; mesh.receiveShadow = true;
      mesh.userData = { ...group.userData, partId: mesh.name, detailMaterial: material };
      group.add(mesh);
    }
    group.userData.componentCount = componentCount;
    return group;
  };
  return { group, add, box, member, sphere, finish };
}

function normalAt(polygon, edge) {
  const a = polygon[edge], b = polygon[(edge + 1) % polygon.length];
  const v = [b[0] - a[0], b[1] - a[1]], length = Math.hypot(...v);
  const n = [-v[1] / length, v[0] / length];
  const center = polygon.reduce((sum, p) => [sum[0] + p[0] / polygon.length, sum[1] + p[1] / polygon.length], [0, 0]);
  if (n[0] * ((a[0] + b[0]) / 2 - center[0]) + n[1] * ((a[1] + b[1]) / 2 - center[1]) < 0) return n.map(v => -v);
  return n;
}

function panel(B, a, b, bottom, top, material = 'glass', offset = [0, 0], thickness = .045) {
  const dx = b[0] - a[0], dz = b[1] - a[1], length = Math.hypot(dx, dz);
  B.box([(a[0] + b[0]) / 2 + offset[0], (bottom + top) / 2, (a[1] + b[1]) / 2 + offset[1]],
    [length, top - bottom, thickness], material, -Math.atan2(dz, dx));
}

function framedPanel(B, a, b, bottom, top, options = {}) {
  const n = options.normal ?? [0, -1], offset = n.map(v => v * (options.offset ?? .075));
  panel(B, a, b, bottom, top, options.glass ?? 'glass', offset);
  const frame = options.frame ?? 'frame', width = options.frameWidth ?? .065;
  const A = [a[0] + offset[0], a[1] + offset[1]], C = [b[0] + offset[0], b[1] + offset[1]];
  B.member([A[0], bottom, A[1]], [C[0], bottom, C[1]], width, frame);
  B.member([A[0], top, A[1]], [C[0], top, C[1]], width, frame);
  const cols = options.columns ?? 1;
  for (let i = 0; i <= cols; i++) {
    const t = i / cols, x = A[0] + (C[0] - A[0]) * t, z = A[1] + (C[1] - A[1]) * t;
    B.member([x, bottom, z], [x, top, z], width, frame);
  }
  for (const y of options.barsY ?? []) B.member([A[0], y, A[1]], [C[0], y, C[1]], width, frame);
}

function windowAt(B, edgeA, edgeB, x, y, width, height, normal, columns = 2) {
  const v = new THREE.Vector2(edgeB[0] - edgeA[0], edgeB[1] - edgeA[1]).normalize();
  const t = Math.abs(v.x) > .01 ? (x - edgeA[0]) / v.x : x;
  const center = [edgeA[0] + v.x * t, edgeA[1] + v.y * t];
  const a = [center[0] - v.x * width / 2, center[1] - v.y * width / 2];
  const b = [center[0] + v.x * width / 2, center[1] + v.y * width / 2];
  framedPanel(B, a, b, y - height / 2, y + height / 2, { normal, columns, barsY: [y - height * .18] });
  panel(B, a, b, y - height / 2 - .11, y - height / 2, 'stone', normal.map(v => v * .13), .18);
}

function label(B, text, center, size, angle, vertical = false) {
  if (typeof document === 'undefined') return;
  const canvas = document.createElement('canvas');
  // A separately placed glyph needs the texture aspect of its plane, so it
  // keeps its original proportions when following the curved front fascia.
  canvas.width = vertical ? 180 : [...text].length === 1 ? Math.round(180 * size[0] / size[1]) : 768;
  canvas.height = vertical ? 720 : 180;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#b4a16a'; ctx.font = `${vertical ? 140 : 142}px "Noto Serif CJK SC", "Songti SC", serif`;
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  if (vertical) [...text].forEach((s, i) => ctx.fillText(s, canvas.width / 2, (i + .5) * canvas.height / text.length));
  else ctx.fillText(text, canvas.width / 2, canvas.height / 2);
  const texture = new THREE.CanvasTexture(canvas); texture.colorSpace = THREE.SRGBColorSpace;
  const mat = new THREE.MeshStandardMaterial({ map: texture, transparent: true, alphaTest: .15, roughness: .7, metalness: .1, side: THREE.DoubleSide });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(...size), mat);
  mesh.position.set(...center); mesh.rotation.y = angle;
  mesh.userData = { ...B.group.userData, partId: `${B.group.userData.entityId}-observed-name`, kind: 'building-sign' };
  mesh.name = text; B.group.add(mesh);
}

function scienceWindows(B, parts) {
  const main = parts.get('science-main');
  if (!main) return;
  const observation = observations.observations.find(o => o.id === 'science-north-facade-windows');
  const a = main.polygon[2], b = main.polygon[3], n = normalAt(main.polygon, 2);
  const facadeLayout = scienceLandmarks.scienceFacadeLayout;
  const displayOffsetX = facadeLayout?.ordinaryWindowDisplayOffsetX ?? 0;
  for (const sourceX of observation.columnsCampusX) for (const y of observation.rowCentersY) {
    const x = sourceX + displayOffsetX;
    if (y < 3 && x > -15 && x < 7) continue; // Original entry adjoins this ground storey.
    windowAt(B, a, b, x, y, ...observation.windowSizeEstimate, n);
  }
  const zAt = x => a[1] + (x - a[0]) * (b[1] - a[1]) / (b[0] - a[0]);
  const curtain = scienceLandmarks.scienceFoyerGeometry.mainCurtainWall;
  const left = curtain.centerX - curtain.width / 2, right = curtain.centerX + curtain.width / 2;
  framedPanel(B, [left, zAt(left)], [right, zAt(right)], curtain.bottomY, curtain.topY,
    { normal: n, columns: 7, barsY: [5.15, 7.25, 9.0, 10.7], frameWidth: .075 });
  B.group.userData.scienceFacadeWindowLayout = { ...facadeLayout,
    curtainDisplayRangeX: [left, right], ordinaryWindowSize: observation.windowSizeEstimate,
    rowCentersY: observation.rowCentersY, sourcePixelsUnchanged: true };
  const steppedWindowLayout = [];
  for (const layout of facadeLayout?.steppedWindows ?? []) {
    const part = parts.get(layout.partId);
    if (!part) throw new Error(`Missing continuous science tier: ${layout.partId}`);
    const frontZ = Math.min(...part.polygon.map(point => point[1]));
    const front = part.polygon.filter(point => Math.abs(point[1] - frontZ) < .0001).sort((p, q) => p[0] - q[0]);
    if (front.length !== 2) throw new Error(`Science tier requires one straight front: ${layout.partId}`);
    for (const x of layout.columnCentersX) for (const y of layout.rowCentersY) {
      windowAt(B, front[0], front[1], x, y, ...observation.windowSizeEstimate, [0, -1]);
    }
    steppedWindowLayout.push({ ...layout, frontWallZ: frontZ, windowSize: observation.windowSizeEstimate,
      actualGeneratedPaneCount: layout.columnCentersX.length * layout.rowCentersY.length });
  }
  B.group.userData.scienceSteppedWindowLayout = steppedWindowLayout;
}

function roofSlab(B, footprint, hole, top, thickness, material = 'white') {
  const shape = new THREE.Shape(footprint.map(([x, z]) => new THREE.Vector2(x, -z)));
  if (hole) shape.holes.push(new THREE.Path(hole.map(([x, z]) => new THREE.Vector2(x, -z))));
  const geometry = new THREE.ExtrudeGeometry(shape, { depth: thickness, bevelEnabled: false });
  geometry.rotateX(-Math.PI / 2); geometry.translate(0, top - thickness, 0); B.add(geometry, material);
}

function scienceEntry(B, part) {
  const layout = scienceLandmarks.scienceFoyerGeometry;
  const p = part.polygon, roof = part.height + (part.baseY ?? 0), hole = layout.skylight;
  const roofHole = [[hole.leftX, hole.frontZ], [hole.rightX, hole.frontZ], [hole.rightX, hole.rearZ], [hole.leftX, hole.rearZ]];
  roofSlab(B, p, null, .14, .14, 'floor');
  roofSlab(B, p, roofHole, roof, .22);
  // A genuine rectangular central opening is framed by parallel straight
  // side wings; only the small central front extension has a curved edge.
  const x0 = hole.leftX, x1 = hole.rightX, z0 = hole.frontZ, z1 = hole.rearZ, nx = 4, nz = 8;
  B.box([(x0 + x1) / 2, roof + .065, (z0 + z1) / 2], [x1 - x0, .035, z1 - z0], 'paleGlass');
  for (let i = 0; i <= nx; i++) {
    const x = x0 + (x1 - x0) * i / nx;
    B.member([x, roof + .02, z0], [x, roof + .02, z1], .065, 'frame');
  }
  for (let j = 0; j <= nz; j++) {
    const z = z0 + (z1 - z0) * j / nz;
    B.member([x0, roof + .02, z], [x1, roof + .02, z], .065, 'frame');
  }
  for (let i = 0; i < nx; i++) for (let j = 0; j < nz; j++) {
    const xa = x0 + (x1 - x0) * i / nx, xb = x0 + (x1 - x0) * (i + 1) / nx;
    const za = z0 + (z1 - z0) * j / nz, zb = z0 + (z1 - z0) * (j + 1) / nz;
    const center = [(xa + xb) / 2, roof - .58, (za + zb) / 2];
    for (const q of [[xa, za], [xb, za], [xb, zb], [xa, zb]]) B.member(center, [q[0], roof, q[1]], .055, 'frame');
    if (i < nx - 1) B.member(center, [(xa + xb) / 2 + (x1 - x0) / nx, roof - .58, (za + zb) / 2], .045, 'frame');
    if (j < nz - 1) B.member(center, [(xa + xb) / 2, roof - .58, (za + zb) / 2 + (z1 - z0) / nz], .045, 'frame');
  }
  // Side walls follow the rectangular body, and the two front shoulders are
  // straight white returns. No diagonal side wall is inferred from perspective.
  for (const edge of [...layout.straightSideEdgeIndices, ...layout.straightShoulders.edgeIndices]) {
    const a = p[edge], b = p[(edge + 1) % p.length], n = normalAt(p, edge);
    panel(B, a, b, .14, roof - .22, 'white', [0, 0], .24);
    const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
    const windows = layout.straightSideEdgeIndices.includes(edge) ? 4 : 1;
    for (let i = 1; i <= windows; i++) {
      const t = i / (windows + 1), c = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
      const v = new THREE.Vector2(b[0] - a[0], b[1] - a[1]).normalize();
      const half = Math.min(1.1, length * .3);
      framedPanel(B, [c[0] - v.x * half, c[1] - v.y * half], [c[0] + v.x * half, c[1] + v.y * half], 2.3, 3.45,
        { normal: n, columns: 3, frameWidth: .045 });
    }
  }
  for (const x of [x0 - .38, x1 + .38]) for (const z of [82.1, 87, 92, 97.1]) {
    B.box([x, (roof - .22) / 2, z], [.48, roof - .22, .48], 'stone');
    B.box([x, .2, z], [.56, .4, .56], 'dark');
  }
  const arc = layout.frontArc;
  for (let edge = arc.startIndex; edge < arc.endIndex; edge++) {
    const a = p[edge], b = p[edge + 1], n = normalAt(p, edge);
    panel(B, a, b, 4.48, roof + .03, 'brown', n.map(v => v * .05), .19);
    framedPanel(B, a, b, .2, 4.46, { normal: n, offset: -.28, columns: 1, barsY: [1.3, 2.85, 3.8], frameWidth: .055 });
    const count = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / .25);
    for (let j = 0; j <= count; j++) {
      const t = j / count, x = a[0] + (b[0] - a[0]) * t + n[0] * .22, z = a[1] + (b[1] - a[1]) * t + n[1] * .22;
      B.member([x, .2, z], [x, 1.8, z], .035, 'frame');
    }
    B.member([a[0] + n[0] * .22, 1.8, a[1] + n[1] * .22], [b[0] + n[0] * .22, 1.8, b[1] + n[1] * .22], .07, 'frame');
    if ((edge - arc.startIndex) % 3 === 0) {
      B.member([a[0], roof, a[1]], [a[0], roof + .57, a[1]], .065, 'frame');
      B.sphere([a[0], roof + .7, a[1]], .18, 'white');
    }
  }
  for (const x of layout.frontColumns.x) B.add(new THREE.CylinderGeometry(layout.frontColumns.radius, layout.frontColumns.radius, layout.frontColumns.topY, 16)
    .translate(x, layout.frontColumns.topY / 2, layout.frontColumns.z), 'stone');
  // Individual sign glyphs follow the shallow fascia while keeping the name
  // visibly centred on the same axis as the road, curtain wall and skylight.
  [...'科学馆'].forEach((letter, i) => {
    const x = layout.axisX - (i - 1) * 2.65, q = (x - layout.axisX) / arc.radiusX;
    const z = arc.centerXZ[1] - arc.depthZ * Math.sqrt(1 - q * q) - .18;
    const nx = q / arc.radiusX, nz = -Math.sqrt(1 - q * q) / arc.depthZ;
    label(B, letter, [x, 5.15, z], [1.75, 1.1], Math.atan2(nx, nz));
  });
  B.group.userData.scienceFoyerGeometry = { ...layout, originalSourceUnchanged: true,
    rectangularMainBody: true, shortCentralFrontArc: true, roadAxisX: layout.axisX };
}

function libraryDetails(B, parts) {
  const curved = parts.get('library-curved-entrance');
  if (curved) {
    const p = curved.polygon;
    for (let edge = 1; edge < 4; edge++) {
      const a = p[edge], b = p[edge + 1], n = normalAt(p, edge);
      framedPanel(B, a, b, .85, 9.48, { normal: n, columns: 2, barsY: [2.55, 4.15, 5.75, 7.35], frameWidth: .065 });
    }
    // Lower central entrance extends beneath the white sign half as observed.
    for (const edge of [4]) {
      const a = p[edge], b = p[edge + 1], n = normalAt(p, edge);
      framedPanel(B, a, b, .6, 3.45, { normal: n, columns: 3, barsY: [2.2] });
    }
    const a = p[4], b = p[5], n = normalAt(p, 4), x = (a[0] + b[0]) / 2 + n[0] * .14, z = (a[1] + b[1]) / 2 + n[1] * .14;
    label(B, '图书馆', [x, 6.45, z], [1.1, 3.5], Math.atan2(n[0], n[1]), true);
    for (let i = 1; i < p.length; i++) {
      const q = p[i]; B.member([q[0], 11.78, q[1]], [q[0], 12.2, q[1]], .045, 'frame'); B.sphere([q[0], 12.32, q[1]], .13, 'white');
    }
  }
  const wing = parts.get('library-front-long-wing');
  if (wing) {
    const a = wing.polygon.at(-1), b = wing.polygon[wing.polygon.length - 2];
    // The straight outer wall faces the northern lane, from X58 toward X28.
    for (const x of [35.3, 42.15, 49]) for (const y of [2.0, 5.5, 9]) windowAt(B, a, b, x, y, 5.1, 2.05, [0, -1], 4);
  }
}

function railingSections(path, openings) {
  const cumulative = [0];
  for (let i = 1; i < path.length; i++) cumulative.push(cumulative.at(-1) + Math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]));
  const total = cumulative.at(-1);
  const pointAt = value => {
    let i = 0;
    while (i < path.length - 2 && cumulative[i + 1] < value) i++;
    const t = Math.min(1, Math.max(0, (value - cumulative[i]) / (cumulative[i + 1] - cumulative[i])));
    return [path[i][0] + (path[i + 1][0] - path[i][0]) * t, path[i][1] + (path[i + 1][1] - path[i][1]) * t];
  };
  let intervals = [[0, 1]];
  for (const { fractionRange: [start, end] } of openings) intervals = intervals.flatMap(([a, b]) => end <= a || start >= b ? [[a, b]]
    : [[a, Math.max(a, start)], [Math.min(b, end), b]].filter(([x, y]) => y - x > 1e-7));
  return intervals.map(([start, end]) => {
    const lo = start * total, hi = end * total;
    return [pointAt(lo), ...path.filter((_, i) => cumulative[i] > lo + 1e-7 && cumulative[i] < hi - 1e-7), pointAt(hi)];
  });
}

function teachingRails(B, data) {
  const court = data.courtyards?.[0]?.polygon ?? data.courtyards?.[0];
  if (!court && !data.parts.some(part => part.blueRailPaths?.length)) return;
  const center = court ? court.reduce((sum, p) => [sum[0] + p[0] / court.length, sum[1] + p[1] / court.length], [0, 0]) : [0, 0];
  for (const part of data.parts) {
    if (!/open-gallery|low-gallery|low-wing/.test(part.kind ?? '') && part.blueRailPaths === undefined && part.blueRailEdges === undefined) continue;
    const edges = part.polygon.map((a, i) => {
      const b = part.polygon[(i + 1) % part.polygon.length], mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      return { a, b, length: Math.hypot(b[0] - a[0], b[1] - a[1]), distance: Math.hypot(mid[0] - center[0], mid[1] - center[1]) };
    });
    const longest = Math.max(...edges.map(e => e.length));
    const edge = edges.filter(e => e.length > longest * .8).sort((a, b) => a.distance - b.distance)[0];
    const paths = part.blueRailPaths ?? (part.blueRailEdges === undefined ? [[edge.a, edge.b]]
      : part.blueRailEdges.map(index => [part.polygon[index], part.polygon[(index + 1) % part.polygon.length]]));
    if (!paths.length) continue;
    const floors = part.floors ?? 4, height = part.height;
    // 25/f and 28/b show an accessible terrace over the low front span.
    // High wings end at an opaque white roof fascia; they have no added top rail.
    const observedLowTerrace = ['boxue-low-front-gallery', 'lizhi-low-front-wing'].includes(part.id);
    const railLevels = observedLowTerrace ? floors : floors - 1;
    const levels = part.blueRailLevels ?? Array.from({ length: railLevels }, (_, i) => (part.baseY ?? 0) + height * (i + 1) / floors);
    const lengths = paths.map(path => path.slice(1).reduce((sum, p, i) => sum + Math.hypot(p[0] - path[i][0], p[1] - path[i][1]), 0));
    const openings = part.blueRailOpenings ?? [];
    const renderPathsByLevel = levels.map(level => {
      const activeOpenings = openings.filter(item => !item.levels || item.levels.some(value => Math.abs(value-level)<1e-4));
      const renderPaths = paths.flatMap((path,index)=>railingSections(path,activeOpenings.filter(item=>item.pathIndex===index)));
      const renderLengths = renderPaths.map(path=>path.slice(1).reduce((sum,p,i)=>sum+Math.hypot(p[0]-path[i][0],p[1]-path[i][1]),0));
      return {level,openings:activeOpenings,renderPathsXZ:renderPaths,renderLengths};
    });
    const renderPaths = renderPathsByLevel[0]?.renderPathsXZ??[];
    const renderLengths = renderPathsByLevel[0]?.renderLengths??[];
    (B.group.userData.galleryRailSpans ??= []).push({ partId: part.id, pathsXZ: paths, levels, lengths,
      openings, renderPathsXZ: renderPaths, renderLengths, renderPathsByLevel,
      sourceData: part.reviewedFeatureSource ?? 'src/data/panorama-detail-observations.json' });
    for (const row of renderPathsByLevel) for (const [pathIndex, path] of row.renderPathsXZ.entries()) {
      const y=row.level;
      for (let j = 1; j < path.length; j++) {
        const a = path[j - 1], b = path[j];
        for (const dy of [.1, .56, 1.0]) B.member([a[0], y + dy, a[1]], [b[0], y + dy, b[1]], .045, 'blueFrame');
      }
      const total = row.renderLengths[pathIndex], count = Math.ceil(total / .17);
      for (let k = 0; k <= count; k++) {
        let distance = total * k / count, segment = 0;
        while (segment < path.length - 2) {
          const length = Math.hypot(path[segment + 1][0] - path[segment][0], path[segment + 1][1] - path[segment][1]);
          if (distance <= length) break;
          distance -= length; segment++;
        }
        const a = path[segment], b = path[segment + 1], length = Math.hypot(b[0] - a[0], b[1] - a[1]);
        const t = Math.min(1, distance / length), x = a[0] + (b[0] - a[0]) * t, z = a[1] + (b[1] - a[1]) * t;
        B.member([x, y + .1, z], [x, y + 1.0, z], .026, 'blueFrame');
      }
    }
    if (part.galleryFasciaHeight) for (const y of levels) for (const path of paths) for (let j = 1; j < path.length; j++) {
      const a = path[j - 1], b = path[j], length = Math.hypot(b[0] - a[0], b[1] - a[1]);
      B.box([(a[0] + b[0]) / 2, y - part.galleryFasciaHeight / 2, (a[1] + b[1]) / 2],
        [length, part.galleryFasciaHeight, .13], 'white', -Math.atan2(b[1] - a[1], b[0] - a[0]));
    }
  }
}

/**
 * Add video-positioned details checked against the public CM720 panoramas.
 *
 * input: createStructureCampus() result, its objects array, or building Group.
 * Default attaches each entity's detail Group to its existing object3D. The
 * return value is a controller Group with entityGroups, setDetailsVisible(bool)
 * and restore() methods. Its userData contains serializable evidence/stats.
 * options.attach=false returns an ordinary detached Group for custom assembly;
 * options.replaceScienceEntry=false retains the original solid entry volume.
 * No source JSON, campus position, hidden neighbouring wing or interior route
 * is inferred/modified. The selected entry mesh is removed, never just hidden,
 * so GLB exporters using onlyVisible:false cannot revive its opaque volume.
 */
export function createPanoramaDetails(input, options = {}) {
  const entities = registry(input), controller = new THREE.Group();
  controller.name = 'multi-source-observed-details';
  controller.entityGroups = new Map();
  const replacements = [];
  const evidence = observations.observations.flatMap(o => o.sourceIds);
  for (const [id, data] of entities) {
    if (!['science', 'library', 'boxue', 'lizhi'].includes(id) && !data.elevatedLink) continue;
    const existing = data.node?.getObjectByName(`panorama-details-${id}`);
    if (existing) { controller.entityGroups.set(id, existing); continue; }
    const B = batch(id, `${data.name ?? id} · 多源实景细节`, [...new Set([
      ...observations.observations.filter(o => o.entityId === id || o.entityIds?.includes(id)).flatMap(o => o.sourceIds),
      ...(data.elevatedLink ? data.evidence ?? [] : []),
    ])]);
    const parts = new Map(data.parts.map(p => [p.id, p]));
    if (id === 'science') {
      scienceWindows(B, parts);
      const entry = parts.get('science-entry');
      if (entry && options.replaceScienceEntry !== false) {
        let sourceMesh;
        data.node?.traverse(mesh => { if (mesh.isMesh && mesh.userData.partId === 'science-entry') sourceMesh = mesh; });
        if (sourceMesh || !data.node) {
          scienceEntry(B, entry);
          if (sourceMesh) {
            const sourceNode = new THREE.Group();
            sourceNode.name = 'science-entry-observed-representation-source';
            sourceNode.userData = { ...sourceMesh.userData, partId: 'science-entry',
              representationReplacedBy: 'panorama-details-science',
              representationNoteZh: '原实体几何已移除；同原足迹由实景门厅柱、玻璃、屋顶框架表达。此空节点仅保留原始分段身份及坐标来源。' };
            B.group.add(sourceNode);
            replacements.push({ mesh: sourceMesh, parent: sourceMesh.parent });
            sourceMesh.parent.remove(sourceMesh);
          }
        }
      }
    } else if (id === 'library') libraryDetails(B, parts);
    else {
      teachingRails(B, data);
      const external = data.exteriorConnection;
      if (data.elevatedLink && external?.doorVisual) {
        const door = external.doorVisual, [x, z] = external.centerXZ;
        framedPanel(B, [x, z - door.width / 2], [x, z + door.width / 2],
          data.walkY, data.walkY + door.height,
          { normal: external.outwardNormalXZ, glass: door.material, columns: 2, frameWidth: .065 });
        B.group.userData.exteriorConnection = { ...external,
          geometryPolicy: 'Door face on the intact end wall; no building volume subtraction.' };
      }
    }
    if (id === 'boxue' && localDecisions.decisions.some(decision => decision.id === 'boxue-south-observed-parapet-edge' && decision.accepted)) {
      const data = boxueParapet.proposedThinWall;
      let vertices = data.vertices;
      const regularized = shapePriors.detailOverrides.find(item => item.partId === 'boxue-south-observed-parapet-edge');
      if (regularized) {
        const [a, b] = regularized.facadeXZ, dx = b[0] - a[0], dz = b[1] - a[1], length = Math.hypot(dx, dz);
        const [sourceA, sourceB] = regularized.sourceFacadeXZ ?? regularized.facadeXZ;
        const sourceDx = sourceB[0] - sourceA[0], sourceDz = sourceB[1] - sourceA[1];
        const sourceLengthSquared = sourceDx * sourceDx + sourceDz * sourceDz;
        const normal = [-dz / length, dx / length];
        vertices = data.vertices.map((vertex, i) => {
          const source = data.observedTopEdge[Math.floor(i / 4)];
          const t = ((source[0] - sourceA[0]) * sourceDx + (source[2] - sourceA[1]) * sourceDz) / sourceLengthSquared;
          const offset = (i % 4 < 2 ? -1 : 1) * data.thicknessEstimate / 2;
          return [a[0] + dx * t + normal[0] * offset, vertex[1], a[1] + dz * t + normal[1] * offset];
        });
      }
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices.flat(), 3));
      geometry.setIndex(data.triangles.flat()); geometry.computeVertexNormals();
      const parapet = new THREE.Mesh(geometry, MATERIALS.white);
      parapet.name = 'boxue-south-observed-parapet-edge';
      parapet.castShadow = parapet.receiveShadow = true;
      parapet.userData = { entityId: id, partId: parapet.name, kind: data.kind,
        geometrySource: 'src/data/boxue-parapet-observations.json', evidence: boxueParapet.evidence,
        reliability: '多源原相机三角化正面可见顶边；墙厚与中间线性插值为估计，西端高度不确定',
        reconstructionMethod: 'Source top heights retained; interpreted horizontal position follows the user-requested rectangular facade',
        regularizationSource: regularized ? 'src/data/structure-regularization.json' : undefined,
        sourceTransform: boxueParapet.localToCampus, observedTopEdge: data.observedTopEdge,
        limitationsZh: boxueParapet.limitationsZh };
      B.group.add(parapet);
    }
    const details = B.finish();
    if (options.attach !== false && data.node) { data.node.add(details);  }
    else controller.add(details);
    controller.entityGroups.set(id, details);
  }
  controller.userData = { kind: 'multi-source-observed-details', sourceFile: 'src/data/panorama-detail-observations.json',
    evidence: [...new Set(evidence)], reliability: observations.metricUncertainty,
    replacementPolicy: 'science-entry source mesh removed during detailed view; original data/other meshes preserved',
    replacedPartIds: replacements.map(({ mesh }) => mesh.userData.partId), entityCount: controller.entityGroups.size,
    componentCount: [...controller.entityGroups.values()].reduce((sum, g) => sum + (g.userData.componentCount ?? 0), 0),
    limitations: observations.notImplemented };
  controller.setDetailsVisible = visible => {
    for (const details of controller.entityGroups.values()) details.visible = visible;
    // A visibility change never resurrects the opaque source in GLB exports.
    // Call restore() explicitly to dismantle the detail representation.
  };
  controller.restore = () => {
    for (const details of controller.entityGroups.values()) details.removeFromParent();
    for (const { mesh, parent } of replacements) if (!mesh.parent) parent.add(mesh);
    controller.entityGroups.clear();
  };
  return controller;
}

export const panoramaDetailEvidence = observations;
