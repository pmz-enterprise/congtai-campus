import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from '@playwright/test';

const base = process.argv[2] ?? 'http://localhost:5173';
const out = new URL('../artifacts/road-network-review/browser/', import.meta.url);
await mkdir(out, { recursive: true });
const browser = await chromium.launch({ executablePath: '/opt/microsoft/msedge/msedge', headless: true,
  args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
const report = {}, errors = [];
try {
  const page = await browser.newPage({ viewport: { width: 1600, height: 1100 } });
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(`${base}/structure.html?area=road-network`, { waitUntil: 'networkidle' });
  await page.waitForFunction(() => !!window.__STRUCTURE_VIEWER__);
  report.geometry = await page.evaluate(async () => {
    const THREE = await import('/node_modules/three/build/three.module.js');
    const viewer = window.__STRUCTURE_VIEWER__, model = viewer.model;
    const ray = new THREE.Raycaster(), passageChecks = [], surfaces = [];
    const inside = (p, poly) => {
      let yes = false;
      for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
        const a = poly[i], b = poly[j];
        if ((a[1] > p[1]) !== (b[1] > p[1]) && p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]) yes = !yes;
      }
      return yes;
    };
    model.group.updateMatrixWorld(true);
    model.layers.buildings.traverse(mesh => {
      if (!mesh.isMesh || !mesh.userData.openings?.length) return;
      const part = mesh.userData;
      for (const opening of part.openings) {
        const q = part.polygon.map((_, i) => part.polygon[(i + opening.axisEdgeIndex) % 4]);
        const t = (opening.fractionRange[0] + opening.fractionRange[1]) / 2;
        const a = new THREE.Vector3(q[0][0] + (q[1][0] - q[0][0]) * t, 0, q[0][1] + (q[1][1] - q[0][1]) * t);
        const b = new THREE.Vector3(q[3][0] + (q[2][0] - q[3][0]) * t, 0, q[3][1] + (q[2][1] - q[3][1]) * t);
        const direction = b.clone().sub(a).normalize(), distance = a.distanceTo(b) + 2;
        const countAt = height => {
          const start = a.clone().addScaledVector(direction, -1); start.y = (part.baseY ?? 0) + height;
          ray.set(start, direction); ray.far = distance;
          return ray.intersectObject(mesh, false).length;
        };
        passageChecks.push({ part: part.partId, opening: opening.id, walkingHeightHits: countAt(1.65),
          aboveDoorHits: countAt(opening.clearHeight + .5), clearHeight: opening.clearHeight,
          upperBound: mesh.geometry.boundingBox?.max.y });
      }
    });
    ray.far = 10000;
    for (const feature of model.objects.filter(o => /access\.json$/.test(o.object3D.userData.sourceData ?? '') && o.polygon && ['road', 'walkway', 'plaza'].includes(o.type))) {
      const lo = [Math.min(...feature.polygon.map(p => p[0])), Math.min(...feature.polygon.map(p => p[1]))];
      const hi = [Math.max(...feature.polygon.map(p => p[0])), Math.max(...feature.polygon.map(p => p[1]))];
      let samples = 0, misses = 0;
      for (let x = lo[0] + .35; x < hi[0]; x += 1) for (let z = lo[1] + .35; z < hi[1]; z += 1) {
        if (!inside([x, z], feature.polygon) || feature.holes?.some(hole => inside([x, z], hole))) continue;
        samples++;
        ray.set(new THREE.Vector3(x, 5, z), new THREE.Vector3(0, -1, 0));
        if (!ray.intersectObject(feature.object3D, true).length) misses++;
      }
      surfaces.push({ id: feature.id, samples, missingSurfaceRays: misses });
    }
    ray.set(new THREE.Vector3(-12, .1, 51), new THREE.Vector3(1, 0, 0)); ray.far = 7;
    const westCrossroadCurbHits = ray.intersectObject(model.layers.roads, true).filter(hit => {
      for (let object = hit.object; object && object !== model.layers.roads; object = object.parent) if (object.userData.type === 'curb') return true;
      return false;
    }).length;
    return { passageChecks, surfaces, westCrossroadCurbHits, ids: model.objects.map(o => o.id), area: viewer.getState().area };
  });
  for (const passage of report.geometry.passageChecks) {
    assert.equal(passage.walkingHeightHits, 0, `${passage.opening} must be physically open at walking height`);
    assert(passage.aboveDoorHits > 0, `${passage.opening} must retain the actual upper building volume`);
  }
  assert(report.geometry.passageChecks.length >= 3, 'Both teaching-wing portals and the sports south-of-stand passage must exist');
  for (const surface of report.geometry.surfaces) assert.equal(surface.missingSurfaceRays, 0, `The published road mesh must cover ${surface.id}`);
  assert.equal(report.geometry.westCrossroadCurbHits, 0, 'The Shiben south crossroad must enter the main road through an actual curb opening');
  for (const id of ['north-girls-dorm-crosslane', 'north-boys-dorm-crosslane', 'boxue-east-service-lane', 'sports-lab-east-continuous-access', 'two-halls-north-service-lane', 'boxue-boundary-low']) {
    assert(report.geometry.ids.includes(id), `Missing integrated road/building ${id}`);
  }
  for (const id of ['star-east-short-outlet', 'star-west-short-outlet', 'aerial-coarse-082000-fieldside-lane-sunlit-patch']) assert(!report.geometry.ids.includes(id), `Withdrawn road must not remain in the model: ${id}`);
  await page.screenshot({ path: new URL('campus-road-network.png', out).pathname });
  await page.locator('[data-layer="buildings"]').uncheck();
  await page.screenshot({ path: new URL('roads-without-buildings.png', out).pathname });
  await page.locator('[data-layer="buildings"]').check();
  const mobile = await browser.newPage({ viewport: { width: 390, height: 844 } });
  mobile.on('pageerror', error => errors.push(error.message));
  await mobile.goto(`${base}/structure.html?area=road-network`, { waitUntil: 'networkidle' });
  await mobile.waitForFunction(() => !!window.__STRUCTURE_VIEWER__);
  report.mobile = await mobile.evaluate(() => ({ width: innerWidth, scrollWidth: document.documentElement.scrollWidth }));
  assert(report.mobile.scrollWidth <= report.mobile.width);
  assert.deepEqual(errors, []);
  report.status = 'passed';
} catch (error) {
  report.status = 'failed'; report.failure = error.stack; throw error;
} finally {
  report.errors = errors;
  await writeFile(new URL('report.json', out), JSON.stringify(report, null, 2));
  await browser.close();
}
console.log(JSON.stringify(report, null, 2));
