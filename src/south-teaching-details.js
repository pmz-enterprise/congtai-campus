import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import observations from './data/south-teaching-facade-details.json';

const MATERIALS = {
  masonry: new THREE.MeshStandardMaterial({ color: '#8e8980', roughness: .98 }),
  mortar: new THREE.MeshStandardMaterial({ color: '#a49f95', roughness: 1 }),
  glass: new THREE.MeshStandardMaterial({ color: '#344e55', roughness: .42, metalness: .08 }),
  frame: new THREE.MeshStandardMaterial({ color: '#d1d4c9', roughness: .74, metalness: .08 }),
  bars: new THREE.MeshStandardMaterial({ color: '#a3b3b0', roughness: .69, metalness: .15 }),
  stone: new THREE.MeshStandardMaterial({ color: '#b3b4ac', roughness: .9 }),
  lightStone: new THREE.MeshStandardMaterial({ color: '#d3d5cb', roughness: .82 }),
  dark: new THREE.MeshStandardMaterial({ color: '#292e2b', roughness: .88 }),
  door: new THREE.MeshStandardMaterial({ color: '#663d3a', roughness: .79 }),
  gold: new THREE.MeshStandardMaterial({ color: '#ae9862', roughness: .67, metalness: .22 }),
  lamp: new THREE.MeshStandardMaterial({ color: '#dedfd1', roughness: .55 }),
  ivy: new THREE.MeshStandardMaterial({ color: '#47633b', roughness: 1, side: THREE.DoubleSide }),
  ivyLight: new THREE.MeshStandardMaterial({ color: '#627b43', roughness: 1, side: THREE.DoubleSide }),
};

function registry(input) {
  const objects = Array.isArray(input) ? input : input?.objects;
  if (objects) return new Map(objects.filter(o => o.parts?.length).map(o => [o.id, { ...o, node: o.object3D }]));
  const root = input?.isObject3D ? input : input?.group, result = new Map();
  root?.traverse(node => {
    if (!node.isMesh || !node.userData.partId || !node.userData.polygon) return;
    const id = node.userData.entityId;
    if (!result.has(id)) result.set(id, { id, parts: [], node: node.parent });
    result.get(id).parts.push({ ...node.userData, id: node.userData.partId });
  });
  return result;
}

function batch(entityId, sourceIds) {
  const buckets = new Map(), group = new THREE.Group();
  group.name = `south-teaching-details-${entityId}`;
  group.userData = { entityId, kind: 'source-constrained-facade-details',
    sourceData: 'src/data/south-teaching-facade-details.json', evidence: sourceIds,
    sourceTransform: observations.sourceTransform, limitationsZh: observations.limitationsZh };
  function add(geometry, material, component) {
    const source = geometry.index ? geometry.toNonIndexed() : geometry;
    if (source !== geometry) geometry.dispose();
    if (!buckets.has(material)) buckets.set(material, { geometries: [], components: [], vertexCount: 0 });
    const bucket = buckets.get(material);
    bucket.geometries.push(source);
    bucket.components.push({ ...component, vertexStart: bucket.vertexCount, vertexCount: source.attributes.position.count });
    bucket.vertexCount += source.attributes.position.count;
  }
  function box(center, size, material, angle, component) {
    const geometry = new THREE.BoxGeometry(...size);
    geometry.rotateY(angle); geometry.translate(...center);
    add(geometry, material, { ...component, center, size, rotationY: angle });
  }
  function sphere(center, radius, material, component) {
    add(new THREE.SphereGeometry(radius, 8, 6).translate(...center), material, { ...component, center, radius });
  }
  function finish() {
    for (const [material, bucket] of buckets) {
      const geometry = mergeGeometries(bucket.geometries, false);
      bucket.geometries.forEach(g => g.dispose());
      if (!geometry) throw new Error(`Cannot merge ${entityId} facade details`);
      geometry.computeBoundingBox(); geometry.computeBoundingSphere();
      const mesh = new THREE.Mesh(geometry, MATERIALS[material]);
      mesh.name = `${entityId}-facade-${material}`;
      mesh.castShadow = material !== 'ivy' && material !== 'ivyLight'; mesh.receiveShadow = true;
      mesh.userData = { ...group.userData, partId: mesh.name, detailMaterial: material, interpretedDetail: true,
        components: bucket.components };
      group.add(mesh);
    }
    group.userData.componentCount = [...buckets.values()].reduce((sum, b) => sum + b.components.length, 0);
    return group;
  }
  return { group, add, box, sphere, finish };
}

function facadeFrame(part, edgeIndex) {
  const a = part.polygon[edgeIndex], b = part.polygon[(edgeIndex + 1) % part.polygon.length];
  const dx = b[0] - a[0], dz = b[1] - a[1], length = Math.hypot(dx, dz), tangent = [dx / length, dz / length];
  const center = part.polygon.reduce((s, p) => [s[0] + p[0] / part.polygon.length, s[1] + p[1] / part.polygon.length], [0, 0]);
  let n = [-tangent[1], tangent[0]];
  if (n[0] * ((a[0] + b[0]) / 2 - center[0]) + n[1] * ((a[1] + b[1]) / 2 - center[1]) < 0) n = n.map(v => -v);
  return { a, b, tangent, normal: n, length, angle: -Math.atan2(dz, dx),
    at: (t, y, offset = 0) => [a[0] + dx * t + n[0] * offset, y, a[1] + dz * t + n[1] * offset] };
}

function drawFacade(B, facade, part, options) {
  const F = facadeFrame(part, facade.edgeIndex), display = facade.display;
  const top = (part.baseY ?? 0) + part.height;
  const base = { facadeId: facade.id, wallPartId: part.id, sourceIds: facade.sourceIds,
    observationConfidence: facade.confidence, normalXZ: F.normal };
  const component = (role, fields = {}) => ({ ...base, role, ...fields });
  const box = (t, y, size, material, offset, role, fields) => B.box(F.at(t, y, offset), size, material, F.angle, component(role, { t, ...fields }));
  const blocked = [];
  if (display.reservedEntry) {
    const e = display.reservedEntry;
    blocked.push([e.t - (e.width / 2 + .25) / F.length, e.t + (e.width / 2 + .25) / F.length, e.bottomY - .2, e.topY + .2]);
  }
  if (display.masonrySurface) {
    box(.5, (top + .12) / 2, [F.length, top - .12, .018], 'masonry', .014, 'observed-masonry-surface');
    // A small number of continuous courses gives scale without a photograph
    // texture or thousands of individually rendered bricks.
    for (let y = .3; y < top - .12; y += .28) {
      box(.5, y, [F.length, .009, .012], 'mortar', .028, 'masonry-course');
    }
  }
  if (display.cornice !== false) box(.5, top - .11, [F.length + .1, .18, .19], 'stone', .055, 'observed-roof-eave');
  for (const [rowIndex, row] of (display.windowRows ?? []).entries()) {
    for (const bay of row.bays) {
      const t = display.bayFractions[bay], width = row.width ?? display.windowWidth, height = row.height ?? display.windowHeight;
      if (!Number.isFinite(t)) throw new RangeError(`${facade.id}: missing observed window bay ${bay}`);
      const bottom = row.centerY - height / 2, upper = row.centerY + height / 2;
      // Explicit source masks may retain a window row with only visible bays.
      // No inferred hidden row is filled by default.
      blocked.push([t - (width / 2 + .21) / F.length, t + (width / 2 + .21) / F.length, bottom - .21, upper + .21]);
      const record = { windowId: `${facade.id}-r${rowIndex}-b${bay}`, rowIndex, bayIndex: bay,
        visibility: row.inferredBays?.includes(bay) ? 'pattern-completed' : row.visibility ?? 'source-visible',
        inferred: row.inferredBays?.includes(bay) ?? false, estimatedDimensions: true };
      box(t, row.centerY, [width, height, .035], 'glass', .048, 'window-glazing', record);
      const divisions = row.divisions ?? display.divisions ?? 3;
      for (let i = 0; i <= divisions; i++) box(t + (i / divisions - .5) * width / F.length,
        row.centerY, [.048, height + .06, .065], 'frame', .084, 'window-mullion', record);
      for (const y of [bottom, upper, upper - height * .25]) box(t, y, [width + .07, .048, .065], 'frame', .084, 'window-transom', record);
      box(t, bottom - .08, [width + .18, .1, .2], 'stone', .09, 'window-sill', record);
      if (row.securityBars) {
        const count = Math.max(6, Math.round(width / .17));
        for (let i = 0; i <= count; i++) box(t + (i / count - .5) * (width - .06) / F.length,
          row.centerY, [.022, height + .02, .025], 'bars', .145, 'observed-window-security-bar', record);
        for (const y of [bottom + .15, upper - .15]) box(t, y, [width, .025, .025], 'bars', .145, 'observed-window-security-crossbar', record);
      }
    }
  }
  for (const ac of display.airConditioners ?? []) {
    const width = ac.width ?? .78, height = ac.height ?? .55, depth = .32;
    box(ac.t, ac.centerY, [width, height, depth], 'lightStone', .23, 'observed-air-conditioner', { estimatedDimensions: true });
    for (let i = 0; i < 4; i++) box(ac.t + (i - 1.5) * .1 / F.length, ac.centerY,
      [.024, height * .7, .018], 'dark', .401, 'air-conditioner-louvre');
    const outlet = F.at(ac.t + width * .18 / F.length, ac.centerY, .408);
    const disc = new THREE.CylinderGeometry(.18, .18, .015, 14); disc.rotateX(Math.PI / 2); disc.rotateY(F.angle); disc.translate(...outlet);
    B.add(disc, 'frame', component('air-conditioner-fan', { center: outlet, radius: .18 }));
    blocked.push([ac.t - .55 / F.length, ac.t + .55 / F.length, ac.centerY - .4, ac.centerY + .4]);
  }
  for (const door of display.groundDoorCandidates ?? []) {
    const bottom = door.bottomY, upper = bottom + door.height;
    box(door.t, (bottom + upper) / 2, [door.width, door.height, .055], 'door', .061,
      'source-visible-ground-door-position-estimated', { positionEstimated: true, sourceIds: door.sourceIds });
    for (const s of [-1, 0, 1]) box(door.t + s * door.width / 2 / F.length,
      (bottom + upper) / 2, [.055, door.height, .09], 'frame', .11, 'garden-door-frame');
    box(door.t, upper, [door.width, .07, .09], 'frame', .11, 'garden-door-transom');
    box(door.t, upper + .12, [door.canopyWidth, .12, door.canopyDepth], 'stone', .19, 'garden-door-small-canopy');
    blocked.push([door.t - (door.width / 2 + .35) / F.length, door.t + (door.width / 2 + .35) / F.length,
      bottom - .2, upper + .6]);
  }
  if (display.entry) {
    const E = display.entry, t = E.t ?? .5;
    const frameW = E.outerWidth, frameTop = E.topY, threshold = E.thresholdY, pier = .28;
    blocked.push([t - (frameW / 2 + .35) / F.length, t + (frameW / 2 + .35) / F.length, 0, frameTop + .8]);
    box(t, (threshold + E.doorTopY) / 2, [E.doorWidth, E.doorTopY - threshold, .055], 'door', .061, 'observed-main-axis-ground-door', { walkThroughModelled: false });
    for (const s of [-1, 0, 1]) box(t + s * E.doorWidth / 2 / F.length, (threshold + E.doorTopY) / 2,
      [.055, E.doorTopY - threshold, .09], 'frame', .11, 'ground-door-frame');
    box(t, E.doorTopY, [E.doorWidth, .07, .09], 'frame', .11, 'ground-door-transom');
    for (const s of [-1, 1]) {
      box(t + s * (frameW - pier) / 2 / F.length, (threshold + frameTop) / 2,
        [pier, frameTop - threshold, .47], 'lightStone', .18, 'observed-main-axis-entry-pier');
      box(t + s * (frameW - pier) / 2 / F.length, threshold + .28, [.39, .56, .55], 'stone', .18, 'entry-stone-plinth');
    }
    box(t, frameTop, [frameW, .34, .55], 'lightStone', .19, 'observed-main-axis-entry-lintel');
    box(t, threshold / 2, [frameW - .25, threshold, .5], 'stone', .25, 'entry-threshold-landing', { estimatedDimensions: true });
    const n = E.stepCount ?? 3;
    for (let i = 0; i < n; i++) {
      const approachY = E.approachSurfaceY ?? 0;
      const h = threshold - (threshold - approachY) * i / n, depth = E.stepRun ?? .33;
      box(t, h / 2, [frameW - .25, h, depth], 'stone', .5 + depth * (i + .5), 'observed-entry-stair',
        { stepIndex: i, actualStepTopY: h, approachSurfaceY: approachY, estimatedDimensions: true });
    }
    for (const side of [-1, 1]) {
      const lampT = t + side * E.lampSpacing / 2 / F.length;
      box(lampT, 1.65, [.075, 3.3, .075], 'frame', 1.0, 'observed-entry-lamp-pole');
      for (const [u, y] of [[0, 3.85], [-.26, 3.62], [.26, 3.62], [-.45, 3.43], [.45, 3.43]]) {
        const center = F.at(lampT + u / F.length, y, 1.0);
        B.sphere(center, .115, 'lamp', component('observed-entry-lamp-globe', { center, radius: .115, estimatedDimensions: true }));
        box(lampT + u / F.length, y - .15, [.045, .32, .045], 'gold', 1.0, 'entry-lamp-globe-stem');
      }
    }
    if (typeof document !== 'undefined' && options.labels !== false) {
      const canvas = document.createElement('canvas'); canvas.width = 640; canvas.height = 160;
      const ctx = canvas.getContext('2d'); ctx.clearRect(0, 0, 640, 160);
      ctx.fillStyle = '#ad985e'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.font = '125px "Noto Serif CJK SC", "Songti SC", serif'; ctx.fillText(E.label, 320, 80);
      const texture = new THREE.CanvasTexture(canvas); texture.colorSpace = THREE.SRGBColorSpace;
      const material = new THREE.MeshStandardMaterial({ map: texture, transparent: true, alphaTest: .15, roughness: .72, metalness: .15, side: THREE.DoubleSide });
      const label = new THREE.Mesh(new THREE.PlaneGeometry(E.labelWidth ?? 3.6, .9), material);
      label.position.fromArray(F.at(t, frameTop + .65, .13));
      // A plane's local +Z faces the actual exterior; no glyph mirror/negative scale.
      label.rotation.y = Math.atan2(F.normal[0], F.normal[1]);
      label.name = E.label; label.userData = { ...B.group.userData, ...component('source-readable-building-name'), partId: `${facade.id}-name` };
      B.group.add(label);
    }
  }
  if (display.ivy && options.ivy !== false) {
    const strips = display.ivy.strips, density = display.ivy.density ?? .62;
    const random = index => { const x = Math.sin(index * 12.9898 + facade.seed) * 43758.5453; return x - Math.floor(x); };
    const patch = (t, y, size, role, id) => {
      const center = F.at(t, y, .115 + random(id + 37) * .04);
      const coords = [[0, -.6], [-.63, -.05], [-.38, .53], [0, .36], [.38, .53], [.63, -.05]];
      const p = coords.map(([u,v]) => [center[0] + F.tangent[0] * u * size, center[1] + v * size, center[2] + F.tangent[1] * u * size]);
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.Float32BufferAttribute(p.flat(), 3));
      geometry.setIndex([0,1,2,0,2,3,0,3,4,0,4,5]); geometry.computeVertexNormals();
      geometry.setAttribute('uv', new THREE.Float32BufferAttribute(coords.flatMap(([u,v]) => [u+.63,v+.6]), 2));
      B.add(geometry, random(id+16)>.45?'ivy':'ivyLight', component(role, { center, t, leafSize: size,
        placementPolicy: 'estimated-cluster-in-source-patch-with-window-door-ac-exclusion' }));
    };
    let index = 0;
    for (const [lo, hi, bottom, upper] of strips) {
      const clustered = display.ivy.continuousClusters === true;
      const spacing = clustered ? .25 : .4;
      const rows = Math.ceil((upper - bottom) / spacing), cols = Math.ceil((hi - lo) * F.length / spacing);
      for (let row = 0; row < rows; row++) for (let col = 0; col < cols; col++) {
        const id = ++index;
        const t = lo + (col + .5 + (random(id + 91) - .5) * 1.5) / cols * (hi - lo);
        const y = bottom + (row + .5 + (random(id + 41) - .5) * 1.5) / rows * (upper - bottom);
        // Broad low-frequency variation gives connected leafy areas with bare
        // gaps; each larger primitive represents a cluster, not one huge leaf.
        const u = t * F.length;
        const signal = Math.sin(u * .87 + facade.seed * .07) * Math.cos(y * .69)
          + .5 * Math.sin(u * 1.71 - y * 1.13 + facade.seed * .04);
        const chance = clustered ? Math.max(.17, Math.min(.99, density + signal * .24)) : density;
        if (random(id) > chance) continue;
        const size = clustered ? .47 + .18 * random(id + 103) : .17 + .11 * random(id + 103);
        const half = size * .65;
        if (t - half / F.length < lo || t + half / F.length > hi || y - half < bottom || y + half > upper) continue;
        if (blocked.some(([u,v,b,h]) => t + half / F.length >= u && t - half / F.length <= v && y + half >= b && y - half <= h)) continue;
        patch(t, y, size, clustered ? 'source-supported-ivy-cluster' : 'source-supported-ivy-leaf', id);
      }
    }
  }
}

/** Add source-visible Shiben/Chaoyue facades to existing canonical buildings.
 * Parts and routes are never altered. By default each detail group attaches to
 * its own entity; options.attach=false returns a detached controller Group.
 */
export function createSouthTeachingDetails(input, options = {}) {
  const entities = registry(input), controller = new THREE.Group();
  controller.name = 'south-teaching-facade-details'; controller.entityGroups = new Map();
  for (const id of ['shiben', 'chaoyue']) {
    const entity = entities.get(id); if (!entity) continue;
    const old = entity.node?.getObjectByName(`south-teaching-details-${id}`);
    if (old) { controller.entityGroups.set(id, old); continue; }
    const facades = observations.facades.filter(f => f.entityId === id && f.renderByDefault !== false);
    const B = batch(id, [...new Set(facades.flatMap(f => f.sourceIds))]);
    for (const facade of facades) {
      const part = entity.parts.find(p => p.id === facade.partId);
      if (part) drawFacade(B, facade, part, options);
    }
    const group = B.finish();
    if (options.attach !== false && entity.node) entity.node.add(group); else controller.add(group);
    controller.entityGroups.set(id, group);
  }
  controller.userData = { kind: 'source-constrained-south-teaching-details',
    sourceData: 'src/data/south-teaching-facade-details.json', sourceTransform: observations.sourceTransform,
    entityCount: controller.entityGroups.size, limitationsZh: observations.limitationsZh,
    componentCount: [...controller.entityGroups.values()].reduce((sum, g) => sum + (g.userData.componentCount ?? 0), 0) };
  controller.setDetailsVisible = visible => { for (const group of controller.entityGroups.values()) group.visible = visible; };
  controller.restore = () => { for (const group of controller.entityGroups.values()) group.removeFromParent(); controller.entityGroups.clear(); };
  return controller;
}

export const southTeachingDetailEvidence = observations;
