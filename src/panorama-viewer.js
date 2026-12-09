import * as THREE from 'three';
import { resolveAppUrl, resolveDeepUrls } from './base-url.js';

const $ = id => document.getElementById(id);
const viewport = $('panorama-viewport');
const FACE_ORDER = ['f', 'r', 'b', 'l', 'u', 'd'];
// Each sequence is image top-left, top-right, bottom-right, bottom-left.
// The original krpano cube edges are retained, including the up/down rotations.
// Local yaw=0 looks along -Z; positive yaw turns right. No campus north is inferred.
const FACE_CORNERS = {
  f: [-1, 1, -1, 1, 1, -1, 1, -1, -1, -1, -1, -1],
  r: [1, 1, -1, 1, 1, 1, 1, -1, 1, 1, -1, -1],
  b: [1, 1, 1, -1, 1, 1, -1, -1, 1, 1, -1, 1],
  l: [-1, 1, 1, -1, 1, -1, -1, -1, -1, -1, -1, 1],
  u: [-1, 1, 1, 1, 1, 1, 1, 1, -1, -1, 1, -1],
  d: [-1, -1, -1, 1, -1, -1, 1, -1, 1, -1, -1, 1],
};
const state = { sceneId: null, index: -1, yaw: 0, pitch: 0, fov: 90, loading: false, loadedFaceCount: 0 };
const query = new URLSearchParams(location.search);
let renderer, camera, scene, manifest, cube, requestId = 0, pointerStart, pinch;
const pointers = new Map();

function number(value, fallback) {
  const parsed = Number.parseFloat(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function updateView() {
  state.pitch = THREE.MathUtils.clamp(state.pitch, -89.95, 89.95);
  state.fov = THREE.MathUtils.clamp(state.fov, 40, 105);
  state.yaw = ((state.yaw + 180) % 360 + 360) % 360 - 180;
  const yaw = THREE.MathUtils.degToRad(state.yaw);
  const pitch = THREE.MathUtils.degToRad(state.pitch);
  camera.fov = state.fov;
  camera.updateProjectionMatrix();
  camera.lookAt(Math.sin(yaw) * Math.cos(pitch), -Math.sin(pitch), -Math.cos(yaw) * Math.cos(pitch));
  renderer.render(scene, camera);
}

function setView(yaw = 0, pitch = 0, fov = 90) {
  Object.assign(state, { yaw, pitch, fov });
  updateView();
}

function rememberView() {
  const parameters = new URLSearchParams();
  parameters.set('scene', state.sceneId);
  if (Math.abs(state.yaw) > .05) parameters.set('yaw', state.yaw.toFixed(1));
  if (Math.abs(state.pitch) > .05) parameters.set('pitch', state.pitch.toFixed(1));
  if (Math.abs(state.fov - 90) > .05) parameters.set('fov', state.fov.toFixed(1));
  history.replaceState(null, '', `${location.pathname}?${parameters}`);
}

function disposeCube(group) {
  group?.traverse(object => {
    if (!object.isMesh) return;
    object.geometry.dispose();
    object.material.map?.dispose();
    object.material.dispose();
  });
}

async function loadScene(id, initialView) {
  const entry = manifest.scenes.find(item => item.id === id) ?? manifest.scenes[0];
  const generation = ++requestId;
  state.loading = true;
  $('panorama-loading').hidden = false;
  $('panorama-error').hidden = true;
  $('panorama-scenes').value = entry.id;
  const textureLoader = new THREE.TextureLoader();
  const results = await Promise.allSettled(FACE_ORDER.map(face => textureLoader.loadAsync(entry.faces[face].url)));
  if (generation !== requestId) {
    for (const result of results) if (result.status === 'fulfilled') result.value.dispose();
    return;
  }
  const failure = results.find(result => result.status === 'rejected');
  if (failure) {
    for (const result of results) if (result.status === 'fulfilled') result.value.dispose();
    state.loading = false;
    $('panorama-loading').hidden = true;
    $('panorama-error').hidden = false;
    $('panorama-error-message').textContent = '图片暂时未能加载，请重新加载或选择其他场景。';
    return;
  }
  const next = new THREE.Group();
  next.name = `panorama-${entry.id}`;
  FACE_ORDER.forEach((face, index) => {
    const texture = results[index].value;
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(FACE_CORNERS[face], 3));
    geometry.setAttribute('uv', new THREE.Float32BufferAttribute([0, 1, 1, 1, 1, 0, 0, 0], 2));
    geometry.setIndex([0, 2, 1, 0, 3, 2]);
    const mesh = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ map: texture, side: THREE.DoubleSide, toneMapped: false }));
    mesh.name = `krpano-face-${face}`;
    mesh.userData = { face, sourceSha256: entry.faces[face].sourceSha256, originalFaceOrientation: true };
    next.add(mesh);
  });
  if (cube) { scene.remove(cube); disposeCube(cube); }
  cube = next;
  scene.add(cube);
  state.sceneId = entry.id;
  state.index = manifest.scenes.indexOf(entry);
  state.loadedFaceCount = 6;
  state.loading = false;
  const view = initialView ?? { yaw: number(entry.sourceView?.hlookat, 0), pitch: number(entry.sourceView?.vlookat, 0), fov: 90 };
  setView(view.yaw, view.pitch, view.fov);
  $('panorama-title').textContent = entry.title;
  $('panorama-position').textContent = `场景 ${String(entry.index).padStart(2, '0')} / ${manifest.scenes.length} · 原站名称`;
  $('panorama-status').textContent = '公开原景 · 目录顺序不表示连通';
  for (const button of $('panorama-scene-list').children) button.setAttribute('aria-pressed', String(button.dataset.scene === entry.id));
  $('panorama-loading').hidden = true;
  rememberView();
}

function navigate(offset) {
  const index = (state.index + offset + manifest.scenes.length) % manifest.scenes.length;
  return loadScene(manifest.scenes[index].id);
}

function resetView() {
  const entry = manifest.scenes[state.index];
  setView(number(entry?.sourceView?.hlookat, 0), number(entry?.sourceView?.vlookat, 0), 90);
  rememberView();
}

function resize() {
  const rect = viewport.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  renderer.setSize(rect.width, rect.height);
  camera.aspect = rect.width / rect.height;
  camera.updateProjectionMatrix();
  renderer.render(scene, camera);
}

function setupInput() {
  const canvas = renderer.domElement;
  canvas.tabIndex = 0;
  canvas.setAttribute('aria-label', '校园全景。拖动环视，方向键转动，加减号缩放。');
  canvas.addEventListener('pointerdown', event => {
    if (event.pointerType === 'mouse' && event.button !== 0) return;
    canvas.focus({ preventScroll: true });
    canvas.setPointerCapture(event.pointerId);
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    pointerStart = { x: event.clientX, y: event.clientY, yaw: state.yaw, pitch: state.pitch };
    canvas.classList.add('is-dragging');
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinch = { distance: Math.hypot(a.x - b.x, a.y - b.y), fov: state.fov };
    }
  });
  canvas.addEventListener('pointermove', event => {
    if (!pointers.has(event.pointerId)) return;
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointers.size === 2 && pinch) {
      const [a, b] = [...pointers.values()];
      state.fov = pinch.fov * pinch.distance / Math.max(10, Math.hypot(a.x - b.x, a.y - b.y));
    } else if (pointerStart) {
      const scale = state.fov / canvas.clientHeight;
      state.yaw = pointerStart.yaw - (event.clientX - pointerStart.x) * scale;
      state.pitch = pointerStart.pitch + (event.clientY - pointerStart.y) * scale;
    }
    updateView();
  });
  const finish = event => {
    pointers.delete(event.pointerId);
    pinch = null;
    if (!pointers.size) { pointerStart = null; canvas.classList.remove('is-dragging'); rememberView(); }
    else {
      const remaining = [...pointers.values()][0];
      pointerStart = { ...remaining, yaw: state.yaw, pitch: state.pitch };
    }
  };
  canvas.addEventListener('pointerup', finish);
  canvas.addEventListener('pointercancel', finish);
  canvas.addEventListener('wheel', event => {
    event.preventDefault();
    state.fov += Math.sign(event.deltaY) * 4;
    updateView(); rememberView();
  }, { passive: false });
  canvas.addEventListener('keydown', event => {
    const actions = { ArrowLeft: () => state.yaw -= 6, ArrowRight: () => state.yaw += 6,
      ArrowUp: () => state.pitch -= 6, ArrowDown: () => state.pitch += 6,
      '+': () => state.fov -= 5, '=': () => state.fov -= 5, '-': () => state.fov += 5 };
    if (event.key === 'Home') { event.preventDefault(); resetView(); return; }
    if (!actions[event.key]) return;
    event.preventDefault(); actions[event.key](); updateView(); rememberView();
  });
  $('panorama-scenes').addEventListener('change', event => loadScene(event.target.value));
  $('panorama-previous').addEventListener('click', () => navigate(-1));
  $('panorama-next').addEventListener('click', () => navigate(1));
  $('panorama-reset').addEventListener('click', resetView);
  $('panorama-zoom-in').addEventListener('click', () => { state.fov -= 8; updateView(); rememberView(); });
  $('panorama-zoom-out').addEventListener('click', () => { state.fov += 8; updateView(); rememberView(); });
  $('panorama-retry').addEventListener('click', () => loadScene($('panorama-scenes').value));
  $('panorama-fullscreen').addEventListener('click', async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await viewport.requestFullscreen();
    } catch { $('panorama-status').textContent = '可继续拖动查看；当前浏览器未开启全屏。'; }
  });
}

async function init() {
  try {
    renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.NoToneMapping;
    viewport.prepend(renderer.domElement);
    scene = new THREE.Scene();
    camera = new THREE.PerspectiveCamera(90, 1, .05, 10);
    const response = await fetch(resolveAppUrl('/reconstruction/panorama/manifest.json'));
    if (!response.ok) throw new Error('Scene manifest unavailable');
    manifest = resolveDeepUrls(await response.json());
    if (!manifest.scenes?.length) throw new Error('Scene manifest is empty');
    $('panorama-count').textContent = `${manifest.scenes.length}处`;
    $('panorama-scenes').replaceChildren();
    for (const entry of manifest.scenes) {
      const option = document.createElement('option');
      option.value = entry.id; option.textContent = `${String(entry.index).padStart(2, '0')} · ${entry.title}`;
      $('panorama-scenes').append(option);
      const button = document.createElement('button'); button.type = 'button'; button.dataset.scene = entry.id;
      const image = document.createElement('img'); image.src = entry.thumbnail; image.alt = ''; image.loading = 'lazy';
      const label = document.createElement('span');
      const index = document.createElement('small'); index.textContent = `场景 ${String(entry.index).padStart(2, '0')}`;
      label.append(index, document.createTextNode(entry.title)); button.append(image, label);
      button.addEventListener('click', () => loadScene(entry.id));
      $('panorama-scene-list').append(button);
    }
    for (const id of ['panorama-scenes', 'panorama-previous', 'panorama-next']) $(id).disabled = false;
    setupInput();
    new ResizeObserver(resize).observe(viewport);
    resize();
    window.__PANORAMA_VIEWER__ = { renderer, camera, scene, manifest, loadScene, setView, resetView,
      getState: () => ({ ...state }), faceCorners: FACE_CORNERS };
    await loadScene(query.get('scene'), { yaw: number(query.get('yaw'), 0), pitch: number(query.get('pitch'), 0), fov: number(query.get('fov'), 90) });
  } catch (error) {
    $('panorama-loading').hidden = true;
    $('panorama-error').hidden = false;
    $('panorama-error-message').textContent = '当前浏览器未能打开全景。可以重新加载，或通过原始来源查看。';
    console.warn('Panorama could not be initialized:', error.message);
  }
}

init();
