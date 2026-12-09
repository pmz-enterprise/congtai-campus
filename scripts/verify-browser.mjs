import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { createServer } from 'node:net';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import { chromium, expect } from '@playwright/test';
import { CAMPUS_SPEC, VIEW_PRESETS } from '../src/campus-data.js';
import { mapPixelToLocal, footprintTransform } from '../src/geography.js';

const projectRoot = fileURLToPath(new URL('../', import.meta.url));
const artifacts = join(projectRoot, 'artifacts');
const modelDirectory = join(projectRoot, 'public/models');
const landmarkIds = CAMPUS_SPEC.landmarkIds;
const sourceManifests = ['video-sources.json', 'map-sources.json', 'sources.json', 'corrections.json'];
const referenceSources = (await Promise.all(sourceManifests.map(async file =>
  JSON.parse(await readFile(join(projectRoot, 'public/references', file), 'utf8'))
))).flat();
const referenceImages = referenceSources.filter(source => source.image);
const videoFrames = referenceSources.filter(source => source.sourceType === 'video-frame');
const sourceIds = new Set(referenceSources.map(source => source.id));
const correctionSourceId = 'alumni-memory-2017';
const mapLayout = JSON.parse(await readFile(join(projectRoot, 'src/data/map-layout.json'), 'utf8'));
const libraryFeature = mapLayout.features.find(feature => feature.id === 'library');
const axisFeature = mapLayout.features.find(feature => feature.id === 'main-axis');
const courtyardReferences = mapLayout.features.filter(feature => feature.courtyardHolesPixels?.length).map(feature => ({
  id: feature.id,
  centers: feature.courtyardHolesPixels.map(loop => loop.map(mapPixelToLocal).reduce((center, point) => [center[0] + point[0] / loop.length, center[1] + point[1] / loop.length], [0, 0])),
}));
const libraryReferenceGeometry = {
  oldFootprint: libraryFeature.previousIncorrectFootprintPixels.map(mapPixelToLocal),
  newFootprint: libraryFeature.footprintPixels.map(mapPixelToLocal),
  axis: axisFeature.pathPixels.map(mapPixelToLocal),
  sourceId: correctionSourceId,
  expectedRotation: footprintTransform(libraryFeature.footprintPixels).rotation - Math.PI / 2,
};
const errors = [];
let browser;
let server;
let serverOutput = '';

async function availablePort(preferred = 4173) {
  return new Promise((resolve, reject) => {
    const probe = createServer();
    probe.once('error', (error) => {
      if (error.code === 'EADDRINUSE' && preferred) resolve(availablePort(0));
      else reject(error);
    });
    probe.listen(preferred, '127.0.0.1', () => {
      const port = probe.address().port;
      probe.close(() => resolve(port));
    });
  });
}

async function waitForServer(url) {
  const deadline = Date.now() + 25000;
  while (Date.now() < deadline) {
    if (server.exitCode !== null) throw new Error(`Vite exited with ${server.exitCode}:\n${serverOutput}`);
    try {
      if ((await fetch(url)).ok) return;
    } catch { /* Vite has not opened its listener yet. */ }
    await new Promise(resolve => setTimeout(resolve, 150));
  }
  throw new Error(`Vite did not become ready:\n${serverOutput}`);
}

async function downloadFrom(page, selector, destination) {
  const pendingDownload = page.waitForEvent('download', { timeout: 90000 });
  await page.locator(selector).click();
  const download = await pendingDownload;
  await download.saveAs(destination);
  assert.equal(await download.failure(), null, `Download failed: ${download.suggestedFilename()}`);
  return readFile(destination);
}

function inspectGlb(buffer) {
  assert.equal(buffer.toString('ascii', 0, 4), 'glTF', 'Download must be a binary glTF file');
  assert.equal(buffer.readUInt32LE(4), 2, 'Expected glTF 2.0');
  assert.equal(buffer.readUInt32LE(8), buffer.length, 'GLB header must record the full file length');
  assert.equal(buffer.readUInt32LE(16), 0x4e4f534a, 'First GLB chunk must contain JSON');
  const jsonLength = buffer.readUInt32LE(12);
  const gltf = JSON.parse(buffer.toString('utf8', 20, 20 + jsonLength));
  assert.equal(gltf.asset.version, '2.0');
  assert.ok(gltf.meshes?.length >= 10, 'Export must include the modeled buildings and landscape');
  assert.ok(gltf.materials?.length >= 6, 'Export must retain the model materials');
  assert.ok(gltf.scenes?.length, 'GLB must contain a scene');
  assert.ok(gltf.buffers?.[0].byteLength > 10000, 'Export must contain binary geometry');
  const binaryStart = 20 + jsonLength;
  assert.equal(buffer.readUInt32LE(binaryStart + 4), 0x004e4942, 'Geometry must be embedded in a BIN chunk');
  const binaryLength = buffer.readUInt32LE(binaryStart);
  assert.ok(binaryLength >= gltf.buffers[0].byteLength, 'Binary chunk must cover all declared data');
  assert.equal(binaryStart + 8 + binaryLength, buffer.length, 'GLB chunks must cover the file exactly');

  const modelRoot = gltf.nodes.find(node => node.extras?.geography && node.extras?.reconstruction);
  const modelExtras = modelRoot?.extras;
  assert.ok(modelExtras, 'Model must retain the reconstruction method and geographic reference metadata');
  assert.ok(!modelExtras.targetYear, 'The video-based reconstruction must not claim a fixed target year');
  assert.match(modelExtras.disclaimer || '', /推测|示意|估算/, 'Export must retain the reconstruction limitations');
  assert.ok(modelExtras.corrections?.some(correction => correction.sourceId === correctionSourceId), 'GLB root must preserve the alumni correction provenance');
  for (const id of landmarkIds) {
    const node = gltf.nodes.find(node => node.extras?.id === id);
    assert.ok(node, `Export must retain the ${id} landmark and its metadata`);
    assert.ok(node.extras.referenceIds?.length, `${id} must record its photo references`);
    assert.ok(node.extras.confidence, `${id} must retain its evidence qualification`);
    for (const sourceId of node.extras.referenceIds) assert.ok(sourceIds.has(sourceId), `${id} must reference an actual source: ${sourceId}`);
  }
  // Exporter node order is postorder: the photographic child study also has
  // id=library. Locate the model's direct landmark child, which owns placement.
  const libraryRoot = modelRoot?.children.map(index => gltf.nodes[index]).find(node => node.extras?.id === 'library');
  assert.ok(libraryRoot, 'The exported model root must directly contain the library landmark');
  assert.ok(libraryRoot.extras.referenceIds.includes(correctionSourceId), 'Exported library must record its corrected placement source');
  assert.equal(libraryRoot.extras.placementEvidence, correctionSourceId);
  assert.ok(gltf.nodes.some(node => node.extras?.id === 'laboratory-annex'), 'Export must include real laboratory geometry at the former library footprint');
  assert.equal(gltf.nodes.find(node => node.extras?.id === 'field')?.extras.dimensionsEstimate.trackLanes, 8, 'Portable field metadata must retain the eight lanes observed in the video');

  let primitiveCount = 0;
  let positionCount = 0;
  for (const mesh of gltf.meshes) {
    for (const primitive of mesh.primitives) {
      primitiveCount++;
      const position = gltf.accessors[primitive.attributes.POSITION];
      assert.ok(position?.count > 0, 'Every exported mesh primitive needs vertices');
      assert.equal(position.type, 'VEC3');
      for (const bound of [...position.min, ...position.max]) {
        assert.ok(Number.isFinite(bound) && Math.abs(bound) < 10000, 'Exported vertex bounds must be finite and reasonable');
      }
      positionCount += position.count;
    }
  }
  for (const view of gltf.bufferViews || []) {
    assert.ok((view.byteOffset || 0) + view.byteLength <= gltf.buffers[view.buffer].byteLength, 'Buffer views must fit inside their buffer');
  }
  for (const texture of gltf.images || []) assert.ok(!texture.uri || texture.uri.startsWith('data:'), 'GLB textures must be embedded for portable use');
  return { bytes: buffer.length, meshes: gltf.meshes.length, primitiveCount, positionCount };
}

try {
  assert.ok(landmarkIds.length >= 13, 'Map-based campus must include all thirteen planned landmarks');
  assert.ok(referenceImages.length >= 11, 'Evidence must include eight campus photos and at least three local map images');
  assert.ok(sourceIds.has(correctionSourceId), 'Evidence must include the alumni correction as a text source');
  assert.ok(videoFrames.some(frame => frame.videoTitle?.includes('沉浸式带你回到邯郸一中丛台校区')), 'Reference sources must include keyframes from the primary seasonal video');
  for (const frame of videoFrames) {
    assert.ok(frame.image && frame.videoTitle && frame.sourceFile, 'Each video keyframe must retain its source file and image');
    assert.ok(Number.isFinite(frame.seconds) && frame.seconds >= 0 && frame.timestamp, 'Each video keyframe needs a usable timestamp');
  }
  await Promise.all([mkdir(artifacts, { recursive: true }), mkdir(modelDirectory, { recursive: true })]);
  const port = await availablePort();
  const url = `http://127.0.0.1:${port}/`;
  server = spawn('npm', ['run', 'dev', '--', '--port', String(port), '--strictPort'], {
    cwd: projectRoot,
    env: { ...process.env, BROWSER: 'none' },
    stdio: ['ignore', 'pipe', 'pipe'],
    detached: true,
  });
  server.on('error', error => errors.push(`Vite: ${error.message}`));
  server.stdout.on('data', chunk => { serverOutput += chunk; });
  server.stderr.on('data', chunk => { serverOutput += chunk; });
  await waitForServer(url);
  browser = await chromium.launch({
    executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || '/opt/microsoft/msedge/msedge',
    headless: true,
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 });
  page.on('pageerror', error => errors.push(`Page error: ${error.message}`));
  page.on('console', message => { if (message.type() === 'error') errors.push(`Console error: ${message.text()}`); });
  page.on('requestfailed', request => errors.push(`Request failed: ${request.url()} (${request.failure()?.errorText})`));
  await page.goto(url, { waitUntil: 'networkidle', timeout: 45000 });
  await page.waitForFunction(() => Boolean(window.__CAMPUS_VIEWER__), null, { timeout: 45000 });
  await expect(page.locator('#viewport canvas')).toBeVisible();
  await expect(page.locator('#loading')).toBeHidden();
  await expect(page.locator('#webgl-error')).toBeHidden();
  await expect(page.locator('h1')).toContainText('重返一中');
  await expect(page.locator('.subtitle')).not.toContainText('2017');
  await expect(page.locator('#view-roam')).toBeVisible();
  await expect(page.locator('.building-label')).toHaveCount(landmarkIds.length);
  const labels = await page.locator('.building-label').evaluateAll(items => items.map(item => item.dataset.landmark).sort());
  assert.deepEqual(labels, [...landmarkIds].sort());

  const geometry = await page.evaluate(async courtyards => {
    const { Raycaster, Vector3 } = await import('/node_modules/three/build/three.module.js');
    const { model, landmarks, renderer } = window.__CAMPUS_VIEWER__;
    model.updateMatrixWorld(true);
    let meshes = 0;
    let vertices = 0;
    let finite = true;
    const min = [Infinity, Infinity, Infinity];
    const max = [-Infinity, -Infinity, -Infinity];
    model.traverse(object => {
      if (!object.isMesh) return;
      meshes++;
      const positions = object.geometry.attributes.position;
      const matrix = object.matrixWorld.elements;
      for (let i = 0; i < positions.count; i++) {
        const x = positions.getX(i), y = positions.getY(i), z = positions.getZ(i);
        const point = [matrix[0] * x + matrix[4] * y + matrix[8] * z + matrix[12], matrix[1] * x + matrix[5] * y + matrix[9] * z + matrix[13], matrix[2] * x + matrix[6] * y + matrix[10] * z + matrix[14]];
        finite &&= point.every(Number.isFinite);
        point.forEach((value, axis) => { min[axis] = Math.min(min[axis], value); max[axis] = Math.max(max[axis], value); });
      }
      vertices += positions.count;
    });
    const raycaster = new Raycaster();
    const courtyardHits = courtyards.flatMap(courtyard => courtyard.centers.map(center => {
      raycaster.set(new Vector3(center[0], 100, center[1]), new Vector3(0, -1, 0));
      const hit = raycaster.intersectObject(model, true)[0];
      return { id: courtyard.id, center, height: hit?.point.y ?? null };
    }));
    return { meshes, vertices, finite, min, max, courtyardHits, trackLanes: landmarks.find(object => object.userData.id === 'field')?.userData.dimensionsEstimate.trackLanes, landmarkCount: landmarks.length, webglLost: renderer.getContext().isContextLost() };
  }, courtyardReferences);
  assert.ok(geometry.finite, 'All geometry vertices and world transforms must be finite');
  assert.ok(geometry.meshes >= 10 && geometry.vertices > 1000, 'Scene must include substantial real geometry');
  assert.equal(geometry.landmarkCount, landmarkIds.length);
  assert.equal(geometry.webglLost, false);
  assert.equal(geometry.trackLanes, 8, 'The video-refined athletics field must record eight lanes');
  assert.equal(geometry.courtyardHits.length, 2, 'Both teaching courtyards must have geometric opening checks');
  for (const hit of geometry.courtyardHits) assert.ok(Number.isFinite(hit.height) && hit.height < 1.5, `${hit.id} courtyard center must hit the ground through an open roof and floor void`);
  const dimensions = geometry.max.map((value, axis) => value - geometry.min[axis]);
  assert.ok(dimensions[0] > 150 && dimensions[0] < 600, 'Campus width must remain within the intended map scale');
  assert.ok(dimensions[2] > 150 && dimensions[2] < 600, 'Campus depth must remain within the intended map scale');
  assert.ok(dimensions[1] > 10 && dimensions[1] < 70, 'Building heights must remain plausible for the concept model');
  console.log('Geometry verified:', JSON.stringify({ ...geometry, dimensions }));

  for (const [view, preset] of Object.entries(VIEW_PRESETS)) {
    await page.locator(`#view-${view}`).click();
    await expect(page.locator(`#view-${view}`)).toHaveAttribute('aria-pressed', 'true');
    await expect.poll(() => page.evaluate(() => window.__CAMPUS_VIEWER__.getState().view)).toBe(view);
    await expect.poll(() => page.evaluate(({ position, target }) => {
      const { camera, controls } = window.__CAMPUS_VIEWER__;
      return Math.hypot(...camera.position.toArray().map((value, axis) => value - position[axis]))
        + Math.hypot(...controls.target.toArray().map((value, axis) => value - target[axis]));
    }, preset), { timeout: 15000 }).toBeLessThan(0.25);
  }

  // Give the reference plan enough space for nearby building labels without
  // bypassing the viewer's collision handling or changing production styles.
  await page.setViewportSize({ width: 1920, height: 1440 });
  await expect.poll(() => page.evaluate(() => window.__CAMPUS_VIEWER__.renderer.domElement.clientHeight)).toBe(1440);
  const libraryCorrection = await page.evaluate(async reference => {
    const THREE = await import('/node_modules/three/build/three.module.js');
    const { model, landmarks, camera } = window.__CAMPUS_VIEWER__;
    const library = landmarks.find(object => object.userData.id === 'library');
    const laboratory = landmarks.find(object => object.userData.id === 'laboratory');
    const centroid = points => points.reduce((sum, point) => [sum[0] + point[0] / points.length, sum[1] + point[1] / points.length], [0, 0]);
    const previousCenter = centroid(reference.oldFootprint);
    const declaredCenter = centroid(reference.newFootprint);
    const bounds = new THREE.Box3().setFromObject(library);
    const center = bounds.getCenter(new THREE.Vector3());
    const axisStart = reference.axis[0], axisEnd = reference.axis.at(-1);
    const inward = new THREE.Vector2(axisEnd[0] - axisStart[0], axisEnd[1] - axisStart[1]).normalize();
    // In x-east/z-south coordinates, left when entering from the north points east.
    const left = new THREE.Vector2(inward.y, -inward.x);
    const displacement = point => new THREE.Vector2(point[0] - axisStart[0], point[1] - axisStart[1]);
    const previous = displacement(previousCenter), current = displacement([center.x, center.z]);
    const separation = Math.hypot(center.x - previousCenter[0], center.z - previousCenter[1]);
    const samples = [previousCenter, ...reference.oldFootprint.map(corner => [previousCenter[0] * 0.65 + corner[0] * 0.35, previousCenter[1] * 0.65 + corner[1] * 0.35])];
    model.updateMatrixWorld(true);
    const libraryInverse = library.matrixWorld.clone().invert();
    let glassLocalX = 0, glassVertexCount = 0, minLocalX = Infinity, maxLocalX = -Infinity;
    library.traverse(object => {
      if (!object.isMesh) return;
      const positions = object.geometry.attributes.position, m = object.matrixWorld.clone().premultiply(libraryInverse).elements;
      const glass = ['294750', '355969'].includes(object.material.color?.getHexString());
      for (let i = 0; i < positions.count; i++) {
        const x = m[0] * positions.getX(i) + m[4] * positions.getY(i) + m[8] * positions.getZ(i) + m[12];
        minLocalX = Math.min(minLocalX, x); maxLocalX = Math.max(maxLocalX, x);
        if (glass) { glassLocalX += x; glassVertexCount++; }
      }
    });
    const libraryRotation = Math.atan2(-library.matrixWorld.elements[2], library.matrixWorld.elements[0]);
    const raycaster = new THREE.Raycaster();
    let centerHit;
    const formerFootprintHits = samples.map((point, index) => {
      raycaster.set(new THREE.Vector3(point[0], 100, point[1]), new THREE.Vector3(0, -1, 0));
      const hit = raycaster.intersectObjects(landmarks, true)[0];
      if (index === 0) centerHit = hit;
      const ancestry = [];
      for (let object = hit?.object; object; object = object.parent) if (object.userData.id) ancestry.push(object.userData.id);
      return { point, ancestry, height: hit?.point.y ?? null };
    });
    const projectedHit = centerHit?.point.clone().project(camera);
    const rect = document.querySelector('#viewport').getBoundingClientRect();
    const north = new THREE.Vector3(axisStart[0], 0, axisStart[1] - 10).project(camera);
    const south = new THREE.Vector3(axisStart[0], 0, axisStart[1] + 10).project(camera);
    return {
      previousCenter, actualLibraryCenter: [center.x, center.z], declaredCenter,
      glassLocalMeanX: glassLocalX / glassVertexCount, libraryLocalCenterX: (minLocalX + maxLocalX) / 2, glassVertexCount,
      libraryRotation, rotationError: Math.abs(Math.atan2(Math.sin(libraryRotation - reference.expectedRotation), Math.cos(libraryRotation - reference.expectedRotation))),
      oldSignedLeft: previous.dot(left), librarySignedLeft: current.dot(left),
      forwardDifference: Math.abs(previous.dot(inward) - current.dot(inward)), separation,
      placementError: Math.hypot(center.x - declaredCenter[0], center.z - declaredCenter[1]),
      formerFootprintHits,
      formerFootprintScreen: projectedHit ? { x: rect.left + (projectedHit.x * 0.5 + 0.5) * rect.width, y: rect.top + (-projectedHit.y * 0.5 + 0.5) * rect.height } : null,
      northIsUp: north.y > south.y,
      libraryEvidence: library.userData.referenceIds,
      libraryPlacementEvidence: library.userData.placementEvidence,
      laboratoryEvidence: laboratory.userData.referenceIds,
      rootCorrectionSources: model.userData.corrections?.map(correction => correction.sourceId),
    };
  }, libraryReferenceGeometry);
  assert.ok(libraryCorrection.oldSignedLeft < -5, 'The former library footprint must lie to the right/west of the entrance axis');
  assert.ok(libraryCorrection.librarySignedLeft > 5, 'The physical library must lie across the axis, to the left/east when entering from the north gate');
  assert.ok(libraryCorrection.actualLibraryCenter[0] > libraryCorrection.previousCenter[0], 'Corrected library must physically move east from the former position');
  assert.ok(libraryCorrection.forwardDifference < libraryCorrection.separation * 0.25, 'Library must retain approximately the same depth into campus after moving across the axis');
  assert.ok(libraryCorrection.placementError < 2, 'Real library geometry must occupy its corrected footprint, rather than changing metadata alone');
  assert.ok(libraryCorrection.rotationError < 1e-6, 'Library body must retain the footprint direction minus PI/2; swapping the glass must not rotate the whole building');
  assert.ok(libraryCorrection.glassVertexCount > 0 && libraryCorrection.glassLocalMeanX < libraryCorrection.libraryLocalCenterX, 'The actual blue glass must occupy the negative local-X side of the curved library facade');
  for (const hit of libraryCorrection.formerFootprintHits) {
    assert.ok(hit.ancestry.includes('laboratory') && hit.ancestry.includes('laboratory-annex'), 'Each interior sample of the old footprint must hit real laboratory annex geometry');
    assert.ok(!hit.ancestry.includes('library'), 'No library geometry may remain in the old footprint');
    assert.ok(hit.height > 2, 'Former footprint must contain a building rather than only ground geometry');
  }
  assert.ok(libraryCorrection.libraryEvidence.includes(correctionSourceId));
  assert.equal(libraryCorrection.libraryPlacementEvidence, correctionSourceId);
  assert.ok(libraryCorrection.laboratoryEvidence.includes(correctionSourceId));
  assert.ok(libraryCorrection.rootCorrectionSources.includes(correctionSourceId));
  assert.equal(libraryCorrection.northIsUp, true, 'The plan view must place geographic north at the top of the screen');
  assert.ok(libraryCorrection.formerFootprintScreen, 'Old footprint must project into the plan view for selection');
  await page.mouse.click(libraryCorrection.formerFootprintScreen.x, libraryCorrection.formerFootprintScreen.y);
  await expect(page.locator('#selection-panel')).toBeVisible();
  await expect(page.locator('#selection-title')).toContainText('实验楼');
  await expect(page.locator('#selection-description')).toContainText(/蓝顶|图书馆/);
  await expect(page.locator('.building-label[data-landmark="library"]')).toBeVisible();
  // Keep the genuine laboratory selection and outline in the plan. Its floating
  // label may be suppressed by collision handling, while the selected group and
  // archive card identify the restored annex without overriding the viewer UI.
  await page.screenshot({ path: join(artifacts, 'plan.png'), fullPage: true });
  await page.keyboard.press('Escape');
  await expect(page.locator('#selection-panel')).toBeHidden();
  console.log('Library placement correction verified:', JSON.stringify(libraryCorrection));

  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.locator('#view-overview').click();
  await expect.poll(() => page.evaluate(preset => {
    const p = window.__CAMPUS_VIEWER__.camera.position.toArray();
    return Math.hypot(...p.map((value, axis) => value - preset[axis]));
  }, VIEW_PRESETS.overview.position), { timeout: 15000 }).toBeLessThan(0.25);
  await page.locator('#toggle-rotate').click();
  await expect(page.locator('#toggle-rotate')).toHaveAttribute('aria-pressed', 'true');
  assert.equal(await page.evaluate(() => window.__CAMPUS_VIEWER__.getState().autoRotate), true);
  const beforeRotation = await page.evaluate(() => window.__CAMPUS_VIEWER__.camera.position.toArray());
  await expect.poll(() => page.evaluate(before => {
    const position = window.__CAMPUS_VIEWER__.camera.position.toArray();
    return Math.hypot(...position.map((value, axis) => value - before[axis]));
  }, beforeRotation)).toBeGreaterThan(0.05);
  await page.locator('#toggle-rotate').click();
  await expect(page.locator('#toggle-rotate')).toHaveAttribute('aria-pressed', 'false');
  assert.equal(await page.evaluate(() => window.__CAMPUS_VIEWER__.getState().autoRotate), false);

  await page.locator('#toggle-labels').click();
  await expect(page.locator('#toggle-labels')).toHaveAttribute('aria-pressed', 'false');
  assert.equal(await page.evaluate(() => window.__CAMPUS_VIEWER__.getState().labels), false);
  assert.equal(await page.locator('.building-label:visible').count(), 0);
  await page.locator('#toggle-labels').click();
  await expect(page.locator('#toggle-labels')).toHaveAttribute('aria-pressed', 'true');
  assert.equal(await page.evaluate(() => window.__CAMPUS_VIEWER__.getState().labels), true);

  await page.locator('#toggle-wireframe').click();
  await expect(page.locator('#toggle-wireframe')).toHaveAttribute('aria-pressed', 'true');
  assert.equal(await page.evaluate(() => window.__CAMPUS_VIEWER__.getState().wireframe), true);
  const wireframeCount = await page.evaluate(() => {
    let enabled = 0;
    window.__CAMPUS_VIEWER__.model.traverse(object => {
      if (object.isMesh) for (const material of [].concat(object.material)) if (material.wireframe) enabled++;
    });
    return enabled;
  });
  assert.ok(wireframeCount > 5, 'Wireframe control must change the real geometry materials');
  await page.locator('#toggle-wireframe').click();
  await expect(page.locator('#toggle-wireframe')).toHaveAttribute('aria-pressed', 'false');
  assert.equal(await page.evaluate(() => window.__CAMPUS_VIEWER__.getState().wireframe), false);

  await page.locator('#view-gate').click();
  await expect(page.locator('.building-label[data-landmark="gate"]')).toBeVisible();
  await page.locator('.building-label[data-landmark="gate"]').click();
  await expect(page.locator('#selection-panel')).toBeVisible();
  await expect(page.locator('#selection-title')).not.toBeEmpty();
  await expect(page.locator('#selection-description')).toContainText(/照片|估算|推测/);
  await page.keyboard.press('Escape');
  await expect(page.locator('#selection-panel')).toBeHidden();

  await page.locator('#open-references').click();
  await expect(page.locator('#reference-panel')).toBeVisible();
  await expect(page.locator('#reference-list .reference-card')).toHaveCount(referenceSources.length);
  await expect(page.locator(`#source-${correctionSourceId}`)).toContainText('2017');
  await expect(page.locator(`#source-${correctionSourceId} img`)).toHaveCount(0);
  await expect(page.locator('#reference-list img')).toHaveCount(referenceImages.length);
  await expect(page.locator('#reference-list .video-reference')).toHaveCount(videoFrames.length);
  for (const frame of videoFrames) {
    await expect(page.locator(`#source-${frame.id} .source-meta`)).toContainText(frame.timestamp);
    await expect(page.locator(`#source-${frame.id} .source-meta`)).toContainText(frame.videoTitle);
  }
  // Scroll the real drawer so lazily loaded photographs request their local files.
  for (const photo of await page.locator('#reference-list img').all()) {
    await photo.scrollIntoViewIfNeeded();
    await expect.poll(() => photo.evaluate(image => image.complete && image.naturalWidth > 0)).toBe(true);
  }
  const photos = await page.locator('#reference-list img').evaluateAll(async images => {
    await Promise.all(images.map(image => image.decode()));
    return images.map(image => ({ path: new URL(image.src).pathname, width: image.naturalWidth, height: image.naturalHeight }));
  });
  for (const photo of photos) {
    assert.ok(photo.path.startsWith('/references/'), 'Photo references must be served locally');
    assert.ok(photo.width > 150 && photo.height > 100, 'Reference photos must actually decode at useful resolution');
  }
  await page.keyboard.press('Escape');
  await expect(page.locator('#reference-panel')).toBeHidden();

  await page.locator('#view-overview').click();
  await expect.poll(() => page.evaluate(() => window.__CAMPUS_VIEWER__.getState().view)).toBe('overview');
  await expect.poll(() => page.evaluate(preset => {
    const p = window.__CAMPUS_VIEWER__.camera.position.toArray();
    return Math.hypot(...p.map((value, axis) => value - preset[axis]));
  }, VIEW_PRESETS.overview.position), { timeout: 15000 }).toBeLessThan(0.25);

  const glbPath = join(modelDirectory, 'handan-no1-congtai.glb');
  const glb = inspectGlb(await downloadFrom(page, '#export-glb', glbPath));
  console.log('Portable GLB verified:', JSON.stringify(glb));
  const reloaded = await page.evaluate(async () => {
    const { GLTFLoader } = await import('/node_modules/three/examples/jsm/loaders/GLTFLoader.js');
    const response = await fetch(`/models/handan-no1-congtai.glb?verify=${Date.now()}`);
    if (!response.ok) throw new Error(`Exported GLB HTTP ${response.status}`);
    const data = await response.arrayBuffer();
    const gltf = await new GLTFLoader().parseAsync(data, `${location.origin}/models/`);
    let meshes = 0;
    let vertices = 0;
    let finite = true;
    const landmarkIds = [];
    const librarySources = [];
    gltf.scene.traverse(object => {
      if (object.userData.id) landmarkIds.push(object.userData.id);
      if (object.userData.id === 'library') librarySources.push(object.userData.referenceIds || []);
      if (!object.isMesh) return;
      meshes++;
      const positions = object.geometry.attributes.position;
      vertices += positions.count;
      for (let i = 0; i < positions.array.length; i++) finite &&= Number.isFinite(positions.array[i]);
    });
    const metadata = [];
    gltf.scene.traverse(object => { if (object.userData.reconstruction && object.userData.geography) metadata.push(object.userData); });
    let libraryRoot;
    gltf.scene.traverse(object => { if (object.userData.id === 'library' && object.userData.placementEvidence) libraryRoot = object; });
    libraryRoot.updateWorldMatrix(true, true);
    const libraryInverse = libraryRoot.matrixWorld.clone().invert();
    const libraryRotation = Math.atan2(-libraryRoot.matrixWorld.elements[2], libraryRoot.matrixWorld.elements[0]);
    let glassX = 0, glassVertices = 0, minX = Infinity, maxX = -Infinity;
    libraryRoot.traverse(object => {
      if (!object.isMesh) return;
      const positions = object.geometry.attributes.position, m = object.matrixWorld.clone().premultiply(libraryInverse).elements;
      const glass = ['294750', '355969'].includes(object.material.color?.getHexString());
      for (let i = 0; i < positions.count; i++) {
        const x = m[0] * positions.getX(i) + m[4] * positions.getY(i) + m[8] * positions.getZ(i) + m[12];
        minX = Math.min(minX, x); maxX = Math.max(maxX, x);
        if (glass) { glassX += x; glassVertices++; }
      }
    });
    // The independent loader result is inspected without rendering a second scene.
    gltf.scene.traverse(object => {
      if (!object.isMesh) return;
      object.geometry.dispose();
      for (const material of [].concat(object.material)) {
        for (const value of Object.values(material)) if (value?.isTexture) value.dispose();
        material.dispose();
      }
    });
    return { meshes, vertices, finite, landmarkIds, metadata, librarySources, libraryRotation, libraryGlassLocalMeanX: glassX / glassVertices, libraryLocalCenterX: (minX + maxX) / 2 };
  });
  assert.ok(reloaded.meshes > 0 && reloaded.vertices > 1000, 'A standard GLTFLoader must reload the actual exported geometry');
  assert.equal(reloaded.finite, true, 'Reloaded model must retain finite vertex coordinates');
  for (const id of landmarkIds) assert.ok(reloaded.landmarkIds.includes(id), `Reloaded model must retain ${id}`);
  assert.ok(reloaded.metadata.some(metadata => metadata.reconstruction && !metadata.targetYear), 'Reloaded model must retain its reference-based method without claiming a fixed year');
  assert.ok(reloaded.librarySources.some(sources => sources.includes(correctionSourceId)), 'Standard GLTFLoader must retain the library correction source');
  assert.ok(Math.abs(Math.atan2(Math.sin(reloaded.libraryRotation - libraryReferenceGeometry.expectedRotation), Math.cos(reloaded.libraryRotation - libraryReferenceGeometry.expectedRotation))) < 1e-6, 'Reloaded GLB must retain the library body orientation');
  assert.ok(reloaded.libraryGlassLocalMeanX < reloaded.libraryLocalCenterX, 'Reloaded GLB must retain the glass on the opposite, negative local-X side of the curved facade');
  assert.ok(Math.abs(reloaded.libraryGlassLocalMeanX - libraryCorrection.glassLocalMeanX) < 0.1, 'Exported facade glass side must match the live geometry');
  console.log('Independent GLTFLoader round trip verified:', JSON.stringify({ meshes: reloaded.meshes, vertices: reloaded.vertices, landmarks: reloaded.landmarkIds.length }));
  const png = await downloadFrom(page, '#export-png', join(artifacts, 'campus-view.png'));
  assert.deepEqual([...png.subarray(0, 8)], [137, 80, 78, 71, 13, 10, 26, 10], 'Screenshot export must be a real PNG');
  assert.ok(png.length > 20000, 'PNG must contain a rendered image');
  assert.ok(png.readUInt32BE(16) >= 800 && png.readUInt32BE(20) >= 600, 'PNG dimensions must match a useful canvas size');
  await expect(page.locator('.toast')).toHaveCount(0, { timeout: 10000 });
  await page.screenshot({ path: join(artifacts, 'overview.png'), fullPage: true });
  await page.evaluate(async () => {
    const { Box3, Vector3 } = await import('/node_modules/three/build/three.module.js');
    const viewer = window.__CAMPUS_VIEWER__;
    viewer.setView('overview', false);
    const center = new Box3().setFromObject(viewer.landmarks.find(object => object.userData.id === 'library')).getCenter(new Vector3());
    viewer.controls.target.copy(center); viewer.camera.position.copy(center).add(new Vector3(-70, 26, -30)); viewer.controls.update();
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  });
  await page.screenshot({ path: join(artifacts, 'library.png'), fullPage: true });
  await page.evaluate(async () => {
    const viewer = window.__CAMPUS_VIEWER__;
    viewer.setView('roam', false);
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  });
  await page.screenshot({ path: join(artifacts, 'roam.png'), fullPage: true });
  await page.evaluate(async () => {
    const { Box3, Vector3 } = await import('/node_modules/three/build/three.module.js');
    const viewer = window.__CAMPUS_VIEWER__;
    const center = new Box3().setFromObject(viewer.landmarks.find(object => object.userData.id === 'science')).getCenter(new Vector3());
    viewer.controls.target.copy(center); viewer.camera.position.copy(center).add(new Vector3(18, 35, -58)); viewer.controls.update();
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  });
  await page.screenshot({ path: join(artifacts, 'science.png'), fullPage: true });
  await page.evaluate(async reference => {
    const viewer = window.__CAMPUS_VIEWER__, [x, z] = reference.centers[0];
    viewer.controls.target.set(x, 4, z); viewer.camera.position.set(x + 18, 34, z - 22); viewer.controls.update();
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  }, courtyardReferences.find(reference => reference.id === 'lizhi'));
  await page.screenshot({ path: join(artifacts, 'courtyard.png'), fullPage: true });
  await page.evaluate(() => window.__CAMPUS_VIEWER__.setView('overview', false));

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator('#viewport canvas')).toBeVisible();
  await expect(page.locator('#view-overview')).toBeInViewport();
  await expect(page.locator('#open-references')).toBeInViewport();
  await expect.poll(() => page.evaluate(() => ({
    width: window.__CAMPUS_VIEWER__.renderer.domElement.clientWidth,
    viewport: document.querySelector('#viewport').clientWidth,
  }))).toEqual({ width: 390, viewport: 390 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'Mobile page must not overflow horizontally');
  await page.locator('#view-gate').click();
  await expect(page.locator('#view-gate')).toHaveAttribute('aria-pressed', 'true');
  await page.locator('#open-references').click();
  await expect(page.locator('#reference-panel')).toBeVisible();
  await page.locator('#close-references').click();
  await expect(page.locator('#reference-panel')).toBeHidden();
  await page.locator('#view-overview').click();
  await expect.poll(() => page.evaluate(preset => {
    const { camera, controls } = window.__CAMPUS_VIEWER__;
    const offset = preset.position.map((value, axis) => (value - preset.target[axis]) * 2.15);
    const radius = Math.hypot(...offset);
    const clamp = Math.min(1, controls.maxDistance / radius);
    const expected = offset.map((value, axis) => preset.target[axis] + value * clamp);
    return Math.hypot(...camera.position.toArray().map((value, axis) => value - expected[axis]));
  }, VIEW_PRESETS.overview), { timeout: 15000 }).toBeLessThan(0.25);
  await page.screenshot({ path: join(artifacts, 'mobile.png'), fullPage: true });
  assert.deepEqual(errors, [], 'Browser must not log errors or fail network requests');

  const report = { passed: true, geometry, libraryCorrection, glb, gltfLoaderRoundTrip: { meshes: reloaded.meshes, vertices: reloaded.vertices, landmarks: reloaded.landmarkIds.length, finite: reloaded.finite, libraryRotation: reloaded.libraryRotation, libraryGlassLocalMeanX: reloaded.libraryGlassLocalMeanX, libraryLocalCenterX: reloaded.libraryLocalCenterX }, references: photos.length, videoFrames: videoFrames.length, textCorrections: referenceSources.length - referenceImages.length, viewportChecks: ['desktop:1440x1000', 'plan:1920x1440', 'mobile:390x844'], screenshots: ['artifacts/overview.png', 'artifacts/mobile.png', 'artifacts/campus-view.png', 'artifacts/plan.png', 'artifacts/library.png', 'artifacts/roam.png', 'artifacts/science.png', 'artifacts/courtyard.png'], model: 'public/models/handan-no1-congtai.glb', browserErrors: errors };
  await writeFile(join(artifacts, 'verification.json'), `${JSON.stringify(report, null, 2)}\n`);
  console.log('PASS: corrected library/annex positions, north-up plan, views, building selection, visibility controls, all references, portable GLB, PNG export, and mobile layout.');
  console.log('Screenshots: artifacts/overview.png, artifacts/mobile.png, artifacts/plan.png');
} catch (error) {
  console.error(error.stack || error);
  if (errors.length) console.error('Browser errors:', JSON.stringify(errors, null, 2));
  process.exitCode = 1;
} finally {
  await browser?.close();
  if (server?.pid) {
    try { process.kill(-server.pid, 'SIGTERM'); } catch { /* Server already stopped. */ }
  }
}
