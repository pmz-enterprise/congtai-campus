import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { chromium } from '@playwright/test';

// Reuses an existing server. No source, geometry, export, or old acceptance
// artifact is changed; only camera framing and this audit's output are written.
const base = (process.argv[2] ?? 'http://127.0.0.1:5173').replace(/\/$/, '');
const output = new URL('../artifacts/gallery-length-review/browser/', import.meta.url);
const lizhiFile = new URL('../reference/spatial-layout/gallery-length-review/lizhi-review.json', import.meta.url);
const boxueFile = new URL('../reference/spatial-layout/gallery-length-review/boxue-review.json', import.meta.url);
const [lizhiBytes, boxueBytes] = await Promise.all([readFile(lizhiFile), readFile(boxueFile)]);
const lizhi = JSON.parse(lizhiBytes);
const boxue = JSON.parse(boxueBytes);
const corners = [
  ...boxue.floorAdditions.filter(part => ['boxue-nw-gallery-corner', 'boxue-sw-gallery-corner'].includes(part.id)).map(part => ({ entityId: 'boxue', id: part.id, levels: part.levels })),
  ...lizhi.recommendedAddedParts.map(part => ({ entityId: 'lizhi', id: part.id, levels: part.levels })),
];
assert.equal(corners.length, 5, 'The audit must cover exactly the agreed five gallery corner/end plates');
await mkdir(output, { recursive: true });
const report = {
  generatedAt: new Date().toISOString(), base, status: 'running',
  sourceReviews: { lizhiSha256: createHash('sha256').update(lizhiBytes).digest('hex'), boxueSha256: createHash('sha256').update(boxueBytes).digest('hex') },
  scope: 'Five gallery plates, unblocked walking junctions, open Lizhi low span, both long rails, and open courtyard centres. No GLB export.',
  checks: [], consoleErrors: [], pageErrors: [], screenshots: [],
};
const check = (name, passed, detail) => report.checks.push({ name, passed: !!passed, detail });
let browser;
let failure;
try {
  browser = await chromium.launch({
    executablePath: process.env.BROWSER_EXECUTABLE ?? '/opt/microsoft/msedge/msedge', headless: true,
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  });
  const page = await browser.newPage({ viewport: { width: 1500, height: 1040 }, deviceScaleFactor: 1 });
  page.on('pageerror', error => report.pageErrors.push(error.message));
  page.on('console', message => { if (message.type() === 'error') report.consoleErrors.push(message.text()); });
  await page.goto(`${base}/structure.html`, { waitUntil: 'networkidle', timeout: 60000 });
  await page.waitForFunction(() => !!window.__STRUCTURE_VIEWER__, null, { timeout: 30000 });
  await page.locator('#structure-loading').waitFor({ state: 'hidden' });
  check('Real structure canvas visible', await page.locator('#structure-viewport canvas').isVisible());

  report.geometry = await page.evaluate(async ({ expectedCorners }) => {
    const THREE = await import('/node_modules/three/build/three.module.js');
    const { model } = window.__STRUCTURE_VIEWER__;
    model.group.updateMatrixWorld(true);
    const inverse = model.group.matrixWorld.clone().invert();
    const toWorld = ([x, y, z]) => new THREE.Vector3(x, y, z).applyMatrix4(model.group.matrixWorld);
    const down = new THREE.Vector3(0, -1, 0).transformDirection(model.group.matrixWorld);
    const centroid = polygon => polygon.reduce((sum, point) => [sum[0] + point[0] / polygon.length, sum[1] + point[1] / polygon.length], [0, 0]);
    const pointSegmentDistance = (p, a, b) => {
      const dx = b[0] - a[0], dz = b[1] - a[1];
      const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dz) / (dx * dx + dz * dz)));
      return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dz);
    };
    const boundaryDistance = (point, polygon) => Math.min(...polygon.map((a, i) => pointSegmentDistance(point, a, polygon[(i + 1) % polygon.length])));
    const inOrOnPolygon = (point, polygon) => {
      if (boundaryDistance(point, polygon) < .03) return true;
      let inside = false;
      for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
        const a = polygon[i], b = polygon[j];
        if ((a[1] > point[1]) !== (b[1] > point[1]) && point[0] < (b[0] - a[0]) * (point[1] - a[1]) / (b[1] - a[1]) + a[0]) inside = !inside;
      }
      return inside;
    };
    const entities = new Map(['boxue', 'lizhi'].map(id => [id, model.objects.find(object => object.id === id)]));
    const partMeshes = entry => {
      const map = new Map();
      entry?.object3D.traverse(mesh => {
        if (!mesh.isMesh || !mesh.userData.partId) return;
        if (!map.has(mesh.userData.partId)) map.set(mesh.userData.partId, []);
        map.get(mesh.userData.partId).push(mesh);
      });
      return map;
    };
    const maps = new Map([...entities].map(([id, entry]) => [id, partMeshes(entry)]));
    const blueMeshes = new Map([...entities].map(([id, entry]) => {
      const meshes = [];
      entry?.object3D.traverse(mesh => { if (mesh.isMesh && mesh.userData.detailMaterial === 'blueFrame') meshes.push(mesh); });
      return [id, meshes];
    }));
    const castSegment = (a, b, meshes) => {
      const origin = toWorld(a), finish = toWorld(b), distance = origin.distanceTo(finish);
      const ray = new THREE.Raycaster(origin, finish.sub(origin).normalize(), .005, Math.max(.005, distance - .005));
      return ray.intersectObjects(meshes, false).map(hit => ({ partId: hit.object.userData.partId, distance: hit.distance, point: hit.point.clone().applyMatrix4(inverse).toArray() }));
    };
    const cornerResults = [];
    for (const expected of expectedCorners) {
      const entry = entities.get(expected.entityId);
      const part = entry?.parts?.find(item => item.id === expected.id);
      const meshes = maps.get(expected.entityId)?.get(expected.id) ?? [];
      if (!part || !meshes.length) { cornerResults.push({ ...expected, present: false, floorSamples: [], walkingJunctions: [] }); continue; }
      const center = centroid(part.polygon);
      const samples = [center, ...part.polygon.map(p => [center[0] + (p[0] - center[0]) * .4, center[1] + (p[1] - center[1]) * .4])];
      const floorSamples = [];
      for (const level of expected.levels) for (const [index, [x, z]] of samples.entries()) {
        const origin = toWorld([x, (part.baseY ?? 0) + level + .45, z]);
        const ray = new THREE.Raycaster(origin, down, .005, .9);
        const hit = ray.intersectObjects(meshes, false)[0];
        const point = hit?.point.clone().applyMatrix4(inverse);
        const normal = hit?.face?.normal.clone().applyNormalMatrix(new THREE.Matrix3().getNormalMatrix(hit.object.matrixWorld));
        const up = down.clone().negate();
        floorSamples.push({ level, index, x, z, hit: !!hit, hitY: point?.y ?? null,
          deviation: point ? point.y - ((part.baseY ?? 0) + level) : null, topNormalDotUp: normal?.dot(up) ?? null });
      }
      // Probe the middle of each true shared edge, including a short distance
      // inside the adjoining gallery. Legitimate courtyard-edge rails lie at
      // the edge endpoints and must not block these mid-width walking routes.
      const neighbours = (entry.parts ?? []).filter(other => other.id !== part.id && (/open-gallery/.test(other.kind ?? '') || /low-front/.test(other.id)));
      const sharedEdges = [];
      for (const [index, a] of part.polygon.entries()) {
        const b = part.polygon[(index + 1) % part.polygon.length], mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
        for (const neighbour of neighbours) {
          if (boundaryDistance(a, neighbour.polygon) < .015 && boundaryDistance(b, neighbour.polygon) < .015 && boundaryDistance(mid, neighbour.polygon) < .015) {
            const dx = mid[0] - center[0], dz = mid[1] - center[1], length = Math.hypot(dx, dz);
            sharedEdges.push({ index, neighbourId: neighbour.id, point: mid, outside: [mid[0] + dx / length * .35, mid[1] + dz / length * .35] });
          }
        }
      }
      const walkingJunctions = [];
      const accessibleLowTerrace = /low-span-end-connection/.test(part.id);
      for (const level of expected.levels.filter(level => level > 0 && (level < part.height - .2 || accessibleLowTerrace))) {
        for (const edge of sharedEdges) {
          const y = (part.baseY ?? 0) + level + .56;
          const a = [center[0], y, center[1]], b = [edge.outside[0], y, edge.outside[1]];
          walkingJunctions.push({ level, neighbourId: edge.neighbourId, edge: edge.index, from: a, to: b,
            blueHits: castSegment(a, b, blueMeshes.get(expected.entityId)) });
        }
      }
      cornerResults.push({ id: expected.id, entityId: expected.entityId, present: true, height: part.height,
        actualLevels: part.levels ?? null, floorSamples, sharedEdges, walkingJunctions });
    }

    const entry = entities.get('lizhi');
    const low = entry?.parts?.find(part => part.id === 'lizhi-low-front-wing');
    const lowMeshes = maps.get('lizhi').get('lizhi-low-front-wing') ?? [];
    const lowProbe = { present: !!low && !!lowMeshes.length, height: low?.height, kind: low?.kind, structure: low?.structure, samples: [], componentKinds: [] };
    if (low) {
      lowProbe.componentKinds = [...new Set(lowMeshes.flatMap(mesh => (mesh.userData.components ?? []).map(component => component.kind)))];
      const p = low.polygon;
      const edges = p.map((a, i) => ({ a, b: p[(i + 1) % p.length], length: Math.hypot(p[(i + 1) % p.length][0] - a[0], p[(i + 1) % p.length][1] - a[1]) })).sort((a, b) => b.length - a.length);
      const edge = edges[0], along = [(edge.b[0] - edge.a[0]) / edge.length, (edge.b[1] - edge.a[1]) / edge.length], normal = [-along[1], along[0]];
      const us = p.map(q => q[0] * along[0] + q[1] * along[1]), vs = p.map(q => q[0] * normal[0] + q[1] * normal[1]);
      const u0 = Math.min(...us), u1 = Math.max(...us), v0 = Math.min(...vs), v1 = Math.max(...vs);
      // A run of actual horizontal rays distinguishes a room-sized sealed
      // wall from the occasional legitimate column. No mock or material
      // transparency shortcut can satisfy this actual mesh ray test.
      for (let i = 0; i < 29; i++) {
        const t = .08 + .84 * i / 28, u = u0 + t * (u1 - u0);
        const a = [along[0] * u + normal[0] * (v0 - .3), 4.8, along[1] * u + normal[1] * (v0 - .3)];
        const b = [along[0] * u + normal[0] * (v1 + .3), 4.8, along[1] * u + normal[1] * (v1 + .3)];
        lowProbe.samples.push({ t, clear: castSegment(a, b, lowMeshes).length === 0 });
      }
      lowProbe.clearFraction = lowProbe.samples.filter(sample => sample.clear).length / lowProbe.samples.length;
    }

    const railResults = [];
    for (const [entityId, partId] of [['boxue', 'boxue-low-front-gallery'], ['lizhi', 'lizhi-low-front-wing']]) {
      const detailGroup = model.detailController?.entityGroups?.get(entityId);
      const rows = detailGroup?.userData.galleryRailSpans ?? [];
      const span = rows.find(row => row.partId === partId);
      const row = { entityId, partId, present: !!span, span: span ?? null, topBarSamples: [] };
      if (span) {
        row.computedLengths = span.pathsXZ.map(path => path.slice(1).reduce((sum, p, i) => sum + Math.hypot(p[0] - path[i][0], p[1] - path[i][1]), 0));
        const mids = span.pathsXZ.map(path => [(path[0][0] + path.at(-1)[0]) / 2, (path[0][1] + path.at(-1)[1]) / 2]);
        row.midpointSeparation = mids.length >= 2 ? Math.hypot(mids[0][0] - mids[1][0], mids[0][1] - mids[1][1]) : 0;
        for (const [pathIndex, path] of span.pathsXZ.entries()) for (const level of span.levels) for (const t of [.12, .5, .88]) {
          // These agreed low-span paths are straight, separate inner/outer
          // long rails; sample their real top bars in the merged blue mesh.
          const a = path[0], b = path.at(-1), x = a[0] + (b[0] - a[0]) * t, z = a[1] + (b[1] - a[1]) * t;
          const origin = toWorld([x, level + 1.25, z]);
          const ray = new THREE.Raycaster(origin, down, .005, .5);
          const hits = ray.intersectObjects(blueMeshes.get(entityId), false);
          const opening = (entities.get(entityId).parts ?? []).find(part => {
            if (part.id === partId || (!/open-gallery/.test(part.kind ?? '') && !expectedCorners.some(corner => corner.id === part.id))) return false;
            const floors = part.levels ?? Array.from({ length: (part.floors ?? 4) + 1 }, (_, i) => part.height * i / (part.floors ?? 4));
            // The independently estimated Boxue low terrace and high-wing
            // slabs differ by up to 0.264m; that small step must not justify
            // a waist-high bar across the shared walking footprint.
            return floors.some(floor => Math.abs((part.baseY ?? 0) + floor - level) < .3) && inOrOnPolygon([x, z], part.polygon);
          });
          row.topBarSamples.push({ pathIndex, level, t, expectedPresent: !opening, openingCornerId: opening?.id ?? null,
            hit: hits.length > 0, hitY: hits[0]?.point.clone().applyMatrix4(inverse).y ?? null });
        }
      }
      railResults.push(row);
    }

    const courtyardResults = [];
    for (const [id, building] of entities) {
      const polygon = building.courtyards?.[0]?.polygon ?? building.courtyards?.[0];
      const row = { id, present: !!polygon, samples: [] };
      if (polygon?.length === 4) {
        const box = new THREE.Box3().setFromObject(building.object3D);
        for (const u of [.35, .5, .65]) for (const v of [.35, .5, .65]) {
          const q = [0, 1].map(axis => (1 - u) * (1 - v) * polygon[0][axis] + u * (1 - v) * polygon[1][axis] + u * v * polygon[2][axis] + (1 - u) * v * polygon[3][axis]);
          const ray = new THREE.Raycaster(toWorld([q[0], box.max.y + 10, q[1]]), down, .01, box.max.y + 11);
          const hits = ray.intersectObject(building.object3D, true).filter(hit => hit.object.isMesh && hit.point.clone().applyMatrix4(inverse).y > .3);
          row.samples.push({ u, v, pointXZ: q, buildingHits: hits.map(hit => ({ partId: hit.object.userData.partId, y: hit.point.clone().applyMatrix4(inverse).y })) });
        }
      }
      courtyardResults.push(row);
    }
    return { corners: cornerResults, lowSpan: lowProbe, rails: railResults, courtyards: courtyardResults };
  }, { expectedCorners: corners });

  for (const corner of report.geometry.corners) {
    check(`${corner.id}: actual mesh present`, corner.present);
    check(`${corner.id}: floor at every required layer`, corner.floorSamples.length > 0 && corner.floorSamples.every(sample => sample.hit && Math.abs(sample.deviation) <= .24 && sample.topNormalDotUp > .8), corner.floorSamples.filter(sample => !sample.hit || Math.abs(sample.deviation) > .24 || sample.topNormalDotUp <= .8));
    check(`${corner.id}: at least two open-gallery walking interfaces`, (corner.sharedEdges?.length ?? 0) >= 2, corner.sharedEdges);
    check(`${corner.id}: middle-floor turns not fenced by blue bars`, corner.walkingJunctions.length > 0 && corner.walkingJunctions.every(probe => probe.blueHits.length === 0), corner.walkingJunctions.filter(probe => probe.blueHits.length));
  }
  const low = report.geometry.lowSpan;
  check('Lizhi low span retains height 7.084 m', low.present && Math.abs(low.height - 7.084) < .001, low.height);
  check('Lizhi second storey has no enclosed-upper-storeys geometry', low.structure === 'open' && !low.componentKinds.includes('enclosed-upper-storeys'), low.componentKinds);
  check('Lizhi low-span column bays transmit horizontal rays at Y4.8', low.clearFraction >= .7, { clearFraction: low.clearFraction, samples: low.samples });
  for (const rails of report.geometry.rails) {
    const expectedLength = rails.entityId === 'boxue' ? 26.89 : 24.71;
    check(`${rails.entityId}: two separate full-length low-span rail paths`, rails.present && rails.span.pathsXZ.length === 2 && rails.midpointSeparation > 2, rails.span);
    check(`${rails.entityId}: inner and outer paths preserve original span`, rails.computedLengths?.length === 2 && rails.computedLengths.every(length => Math.abs(length - expectedLength) < .12) && rails.span.lengths.every((length, i) => Math.abs(length - rails.computedLengths[i]) < .001), rails.computedLengths);
    check(`${rails.entityId}: real long-side blue bars retained with walking openings`, rails.topBarSamples.length >= 12 && rails.topBarSamples.every(sample => sample.hit === sample.expectedPresent), rails.topBarSamples.filter(sample => sample.hit !== sample.expectedPresent));
  }
  for (const court of report.geometry.courtyards) check(`${court.id}: central courtyard remains open`, court.present && court.samples.length === 9 && court.samples.every(sample => sample.buildingHits.length === 0), court.samples.filter(sample => sample.buildingHits.length));

  for (const entityId of ['boxue', 'lizhi']) {
    report[`${entityId}Camera`] = await page.evaluate(async id => {
      const THREE = await import('/node_modules/three/build/three.module.js');
      window.__STRUCTURE_VIEWER__.setView('top');
      const { model, camera, controls, renderer, scene } = window.__STRUCTURE_VIEWER__;
      const entry = model.objects.find(object => object.id === id);
      const bounds = new THREE.Box3().setFromObject(entry.object3D), size = bounds.getSize(new THREE.Vector3()), center = bounds.getCenter(new THREE.Vector3());
      controls.enableDamping = false; controls.autoRotate = false;
      const distance = Math.max(size.z, size.x / camera.aspect) / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2))) * 1.22;
      controls.target.copy(center); camera.up.set(0, 1, 0);
      camera.position.set(center.x, bounds.max.y + distance, center.z + .01); camera.lookAt(center); controls.update(); camera.updateProjectionMatrix();
      renderer.render(scene, camera);
      const origin = center.clone().project(camera), north = center.clone().add(new THREE.Vector3(0, 0, -5)).project(camera), east = center.clone().add(new THREE.Vector3(5, 0, 0)).project(camera);
      return { min: bounds.min.toArray(), max: bounds.max.toArray(), position: camera.position.toArray(), target: controls.target.toArray(), northScreenY: north.y - origin.y, eastScreenX: east.x - origin.x };
    }, entityId);
    await page.waitForTimeout(200);
    const path = new URL(`${entityId}-plan.png`, output).pathname;
    await page.locator('#structure-viewport').screenshot({ path });
    report.screenshots.push(path);
    check(`${entityId}: close plan has north up and east right`, report[`${entityId}Camera`].northScreenY > 0 && report[`${entityId}Camera`].eastScreenX > 0, report[`${entityId}Camera`]);
  }
  check('No page errors', report.pageErrors.length === 0, report.pageErrors);
  check('No browser console errors', report.consoleErrors.length === 0, report.consoleErrors);
  report.passed = report.checks.every(row => row.passed);
  report.status = report.passed ? 'passed' : 'failed';
  if (!report.passed) throw new Error(report.checks.filter(row => !row.passed).map(row => row.name).join('\n'));
} catch (error) {
  failure = error;
  report.status = 'failed'; report.passed = false; report.failure = error.stack ?? String(error);
} finally {
  await browser?.close();
  await writeFile(new URL('report.json', output), `${JSON.stringify(report, null, 2)}\n`);
}
console.log(JSON.stringify({ status: report.status, checks: report.checks.length, failed: report.checks.filter(row => !row.passed).map(row => row.name), report: new URL('report.json', output).pathname }, null, 2));
if (failure) throw failure;
