import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { chromium } from '@playwright/test';

const base = process.argv[2] ?? 'http://localhost:5173';
const output = new URL('../artifacts/structure-review/', import.meta.url);
await mkdir(output, { recursive: true });
const browser = await chromium.launch({
  executablePath: '/opt/microsoft/msedge/msedge',
  headless: true,
  args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
});
const errors = [];
const report = {};
try {
  const page = await browser.newPage({ viewport: { width: 1500, height: 1000 }, deviceScaleFactor: 1 });
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
  await page.goto(`${base}/structure.html`, { waitUntil: 'networkidle' });
  await page.waitForFunction(() => !!window.__STRUCTURE_VIEWER__);
  await page.evaluate(() => window.__STRUCTURE_VIEWER__.evidenceReady);
  await page.locator('#structure-loading').waitFor({ state: 'hidden' });
  assert(await page.locator('#structure-viewport canvas').isVisible());
  report.geometry = await page.evaluate(async () => {
    const THREE = await import('/node_modules/three/build/three.module.js');
    const { model } = window.__STRUCTURE_VIEWER__;
    let meshes = 0, vertices = 0, finite = true;
    model.group.traverse(object => {
      if (!object.isMesh) return;
      meshes++;
      const p = object.geometry.getAttribute('position');
      vertices += p.count;
      for (let i = 0; i < p.array.length; i++) if (!Number.isFinite(p.array[i])) finite = false;
    });
    model.group.updateMatrixWorld(true);
    const courtyardCenters = ['lizhi', 'boxue'].map(id => {
      const entry = model.objects.find(object => object.id === id);
      if (!entry) return { id, present: false };
      const box = new THREE.Box3().setFromObject(entry.object3D);
      const center = box.getCenter(new THREE.Vector3());
      const ray = new THREE.Raycaster(new THREE.Vector3(center.x, box.max.y + 20, center.z), new THREE.Vector3(0, -1, 0));
      return { id, present: true, buildingHits: ray.intersectObject(entry.object3D, true).length };
    });
    const twoBuildingPartIds = model.objects.filter(object => ['library', 'science'].includes(object.id)).flatMap(object => (object.parts ?? []).map(part => part.id));
    return { objects: model.objects.length, meshes, vertices, finite, min: model.bounds.min.toArray(), max: model.bounds.max.toArray(), ids: model.objects.map(o => o.id), twoBuildingPartIds, courtyardCenters, initialEvidenceVisible: model.layers.evidence.visible, sportsObjects: model.layers.sports.children.map(object => object.name) };
  });
  assert(report.geometry.finite && report.geometry.meshes > 0 && report.geometry.objects > 2);
  assert.equal(report.geometry.initialEvidenceVisible, false, 'Uncertain road patches must not appear as default white-model surfaces');
  assert(report.geometry.courtyardCenters.filter(court => court.present).every(court => court.buildingHits === 0), 'Open courtyard centers must not be capped by building geometry');
  report.panoramaIntegration = await page.evaluate(async () => {
    const THREE = await import('/node_modules/three/build/three.module.js');
    const { model } = window.__STRUCTURE_VIEWER__;
    const science = model.objects.find(object => object.id === 'science').object3D;
    const entryNodes = [];
    science.traverse(node => { if (node.userData.partId === 'science-entry') entryNodes.push({ mesh: !!node.isMesh, source: !!node.userData.representationReplacedBy }); });
    const hole = model.detailController.entityGroups.get('science').userData.scienceFoyerGeometry.skylight;
    const ceilingProbes = [];
    for (const u of [.17, .39, .63, .84]) for (const v of [.19, .37, .61, .83]) {
      const x = hole.leftX + (hole.rightX - hole.leftX) * u;
      const z = hole.frontZ + (hole.rearZ - hole.frontZ) * v;
      const up = new THREE.Raycaster(new THREE.Vector3(x, 2.2, z), new THREE.Vector3(0, 1, 0), 0, 20);
      const hit = up.intersectObject(science, true).find(item => item.object.isMesh);
      ceilingProbes.push({ x, z, material: hit?.object.userData.detailMaterial,
        transparent: hit?.object.material.transparent, y: hit?.point.y });
    }
    const ceiling = ceilingProbes.find(hit => hit.material === 'paleGlass' && hit.transparent);
    const railBounds = ['boxue', 'lizhi'].map(id => {
      const entity = model.objects.find(object => object.id === id);
      const details = model.detailController.entityGroups.get(id);
      const railBox = new THREE.Box3();
      details.traverse(object => { if (object.isMesh && object.userData.detailMaterial === 'blueFrame') railBox.union(new THREE.Box3().setFromObject(object)); });
      const maxRailY = railBox.max.y;
      const maxRoofY = Math.max(...entity.parts.map(part => (part.baseY ?? 0) + part.height));
      return { id, maxRailY, maxRoofY };
    });
    return { detailEntities: [...model.detailController.entityGroups.keys()], entryNodes,
      ceiling: ceiling ?? null, ceilingProbes,
      railBounds, sourceCards: Object.keys(model.metadata.evidenceFrames).filter(key => key.startsWith('pano:')).length,
      positionedStations: model.objects.filter(object => object.type === 'panorama-station').length };
  });
  assert.equal(report.panoramaIntegration.sourceCards, 28);
  assert.equal(report.panoramaIntegration.positionedStations, 1);
  assert.equal(report.panoramaIntegration.entryNodes.length, 1);
  assert(report.panoramaIntegration.entryNodes.every(node => !node.mesh && node.source), 'The original opaque entry must not survive its replacement');
  assert(report.panoramaIntegration.ceiling?.transparent && report.panoramaIntegration.ceiling.material === 'paleGlass', 'Looking up inside the atrium must reach its glazing instead of a solid roof');
  assert(report.panoramaIntegration.ceilingProbes.filter(hit => hit.material === 'paleGlass' && hit.transparent).length >= 8,
    'At least half of distributed skylight probes must reach real transparent glazing');
  assert(report.panoramaIntegration.ceilingProbes.every(hit => ['frame', 'paleGlass'].includes(hit.material)),
    'Skylight probes may hit its trusses or glazing, never a hidden opaque roof');
  assert(report.panoramaIntegration.railBounds.every(row => row.maxRailY < row.maxRoofY), 'High teaching wings must not acquire an extra row of rooftop rails');
  report.observedGround = await page.evaluate(() => {
    const { model } = window.__STRUCTURE_VIEWER__;
    const sports = model.objects.filter(object => object.id.startsWith('sports-'));
    const garden = model.objects.find(object => object.id === 'garden-lizhi-shiben');
    return { sports: sports.map(object => object.id), gardenFeatureIds: garden.object3D.children.map(object => object.name),
      optionalStructuresVisible: !!garden.object3D.getObjectByName('garden-a-v-shelter'),
      oldGardenSurfacePresent: model.objects.some(object => object.id === 'aerial-coarse-068000-right-walk-visible') };
  });
  assert(report.observedGround.sports.includes('sports-football-center-circle'));
  assert(report.observedGround.sports.includes('sports-north-visible-apron') && report.observedGround.sports.includes('sports-south-visible-apron'));
  assert(report.observedGround.gardenFeatureIds.includes('garden-a-east-visible-walk'));
  assert.equal(report.observedGround.optionalStructuresVisible, false, 'Unvalidated garden shelter must not enter the regular model');
  assert.equal(report.observedGround.oldGardenSurfacePresent, false, 'Reviewed garden paving must replace the overlapping earlier trace');
  report.circulation = await page.evaluate(async () => {
    const THREE = await import('/node_modules/three/build/three.module.js');
    const { model } = window.__STRUCTURE_VIEWER__;
    const road = model.objects.find(object => object.id === 'main-axis-continuous-carriageway');
    let checked = 0, missing = 0;
    for (let z = -21.8; z < 73.2; z += .5) {
      const ray = new THREE.Raycaster(new THREE.Vector3(-3.5, 2, z), new THREE.Vector3(0, -1, 0));
      checked++;
      if (!ray.intersectObject(road.object3D, true).length) missing++;
    }
    const garden = model.objects.find(object => object.id === 'garden-boxue-chaoyue');
    const border = garden.object3D.getObjectByName('garden-b-red-paving-border-visible');
    return { checkedMainRoadSamples: checked, missingMainRoadSamples: missing,
      carriagewayTexturePresent: !!road.object3D.material.map?.image?.width,
      pedestrianApproaches: model.objects.filter(object => /main-axis-.*-pedestrian-approach/.test(object.id)).map(object => object.id),
      gardenBFeatures: garden.object3D.children.map(object => object.name),
      gardenBorderPointsUp: border.geometry.getAttribute('normal').getY(0) > .9,
      supersededRoadPatchesPresent: model.objects.some(object => ['aerial-coarse-034000-avenue-visible-middle-patch', 'aerial-coarse-034000-avenue-visible-south-patch'].includes(object.id)) };
  });
  assert.equal(report.circulation.missingMainRoadSamples, 0, 'The interpreted main carriageway must have no missing ground strips');
  assert.equal(report.circulation.carriagewayTexturePresent, true);
  assert.equal(report.circulation.pedestrianApproaches.length, 4);
  assert.equal(report.circulation.gardenBorderPointsUp, true);
  assert.equal(report.circulation.supersededRoadPatchesPresent, false);
  await page.screenshot({ path: new URL('overview.png', output).pathname });

  await page.locator('#structure-top').click();
  report.topProjection = await page.evaluate(async () => {
    const THREE = await import('/node_modules/three/build/three.module.js');
    const { model, camera, controls } = window.__STRUCTURE_VIEWER__;
    const center = controls.target.clone();
    const origin = center.clone().project(camera);
    const north = center.clone().add(new THREE.Vector3(0, 0, -10)).project(camera);
    const east = center.clone().add(new THREE.Vector3(10, 0, 0)).project(camera);
    const corners = [];
    for (const x of [model.bounds.min.x, model.bounds.max.x]) for (const z of [model.bounds.min.z, model.bounds.max.z]) {
      corners.push(new THREE.Vector3(x, 0, z).project(camera).toArray());
    }
    return { northY: north.y - origin.y, eastX: east.x - origin.x, corners };
  });
  assert(report.topProjection.northY > 0 && report.topProjection.eastX > 0, 'Plan must show north up and east right');
  assert(report.topProjection.corners.every(([x, y]) => Math.abs(x) < 1 && Math.abs(y) < 1), 'Plan must contain the whole modeled extent');
  await page.screenshot({ path: new URL('plan.png', output).pathname });

  const label = page.locator('.structure-label:visible').first();
  await label.click();
  assert(await page.locator('#structure-inspector').isVisible());
  report.selection = await page.locator('#structure-selection-name').textContent();
  assert((await page.locator('#structure-selection-reliability').textContent()).length > 0);
  if (await page.locator('#structure-boundaries').isVisible()) assert.equal(await page.locator('#structure-boundaries').getAttribute('open'), null);
  const evidenceImage = page.locator('.evidence-thumb img').first();
  await evidenceImage.waitFor();
  await evidenceImage.evaluate(image => image.decode());
  await page.locator('.evidence-thumb').first().click();
  assert(await page.locator('#structure-image-dialog').isVisible());
  await page.keyboard.press('Escape');
  assert(await page.locator('#structure-image-dialog').isHidden());
  await page.screenshot({ path: new URL('selection.png', output).pathname });
  await page.keyboard.press('Escape');
  assert(await page.locator('#structure-inspector').isHidden());
  await page.locator('#mode-evidence').click();
  assert.equal(await page.locator('#mode-evidence').getAttribute('aria-pressed'), 'true');
  await page.locator('[data-layer="roads"]').uncheck();
  assert.equal(await page.evaluate(() => window.__STRUCTURE_VIEWER__.model.layers.roads.visible), false);
  await page.locator('[data-layer="roads"]').check();
  await page.locator('#structure-points').check();
  await page.waitForFunction(() => {
    const { model } = window.__STRUCTURE_VIEWER__;
    return model.layers.evidence.getObjectByName('qualified-video-positioning-points')?.geometry.getAttribute('position').count > 0;
  }, null, { timeout: 30000 });
  report.points = await page.evaluate(async () => {
    const { model } = window.__STRUCTURE_VIEWER__;
    const points = model.layers.evidence.getObjectByName('qualified-video-positioning-points');
    const p = points.geometry.getAttribute('position');
    const response = await fetch(model.metadata.pointCloudUrl);
    const bytes = new Uint8Array(await response.arrayBuffer());
    const header = new TextDecoder().decode(bytes.slice(0, 4096));
    return { rendered: p.count, source: Number(header.match(/element vertex (\d+)/)?.[1]), bytes: bytes.length };
  });
  assert.equal(report.points.rendered, report.points.source, 'Every qualified source point must remain available');
  await page.screenshot({ path: new URL('evidence.png', output).pathname });
  await page.locator('#structure-points').uncheck();
  await page.locator('#mode-white').click();
  await page.locator('#structure-oblique').click();
  await page.locator('[data-layer="sports"]').uncheck();
  const [download] = await Promise.all([page.waitForEvent('download'), page.locator('#structure-export').click()]);
  const glbPath = new URL('campus-structure.glb', output).pathname;
  await download.saveAs(glbPath);
  const bytes = await readFile(glbPath);
  assert.equal(bytes.readUInt32LE(0), 0x46546c67);
  assert.equal(bytes.readUInt32LE(4), 2);
  assert.equal(bytes.readUInt32LE(8), bytes.length);
  const gltf = JSON.parse(bytes.subarray(20, 20 + bytes.readUInt32LE(12)).toString());
  assert(gltf.meshes.length > 0 && gltf.scenes.length > 0);
  assert(gltf.nodes.some(node => node.extras?.surfacePolicy?.includes('structural white model')), 'Export must retain its interpretation warning');
  assert(!gltf.nodes.some(node => ['evidence', 'qualified-video-positioning-points'].includes(node.name)), 'Structure GLB must exclude positioning points and uncertain evidence overlays');
  assert(!gltf.nodes.some(node => node.name?.includes('fieldside-lane-shadow-patch')), 'An unresolved road projection must not become a normal exported structure object');
  assert(report.geometry.sportsObjects.every(name => gltf.nodes.some(node => node.name === name)), 'Temporary sports-layer visibility must not omit its exported geometry');
  const exportedPartIds = new Set(gltf.nodes.map(node => node.extras?.partId).filter(Boolean));
  assert(exportedPartIds.has('library-inner-cross-wing'), 'New inner library wing must be present in the structure export');
  assert(report.geometry.twoBuildingPartIds.every(id => exportedPartIds.has(id)), 'All current science/library parts must be preserved in GLB extras');
  for (const id of ['main-axis-continuous-carriageway', 'main-axis-west-sidewalk', 'north-axis-road', 'garden-b-statue-forecourt-visible-paving']) {
    assert(exportedPartIds.has(id), `The delivered GLB must contain ${id}`);
  }
  report.export = { bytes: bytes.length, meshes: gltf.meshes.length, filename: download.suggestedFilename() };
  report.export.roundtrip = await page.evaluate(async () => {
    const { GLTFLoader } = await import('/node_modules/three/examples/jsm/loaders/GLTFLoader.js');
    const buffer = await (await fetch('/artifacts/structure-review/campus-structure.glb')).arrayBuffer();
    const result = await new GLTFLoader().parseAsync(buffer, '/');
    let meshes = 0, points = 0;
    const partIds = new Set();
    result.scene.traverse(object => { if (object.isMesh) meshes++; if (object.isPoints) points++; if (object.userData.partId) partIds.add(object.userData.partId); });
    return { meshes, points, partIds: [...partIds], evidencePresent: !!result.scene.getObjectByName('evidence'), structureMetadata: !!result.scene.getObjectByName('congtai-campus-video-structure')?.userData.surfacePolicy };
  });
  assert(report.export.roundtrip.meshes > 0 && report.export.roundtrip.structureMetadata, 'Standard GLTFLoader must reload the exported model and its limits');
  assert.equal(report.export.roundtrip.points, 0);
  assert.equal(report.export.roundtrip.evidencePresent, false);
  assert(report.geometry.twoBuildingPartIds.every(id => report.export.roundtrip.partIds.includes(id)), 'Standard loader roundtrip must retain every current science/library part');
  await page.locator('[data-layer="sports"]').check();

  const mobile = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 });
  mobile.on('pageerror', error => errors.push(error.message));
  mobile.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
  await mobile.goto(`${base}/structure.html`, { waitUntil: 'networkidle' });
  await mobile.waitForFunction(() => !!window.__STRUCTURE_VIEWER__);
  assert.equal(await mobile.locator('#structure-settings').getAttribute('open'), null);
  await mobile.locator('#structure-top').click();
  report.mobilePlan = await mobile.evaluate(async () => {
    const THREE = await import('/node_modules/three/build/three.module.js');
    const { model, camera } = window.__STRUCTURE_VIEWER__;
    const corners = [];
    for (const x of [model.bounds.min.x, model.bounds.max.x]) for (const z of [model.bounds.min.z, model.bounds.max.z]) corners.push(new THREE.Vector3(x, 0, z).project(camera).toArray());
    return corners;
  });
  assert(report.mobilePlan.every(([x, y]) => Math.abs(x) < 1 && Math.abs(y) < 1));
  await mobile.screenshot({ path: new URL('mobile.png', output).pathname });
  report.mobile = await mobile.evaluate(() => ({ width: innerWidth, scrollWidth: document.documentElement.scrollWidth, canvasHeight: document.querySelector('canvas').getBoundingClientRect().height }));
  assert(report.mobile.scrollWidth <= report.mobile.width && report.mobile.canvasHeight > 400);

  await page.goto(`${base}/structure.html?area=library-science`, { waitUntil: 'networkidle' });
  await page.waitForFunction(() => !!window.__STRUCTURE_VIEWER__);
  report.libraryScience = await page.evaluate(async () => {
    const THREE = await import('/node_modules/three/build/three.module.js');
    const viewer = window.__STRUCTURE_VIEWER__;
    const bounds = new THREE.Box3();
    const ids = ['library', 'science'];
    for (const id of ids) bounds.union(new THREE.Box3().setFromObject(viewer.model.objects.find(object => object.id === id).object3D));
    const center = bounds.getCenter(new THREE.Vector3());
    return { area: viewer.getState().area, view: viewer.getState().view, targetDistanceXZ: Math.hypot(viewer.controls.target.x - center.x, viewer.controls.target.z - center.z), unionMin: bounds.min.toArray(), unionMax: bounds.max.toArray() };
  });
  assert.equal(report.libraryScience.area, 'library-science');
  assert.equal(report.libraryScience.view, 'oblique');
  assert(report.libraryScience.targetDistanceXZ < .001, 'Local focus must use the union of both buildings');
  assert.equal(await page.locator('#structure-library-science').getAttribute('aria-pressed'), 'true');
  await page.screenshot({ path: new URL('library-science-oblique.png', output).pathname });
  await page.locator('#structure-top').click();
  report.libraryScience.plan = await page.evaluate(async () => {
    const THREE = await import('/node_modules/three/build/three.module.js');
    const viewer = window.__STRUCTURE_VIEWER__;
    const bounds = new THREE.Box3();
    for (const id of ['library', 'science']) bounds.union(new THREE.Box3().setFromObject(viewer.model.objects.find(object => object.id === id).object3D));
    const corners = [];
    for (const x of [bounds.min.x, bounds.max.x]) for (const z of [bounds.min.z, bounds.max.z]) corners.push(new THREE.Vector3(x, bounds.max.y, z).project(viewer.camera).toArray());
    return { area: viewer.getState().area, corners };
  });
  assert.equal(report.libraryScience.plan.area, 'library-science');
  assert(report.libraryScience.plan.corners.every(([x, y]) => Math.abs(x) < 1 && Math.abs(y) < 1), 'Local top view must contain both buildings');
  await page.screenshot({ path: new URL('library-science-plan.png', output).pathname });
  await page.locator('#structure-reset').click();
  assert.equal(await page.evaluate(() => window.__STRUCTURE_VIEWER__.getState().area), 'campus');
  await page.locator('#structure-library-science').click();
  assert.equal(await page.evaluate(() => window.__STRUCTURE_VIEWER__.getState().area), 'library-science');
  await page.goto(`${base}/structure.html?area=main-axis`, { waitUntil: 'networkidle' });
  await page.waitForFunction(() => !!window.__STRUCTURE_VIEWER__);
  await page.evaluate(() => window.__STRUCTURE_VIEWER__.evidenceReady);
  assert.equal(await page.evaluate(() => window.__STRUCTURE_VIEWER__.getState().area), 'main-axis');
  assert.equal(await page.locator('#structure-main-axis').getAttribute('aria-pressed'), 'true');
  await page.screenshot({ path: new URL('main-axis-plan.png', output).pathname });
  await page.evaluate(() => window.__STRUCTURE_VIEWER__.selectObject('garden-boxue-chaoyue'));
  assert.equal(await page.locator('#structure-selection-name').textContent(), '博学—超越庭园');
  assert.equal(await page.locator('#structure-selection-evidence a[href*="scene=4712c49ee900a84f"]').count(), 1);
  await page.screenshot({ path: new URL('garden-b-inspector.png', output).pathname });
  assert.deepEqual(errors, []);
  report.errors = errors;
  report.status = 'passed';
} catch (error) {
  report.status = 'failed';
  report.failure = error.stack;
  report.errors = errors;
  throw error;
} finally {
  await writeFile(new URL('browser-report.json', output), JSON.stringify(report, null, 2));
  await browser.close();
}
console.log(JSON.stringify(report, null, 2));
