import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { chromium } from '@playwright/test';

const base = process.argv[2] ?? 'http://localhost:5173';
const out = new URL('../artifacts/detailed-reconstruction/browser-review/', import.meta.url);
await mkdir(out, { recursive: true });
const browser = await chromium.launch({ executablePath: '/opt/microsoft/msedge/msedge', headless: true,
  args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
const report = {}, errors = [];
const latch = () => { let open; const wait = new Promise(resolve => { open = resolve; }); return { wait, open }; };
try {
  const page = await browser.newPage({ viewport: { width: 1500, height: 1000 } });
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(`${base}/detail.html?dataset=boxue`, { waitUntil: 'networkidle' });
  await page.waitForFunction(() => window.__DETAIL_VIEWER__ && !window.__DETAIL_VIEWER__.state.loading, null, { timeout: 120000 });
  const describe = async () => page.evaluate(async () => {
    const THREE = await import('/node_modules/three/build/three.module.js');
    const viewer = window.__DETAIL_VIEWER__;
    let vertices = 0, triangles = 0, finite = true, coloredVertices = 0;
    viewer.root.traverse(object => {
      if (!object.geometry) return;
      const p = object.geometry.getAttribute('position'); vertices += p.count;
      if (object.isMesh) triangles += (object.geometry.index?.count ?? p.count) / 3;
      finite &&= [...p.array].every(Number.isFinite);
      coloredVertices += object.geometry.getAttribute('color')?.count ?? 0;
    });
    const bounds = new THREE.Box3().setFromObject(viewer.root);
    return { state: { ...viewer.state }, vertices, triangles, finite, coloredVertices,
      bounds: { min: bounds.min.toArray(), max: bounds.max.toArray() }, cameraUp: viewer.camera.up.toArray() };
  });
  report.boxue = await describe();
  const manifest = JSON.parse(await readFile(new URL('../public/reconstruction/detailed/boxue/manifest.json', import.meta.url)));
  assert.equal(report.boxue.triangles, manifest.preview.triangles, 'Every triangle in the published observed mesh must be loaded');
  assert.equal(report.boxue.vertices, manifest.preview.vertices);
  assert.equal(report.boxue.coloredVertices, report.boxue.vertices);
  assert(report.boxue.finite);
  const previewTolerance = Math.max(.001, ...manifest.preview.surfaceDistanceChecks.map(check => check.distanceMetres.maximum));
  assert(report.boxue.bounds.min.every((v, i) => v >= manifest.crop.minimum[i] - previewTolerance));
  assert(report.boxue.bounds.max.every((v, i) => v <= manifest.crop.maximum[i] + previewTolerance), 'Campus mesh must retain its original frame within the measured simplification bound');
  await page.screenshot({ path: new URL('boxue-observed.png', out).pathname });
  await page.locator('#detail-context').check();
  await page.waitForFunction(() => !!window.__DETAIL_VIEWER__.context);
  report.structureOverlay = await page.evaluate(() => {
    const result = [];
    window.__DETAIL_VIEWER__.context.traverse(object => { if (object.userData.partId === 'boxue-south-wing' && object.isMesh) result.push(object.userData.height); });
    return result;
  });
  assert.deepEqual(report.structureOverlay, [14.165], 'The comparison must use the locally refined south wing');
  await page.screenshot({ path: new URL('boxue-structure-overlay.png', out).pathname });
  await page.locator('#detail-context').uncheck();
  const contextRequested = latch(), contextReleased = latch();
  await page.route('**/reconstruction/structure/frame.json', async route => {
    contextRequested.open(); await contextReleased.wait; await route.continue();
  });
  await page.locator('#detail-context').check(); await contextRequested.wait;
  await page.locator('#detail-context').uncheck(); contextReleased.open();
  await page.waitForLoadState('networkidle');
  assert.equal(await page.evaluate(() => !!window.__DETAIL_VIEWER__.context), false, 'A late context response must not restore an unchecked layer');
  await page.unroute('**/reconstruction/structure/frame.json');
  report.lateContextResponseDiscarded = true;
  await page.locator('#detail-points').click();
  await page.waitForFunction(() => !window.__DETAIL_VIEWER__.state.loading);
  report.boxuePoints = await describe();
  assert.equal(report.boxuePoints.vertices, manifest.points.publishedVoxelCentroids);
  assert.equal(report.boxuePoints.triangles, 0);
  await page.locator('#detail-dataset').selectOption('garden-b');
  await page.waitForFunction(() => window.__DETAIL_VIEWER__.state.dataset === 'garden-b' && !window.__DETAIL_VIEWER__.state.loading, null, { timeout: 120000 });
  await page.locator('#detail-mesh').click();
  await page.waitForFunction(() => !window.__DETAIL_VIEWER__.state.loading);
  report.garden = await describe();
  const garden = JSON.parse(await readFile(new URL('../public/reconstruction/detailed/garden-b/review.json', import.meta.url)));
  assert.equal(report.garden.triangles, garden.meshTriangles);
  assert(report.garden.finite && report.garden.coloredVertices > 0);
  assert(await page.locator('#detail-context').isDisabled(), 'An unregistered local model must not acquire a campus overlay');
  if (!await page.evaluate(() => !!window.__DETAIL_VIEWER__.catalog.datasets.find(d => d.id === 'garden-b').panoramaPose?.accepted)) {
    assert(await page.locator('#detail-panorama-controls').isHidden(), 'A rejected panorama pose must not appear aligned in 3D');
  }
  await page.screenshot({ path: new URL('garden-b-observed.png', out).pathname });
  if (await page.locator('#detail-source-camera').isVisible()) {
    await page.locator('#detail-source-camera').click();
    await page.screenshot({ path: new URL('garden-b-source-camera.png', out).pathname });
  }
  if (await page.locator('#detail-candidate-control').isVisible()) {
    assert.equal(await page.evaluate(() => !!window.__DETAIL_VIEWER__.candidate), false);
    const candidateRequested = latch(), candidateReleased = latch();
    await page.route('**/canopy-candidate.glb', async route => {
      candidateRequested.open(); await candidateReleased.wait; await route.continue();
    });
    await page.locator('#detail-candidate').check(); await candidateRequested.wait;
    await page.locator('#detail-candidate').uncheck();
    await page.locator('#detail-candidate').check(); candidateReleased.open();
    await page.waitForLoadState('networkidle');
    await page.waitForFunction(() => !!window.__DETAIL_VIEWER__.candidate);
    assert.equal(await page.evaluate(() => window.__DETAIL_VIEWER__.scene.children.filter(object => object.name === 'source-constrained-canopy-candidate').length), 1, 'Rapid candidate toggles must not leave duplicate layers');
    await page.unroute('**/canopy-candidate.glb');
    report.candidateRaceDiscarded = true;
    report.canopyCandidate = await page.evaluate(() => {
      const object = window.__DETAIL_VIEWER__.candidate; let vertices = 0;
      object.traverse(node => { if (node.isMesh) vertices += node.geometry.attributes.position.count; });
      return { vertices, ...object.userData };
    });
    assert(report.canopyCandidate.vertices > 0);
    assert.equal(report.canopyCandidate.measuredScan, false);
    assert.equal(report.canopyCandidate.panoramaPoseAccepted, false);
    await page.screenshot({ path: new URL('garden-b-canopy-candidate.png', out).pathname });
    await page.locator('#detail-candidate').uncheck();
    await page.waitForFunction(() => !window.__DETAIL_VIEWER__.candidate);
    assert.equal(await page.evaluate(() => window.__DETAIL_VIEWER__.scene.children.filter(object => object.name === 'source-constrained-canopy-candidate').length), 0);
  }
  const mobile = await browser.newPage({ viewport: { width: 390, height: 844 } });
  mobile.on('pageerror', error => errors.push(error.message));
  await mobile.goto(`${base}/detail.html?dataset=boxue`, { waitUntil: 'networkidle' });
  await mobile.waitForFunction(() => window.__DETAIL_VIEWER__ && !window.__DETAIL_VIEWER__.state.loading, null, { timeout: 120000 });
  report.mobile = await mobile.evaluate(() => ({ width: innerWidth, scrollWidth: document.documentElement.scrollWidth, canvasHeight: document.querySelector('canvas').getBoundingClientRect().height }));
  assert(report.mobile.scrollWidth <= report.mobile.width && report.mobile.canvasHeight > 400);
  await mobile.screenshot({ path: new URL('mobile.png', out).pathname });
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
