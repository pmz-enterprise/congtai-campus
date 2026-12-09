import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { PLYLoader } from 'three/addons/loaders/PLYLoader.js';
import { resolveAppUrl, resolveDeepUrls } from './base-url.js';

const $ = id => document.getElementById(id);
const viewport = $('detail-viewport');
const scene = new THREE.Scene(); scene.background = new THREE.Color('#eeeee7');
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(2, devicePixelRatio)); renderer.outputColorSpace = THREE.SRGBColorSpace;
viewport.prepend(renderer.domElement);
const camera = new THREE.PerspectiveCamera(50, 1, .01, 10000);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true; controls.dampingFactor = .08;
const state = { dataset: null, representation: 'mesh', pose: false, mix: 1, loading: false };
let catalog, root, context, cube, candidate, generation = 0, contextGeneration = 0, candidateGeneration = 0, bounds, poseData;

function dispose(object) {
  object?.traverse(node => {
    node.geometry?.dispose();
    for (const material of [node.material].flat().filter(Boolean)) {
      material.map?.dispose(); material.dispose();
    }
  });
}

function matrix(rows) {
  return new THREE.Matrix4().set(rows[0][0], rows[0][1], rows[0][2], 0, rows[1][0], rows[1][1], rows[1][2], 0,
    rows[2][0], rows[2][1], rows[2][2], 0, 0, 0, 0, 1);
}

function reset() {
  state.pose = false; state.mix = 1; $('detail-mix').value = '1';
  if (cube) cube.visible = false;
  if (!bounds) return;
  const entry = catalog.datasets.find(d => d.id === state.dataset);
  const center = bounds.getCenter(new THREE.Vector3());
  const radius = bounds.getBoundingSphere(new THREE.Sphere()).radius;
  camera.up.fromArray(entry.up ?? [0, 1, 0]);
  let direction = new THREE.Vector3(...(entry.viewDirection ?? [1, .8, 1]));
  if (entry.referenceCamera) direction.fromArray(entry.referenceCamera.position ?? entry.referenceCamera.center).sub(center);
  const limitingFov = Math.min(THREE.MathUtils.degToRad(camera.fov), 2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2) * camera.aspect));
  camera.position.copy(center).addScaledVector(direction.normalize(), radius / Math.sin(limitingFov / 2) * 1.1);
  controls.target.copy(center); controls.minDistance = Math.max(.01, radius * .002); controls.maxDistance = radius * 12;
  controls.update(); setMix();
}

function setMix() {
  state.mix = Number($('detail-mix').value);
  const opacity = state.pose && cube ? state.mix : 1;
  root?.traverse(node => {
    if (!node.material) return;
    for (const material of [node.material].flat()) { material.transparent = opacity < 1; material.opacity = opacity; material.depthWrite = opacity > .5; }
  });
}

async function loadContext(entry) {
  const request = ++contextGeneration;
  if (context) { scene.remove(context); dispose(context); context = null; }
  if (state.dataset !== entry.id || !$('detail-context').checked || entry.coordinateFrame !== 'campus') return;
  const [{ createStructureBuildings }, frame] = await Promise.all([import('./structure-buildings.js'), fetch(resolveAppUrl('/reconstruction/structure/frame.json'), { cache: 'no-store' }).then(response => response.json()).then(resolveDeepUrls)]);
  if (request !== contextGeneration || state.dataset !== entry.id || !$('detail-context').checked) return;
  context = createStructureBuildings(frame.objects.filter(object => object.id === 'boxue'), { edges: false });
  context.traverse(node => { if (node.isMesh) { node.material = new THREE.MeshBasicMaterial({ color: '#ca6545', wireframe: true, transparent: true, opacity: .5 }); } });
  scene.add(context);
}

async function loadCandidate(entry) {
  const request = ++candidateGeneration;
  if (candidate) { scene.remove(candidate); dispose(candidate); candidate = null; }
  if (state.dataset !== entry.id || !$('detail-candidate').checked || !entry.candidateMesh) return;
  const result = (await new GLTFLoader().loadAsync(entry.candidateMesh)).scene;
  if (request !== candidateGeneration || state.dataset !== entry.id || !$('detail-candidate').checked) { dispose(result); return; }
  result.name = 'source-constrained-canopy-candidate';
  result.userData = { measuredScan: false, panoramaPoseAccepted: false, sourceData: entry.candidateSource };
  result.traverse(node => { if (node.isMesh) node.material = new THREE.MeshBasicMaterial({ color: '#b67d57', side: THREE.DoubleSide }); });
  candidate = result; scene.add(candidate);
}

async function createRegisteredPanorama(entry) {
  const request = generation;
  if (cube) { scene.remove(cube); dispose(cube); cube = null; }
  poseData = entry.panoramaPose;
  $('detail-panorama-controls').hidden = !poseData?.accepted;
  if (!poseData?.accepted) return;
  const pano = resolveDeepUrls(await (await fetch(resolveAppUrl('/reconstruction/panorama/manifest.json'))).json());
  const source = pano.scenes.find(s => s.id === poseData.sceneId);
  if (!source) return;
  // Camera cube convention: native f points +Z and pixel y points down.
  const corners = {
    f: [-1, -1, 1, 1, -1, 1, 1, 1, 1, -1, 1, 1],
    r: [1, -1, 1, 1, -1, -1, 1, 1, -1, 1, 1, 1],
    b: [1, -1, -1, -1, -1, -1, -1, 1, -1, 1, 1, -1],
    l: [-1, -1, -1, -1, -1, 1, -1, 1, 1, -1, 1, -1],
    u: [-1, -1, -1, 1, -1, -1, 1, -1, 1, -1, -1, 1],
    d: [-1, 1, 1, 1, 1, 1, 1, 1, -1, -1, 1, -1],
  };
  const result = new THREE.Group(); result.name = 'registered-source-panorama';
  for (const face of ['f', 'r', 'b', 'l', 'u', 'd']) {
    const texture = await new THREE.TextureLoader().loadAsync(source.faces[face].url);
    texture.colorSpace = THREE.SRGBColorSpace;
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(corners[face], 3));
    geometry.setAttribute('uv', new THREE.Float32BufferAttribute([0, 1, 1, 1, 1, 0, 0, 0], 2));
    geometry.setIndex([0, 1, 2, 0, 2, 3]);
    result.add(new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ map: texture, side: THREE.DoubleSide, depthWrite: false })));
  }
  if (request !== generation || state.dataset !== entry.id) { dispose(result); return; }
  result.position.fromArray(poseData.center);
  result.quaternion.setFromRotationMatrix(matrix(poseData.cameraToWorld));
  result.scale.setScalar(bounds.getBoundingSphere(new THREE.Sphere()).radius * 20);
  result.visible = false; cube = result; scene.add(cube);
}

function enterPose() {
  if (!poseData?.accepted || !cube) return;
  const rotation = matrix(poseData.cameraToWorld);
  const direction = new THREE.Vector3(0, 0, -1).applyMatrix4(rotation); // Back face looks toward the garden route.
  camera.position.fromArray(poseData.center);
  camera.up.set(0, -1, 0).applyMatrix4(rotation);
  controls.target.copy(camera.position).addScaledVector(direction, Math.max(.1, bounds.getBoundingSphere(new THREE.Sphere()).radius * .3));
  state.pose = true; cube.visible = true; controls.minDistance = .0001;
  controls.update(); setMix();
}

function sourceCamera() {
  const entry = catalog.datasets.find(d => d.id === state.dataset), reference = entry.referenceCamera;
  if (!reference) return;
  state.pose = false; if (cube) cube.visible = false; setMix();
  camera.position.fromArray(reference.position ?? reference.center);
  camera.up.fromArray(reference.up ?? entry.up ?? [0, 1, 0]);
  if (reference.target) controls.target.fromArray(reference.target);
  else if (reference.worldToCamera) controls.target.copy(camera.position).add(new THREE.Vector3(...reference.worldToCamera[2].slice(0, 3)));
  camera.fov = reference.verticalFov ?? reference.verticalFovDegrees ?? 50; camera.updateProjectionMatrix();
  controls.minDistance = .001; controls.update();
}

function info(entry, stats) {
  $('detail-title').textContent = entry.title;
  $('detail-frame').textContent = entry.coordinateFrame === 'campus' ? '已通过局部—全校对齐 · 米制尺度仍约±15%' : '独立局部坐标 · 尚未放入全校，不混用位置';
  $('detail-context').disabled = entry.coordinateFrame !== 'campus';
  $('detail-candidate-control').hidden = !entry.candidateMesh;
  $('detail-source-camera').hidden = !entry.referenceCamera;
  if ($('detail-context').disabled) $('detail-context').checked = false;
  $('detail-stats').textContent = `${stats.points.toLocaleString('zh-CN')} 个顶点${stats.triangles ? ` · ${stats.triangles.toLocaleString('zh-CN')} 个三角面` : ''}。${entry.summary ?? ''}`;
  $('detail-download').href = entry[state.representation];
  $('detail-evidence').replaceChildren(); $('detail-limits').replaceChildren();
  for (const text of entry.evidenceNotes ?? []) { const p = document.createElement('p'); p.textContent = text; $('detail-evidence').append(p); }
  for (const source of entry.links ?? []) { const a = document.createElement('a'); a.href = source.url; a.textContent = source.title; a.target = '_blank'; a.rel = 'noopener'; $('detail-evidence').append(a); }
  for (const text of entry.limitations ?? []) { const p = document.createElement('p'); p.textContent = text; $('detail-limits').append(p); }
}

async function load(id, representation = state.representation) {
  const entry = catalog.datasets.find(dataset => dataset.id === id) ?? catalog.datasets[0];
  if (!entry) throw new Error('局部资料尚未发布');
  const request = ++generation; state.loading = true; $('detail-status').textContent = '正在载入实际重建…'; $('detail-error').hidden = true;
  state.dataset = entry.id; state.representation = entry[representation] ? representation : 'points';
  ++contextGeneration; ++candidateGeneration;
  if (context) { scene.remove(context); dispose(context); context = null; }
  $('detail-candidate').checked = false;
  if (candidate) { scene.remove(candidate); dispose(candidate); candidate = null; }
  $('detail-dataset').value = entry.id;
  $('detail-mesh').disabled = !entry.mesh; $('detail-points').disabled = !entry.points;
  for (const kind of ['mesh', 'points']) $(`detail-${kind}`).setAttribute('aria-pressed', String(state.representation === kind));
  let next;
  if (state.representation === 'mesh') {
    next = (await new GLTFLoader().loadAsync(entry.mesh)).scene;
    next.traverse(node => {
      if (!node.isMesh) return;
      node.material = new THREE.MeshBasicMaterial({ vertexColors: node.geometry.hasAttribute('color'), color: node.geometry.hasAttribute('color') ? '#ffffff' : '#c7c6bb', side: THREE.DoubleSide });
    });
  } else {
    const geometry = await new PLYLoader().loadAsync(entry.points);
    const box = new THREE.Box3().setFromBufferAttribute(geometry.getAttribute('position'));
    const size = entry.coordinateFrame === 'campus' ? .07 : box.getSize(new THREE.Vector3()).length() * .0006;
    next = new THREE.Points(geometry, new THREE.PointsMaterial({ size, sizeAttenuation: true, vertexColors: true }));
  }
  if (request !== generation) { dispose(next); return; }
  if (root) { scene.remove(root); dispose(root); }
  root = next; scene.add(root); root.updateMatrixWorld(true);
  bounds = entry.bounds ? new THREE.Box3(new THREE.Vector3(...entry.bounds.min), new THREE.Vector3(...entry.bounds.max)) : new THREE.Box3().setFromObject(root);
  const stats = { points: 0, triangles: 0 };
  root.traverse(node => { if (!node.geometry) return; stats.points += node.geometry.attributes.position?.count ?? 0; if (node.isMesh) stats.triangles += (node.geometry.index?.count ?? node.geometry.attributes.position.count) / 3; });
  info(entry, stats); reset(); await loadContext(entry);
  if (request !== generation) return;
  await createRegisteredPanorama(entry);
  if (request !== generation) return;
  state.loading = false; $('detail-status').textContent = '实际观测表面 · 遮挡保持开放';
  history.replaceState(null, '', `?dataset=${entry.id}`);
}

function resize() {
  const rect = viewport.getBoundingClientRect(); renderer.setSize(rect.width, rect.height);
  camera.aspect = rect.width / rect.height; camera.updateProjectionMatrix();
}

async function init() {
  catalog = resolveDeepUrls(await (await fetch(resolveAppUrl('/reconstruction/detailed/index.json'), { cache: 'no-store' })).json());
  for (const entry of catalog.datasets) { const option = document.createElement('option'); option.value = entry.id; option.textContent = entry.title; $('detail-dataset').append(option); }
  const run = operation => operation.catch(error => { state.loading = false; $('detail-error').hidden = false; $('detail-error').textContent = `未能载入：${error.message}`; $('detail-status').textContent = '载入未完成'; console.error(error); });
  $('detail-dataset').addEventListener('change', event => run(load(event.target.value)));
  for (const kind of ['mesh', 'points']) $(`detail-${kind}`).addEventListener('click', () => run(load(state.dataset, kind)));
  $('detail-context').addEventListener('change', () => run(loadContext(catalog.datasets.find(entry => entry.id === state.dataset))));
  $('detail-candidate').addEventListener('change', () => run(loadCandidate(catalog.datasets.find(entry => entry.id === state.dataset))));
  $('detail-reset').addEventListener('click', reset); $('detail-pose').addEventListener('click', enterPose); $('detail-mix').addEventListener('input', setMix);
  $('detail-source-camera').addEventListener('click', sourceCamera);
  new ResizeObserver(resize).observe(viewport); resize();
  renderer.setAnimationLoop(() => { controls.update(); renderer.render(scene, camera); });
  window.__DETAIL_VIEWER__ = { scene, camera, controls, renderer, state, load, reset,
    get root() { return root; }, get context() { return context; }, get candidate() { return candidate; }, get bounds() { return bounds; }, get catalog() { return catalog; } };
  await run(load(new URLSearchParams(location.search).get('dataset')));
}

init().catch(error => { $('detail-error').hidden = false; $('detail-error').textContent = error.message; console.error(error); });
