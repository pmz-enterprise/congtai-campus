import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';
import { createCampus } from './mapped-campus.js';
import { VIEW_PRESETS, RECONSTRUCTION_NOTE } from './campus-data.js';
import { initPhotoUploadModal } from './photo-upload-modal.js';

const $ = id => document.getElementById(id);
const base = import.meta.env.BASE_URL;
const viewport = $('viewport');
const state = { view: 'overview', labels: true, wireframe: false, autoRotate: false };
let sources = [];
let viewer;
let restoreReferenceFocus;
let toastTimer;

function notify(message) {
  document.querySelector('.toast')?.remove();
  clearTimeout(toastTimer);
  const toast = document.createElement('div'); toast.className = 'toast'; toast.setAttribute('role', 'status'); toast.textContent = message;
  document.querySelector('.scene-stage').append(toast);
  toastTimer = setTimeout(() => toast.remove(), 4500);
}

function referenceVisibility(open) {
  const panel = $('reference-panel'); panel.hidden = !open;
  $('open-references').setAttribute('aria-expanded', String(open));
  if (open) { restoreReferenceFocus = document.activeElement; $('close-references').focus(); }
  else restoreReferenceFocus?.focus();
}
$('open-references').addEventListener('click', () => referenceVisibility(true));
$('close-references').addEventListener('click', () => referenceVisibility(false));
$('close-selection').addEventListener('click', () => viewer?.select(null));
document.addEventListener('keydown', event => {
  if (event.key !== 'Escape') return;
  if (document.getElementById('photo-upload-dialog')?.open) return;
  if (!$('reference-panel').hidden) referenceVisibility(false);
  else viewer?.select(null);
});

async function loadReferences() {
  try {
    const responses = await Promise.all(['video-sources.json', 'map-sources.json', 'sources.json', 'corrections.json'].map(file => fetch(`${base}references/${file}`)));
    if (responses.some(response => !response.ok)) throw new Error('参考资料读取失败');
    sources = (await Promise.all(responses.map(response => response.json()))).flat();
    for (const source of sources) {
      const article = document.createElement('article'); article.className = 'reference-card'; article.id = `source-${source.id}`;
      const isVideoFrame = source.sourceType === 'video-frame';
      if (isVideoFrame) {
        article.classList.add('video-reference');
        const badge = document.createElement('span'); badge.className = 'source-tag';
        badge.textContent = source.videoTitle?.includes('沉浸式带你回到') ? '主参考视频' : '建筑参考视频'; article.append(badge);
      }
      if (source.image) {
        const img = document.createElement('img'); img.src = `${base}${source.image.replace(/^\//, '')}`; img.alt = source.title; img.loading = 'lazy'; article.append(img);
      }
      const heading = document.createElement('h3'); heading.textContent = source.title;
      const meta = document.createElement('div'); meta.className = 'source-meta';
      if (isVideoFrame) {
        const timecode = source.timestamp || (Number.isFinite(source.seconds) ? `${Math.floor(source.seconds / 60)}:${String(Math.floor(source.seconds % 60)).padStart(2, '0')}` : '时间码待补充');
        meta.textContent = `${source.videoTitle || source.title} · ${timecode}`;
        meta.dataset.seconds = source.seconds ?? '';
      } else meta.textContent = `${source.publishedAt ? `发布/归档 ${source.publishedAt} · ` : ''}${source.capturedAt ? `实拍 ${source.capturedAt}` : '原始拍摄时间未知或不适用'}`;
      const note = document.createElement('p'); note.textContent = source.note;
      const usage = document.createElement('p'); usage.textContent = source.usage;
      article.append(heading, meta, note, usage);
      if (source.sourceUrl) {
        const link = document.createElement('a'); link.href = source.sourceUrl; link.target = '_blank'; link.rel = 'noopener noreferrer'; link.textContent = '查看来源文章 ↗'; article.append(link);
      }
      if (source.imageUrl) {
        const original = document.createElement('a'); original.href = source.imageUrl; original.target = '_blank'; original.rel = 'noopener noreferrer'; original.textContent = '原图 ↗'; original.style.marginLeft = '14px'; article.append(original);
      } else if (isVideoFrame && source.image) {
        const original = document.createElement('a'); original.href = `${base}${source.image.replace(/^\//, '')}`; original.target = '_blank'; original.rel = 'noopener noreferrer'; original.textContent = '查看关键帧 ↗'; article.append(original);
      }
      $('reference-list').append(article);
    }
  } catch (error) {
    const message = document.createElement('p'); message.textContent = `参考影像暂时无法读取，请刷新后重试。${error.message}`; $('reference-list').append(message);
  }
}

function download(blob, filename) {
  const url = URL.createObjectURL(blob); const anchor = document.createElement('a'); anchor.href = url; anchor.download = filename;
  document.body.append(anchor); anchor.click(); anchor.remove(); setTimeout(() => URL.revokeObjectURL(url), 15000);
}

function createViewer() {
  const scene = new THREE.Scene(); scene.background = new THREE.Color('#cedde5');
  // 主视频是浓绿叶期的清晰日光；远处只保留很轻的空气透视。
  scene.fog = new THREE.Fog('#cedde5', 1500, 3500);
  const camera = new THREE.PerspectiveCamera(38, 1, 0.35, 2400);
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, preserveDrawingBuffer: true, logarithmicDepthBuffer: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.75));
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.outputColorSpace = THREE.SRGBColorSpace; renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 0.95;
  renderer.domElement.setAttribute('aria-label', '根据校园视频与校友记忆复原的邯郸一中丛台老校区');
  viewport.append(renderer.domElement);

  const environmentCanvas = document.createElement('canvas'); environmentCanvas.width = 512; environmentCanvas.height = 256;
  const environmentContext = environmentCanvas.getContext('2d');
  const skyGradient = environmentContext.createLinearGradient(0, 0, 0, 256);
  [[0, '#94b9d3'], [0.44, '#d3e1e8'], [0.5, '#e6e8df'], [0.55, '#aeb49d'], [1, '#858c76']].forEach(([stop, color]) => skyGradient.addColorStop(stop, color));
  environmentContext.fillStyle = skyGradient; environmentContext.fillRect(0, 0, 512, 256);
  const skyTexture = new THREE.CanvasTexture(environmentCanvas); skyTexture.mapping = THREE.EquirectangularReflectionMapping; skyTexture.colorSpace = THREE.SRGBColorSpace;
  const pmrem = new THREE.PMREMGenerator(renderer); const environmentTarget = pmrem.fromEquirectangular(skyTexture);
  scene.environment = environmentTarget.texture; scene.environmentIntensity = 0.32; skyTexture.dispose(); pmrem.dispose();
  const ambient = new THREE.HemisphereLight('#dceaf5', '#74785c', 1.15); scene.add(ambient);
  const sun = new THREE.DirectionalLight('#fff8ec', 2.65); sun.castShadow = true; sun.position.set(-130, 190, -110);
  Object.assign(sun.shadow.camera, { left: -200, right: 200, top: 200, bottom: -200, near: 1, far: 600 });
  sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -0.0002; sun.shadow.normalBias = 0.15; sun.shadow.radius = 2; sun.target.position.set(0, 0, 0); scene.add(sun, sun.target);

  const { model, landmarks } = createCampus(); scene.add(model);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(3000, 3000), new THREE.MeshStandardMaterial({ color: '#c2c5b7', roughness: 1 }));
  floor.rotation.x = -Math.PI / 2; floor.position.y = -4; floor.receiveShadow = true; scene.add(floor);

  const controls = new OrbitControls(camera, renderer.domElement); controls.enableDamping = true; controls.dampingFactor = 0.07;
  controls.minDistance = 6; controls.maxDistance = 2000; controls.maxPolarAngle = Math.PI / 2 - 0.025;
  controls.autoRotateSpeed = 0.55; controls.screenSpacePanning = true; controls.listenToKeyEvents(viewport);
  controls.mouseButtons = { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN };

  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let cameraTransition = null;
  const desktopView = key => {
    const preset = VIEW_PRESETS[key]; const position = new THREE.Vector3(...preset.position); const target = new THREE.Vector3(...preset.target);
    // 窄屏提高相机距离以容纳整个底座；近景保持可辨认比例。
    if (viewport.clientWidth / viewport.clientHeight < 0.8 && (key === 'overview' || key === 'top')) position.sub(target).multiplyScalar(2.15).add(target);
    return { position, target };
  };
  function setView(key, animate = true) {
    if (!VIEW_PRESETS[key]) return;
    state.view = key; controls.autoRotate = false; state.autoRotate = false;
    $('toggle-rotate').setAttribute('aria-pressed', 'false');
    document.querySelectorAll('[data-view]').forEach(button => { const active = button.dataset.view === key; button.classList.toggle('is-active', active); button.setAttribute('aria-pressed', String(active)); });
    const { position, target } = desktopView(key);
    if (animate && !reduceMotion) cameraTransition = { start: performance.now(), fromPosition: camera.position.clone(), fromTarget: controls.target.clone(), position, target };
    else { cameraTransition = null; camera.position.copy(position); controls.target.copy(target); controls.update(); }
  }
  controls.addEventListener('start', () => { cameraTransition = null; });

  const selector = new THREE.BoxHelper(new THREE.Object3D(), '#bc7049'); selector.material.depthTest = false; selector.material.transparent = true; selector.material.opacity = 0.75;
  selector.visible = false; selector.renderOrder = 10; scene.add(selector);
  let selected = null;
  function select(object) {
    selected = object; $('selection-panel').hidden = !object; selector.visible = !!object;
    if (!object) return;
    selector.setFromObject(object); selector.visible = !state.wireframe;
    $('selection-title').textContent = object.userData.title;
    $('selection-description').textContent = object.userData.description;
    $('selection-confidence').textContent = `${object.userData.confidence}。参考视频、照片与校友记忆，未见细节仍待补充。`;
    if ($('selection-upload-btn')) $('selection-upload-btn').dataset.uploadArea = object.userData.title || '';
    document.querySelectorAll('[data-landmark]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.landmark === object.userData.id)));
  }

  const labels = landmarks.map(object => {
    const bounds = new THREE.Box3().setFromObject(object); const anchor = bounds.getCenter(new THREE.Vector3()); anchor.y = bounds.max.y + 2.5;
    const label = document.createElement('button'); label.className = `building-label ${object.userData.kind === 'inferred' ? 'is-inferred' : ''}`;
    label.dataset.landmark = object.userData.id; label.textContent = object.userData.title; label.setAttribute('aria-label', `查看${object.userData.title}的复原依据`); label.setAttribute('aria-pressed', 'false');
    Object.assign(label.style, { position: 'absolute', zIndex: 1, transform: 'translate(-50%, -100%)' });
    label.addEventListener('pointerdown', event => event.stopPropagation()); label.addEventListener('click', event => { event.stopPropagation(); select(object); });
    viewport.append(label); return { element: label, anchor };
  });
  const projection = new THREE.Vector3();
  function updateLabels() {
    const width = viewport.clientWidth, height = viewport.clientHeight;
    const placed = [];
    labels.forEach(({ element, anchor }) => {
      projection.copy(anchor).project(camera);
      let visible = state.labels && projection.z > -1 && projection.z < 1 && Math.abs(projection.x) < 0.94 && Math.abs(projection.y) < 0.9;
      const x = (projection.x * 0.5 + 0.5) * width, y = (-projection.y * 0.5 + 0.5) * height;
      const labelWidth = element.offsetWidth || 100;
      const rectangle = { left: x - labelWidth / 2, right: x + labelWidth / 2, top: y - 27, bottom: y + 3 };
      if (visible && placed.some(other => rectangle.left < other.right && rectangle.right > other.left && rectangle.top < other.bottom && rectangle.bottom > other.top)) visible = false;
      if (visible) placed.push(rectangle);
      element.hidden = !visible;
      if (visible) { element.style.left = `${(projection.x * 0.5 + 0.5) * width}px`; element.style.top = `${(-projection.y * 0.5 + 0.5) * height}px`; }
    });
  }

  const raycaster = new THREE.Raycaster(); const pointer = new THREE.Vector2(); let pointerStart;
  renderer.domElement.addEventListener('pointerdown', event => { pointerStart = { x: event.clientX, y: event.clientY }; });
  renderer.domElement.addEventListener('pointerup', event => {
    if (!pointerStart || Math.hypot(event.clientX - pointerStart.x, event.clientY - pointerStart.y) > 6 || event.button !== 0) return;
    const rect = renderer.domElement.getBoundingClientRect(); pointer.set((event.clientX - rect.left) / rect.width * 2 - 1, -(event.clientY - rect.top) / rect.height * 2 + 1);
    raycaster.setFromCamera(pointer, camera); const hit = raycaster.intersectObjects(landmarks, true)[0];
    let object = hit?.object;
    while (object && !landmarks.includes(object)) object = object.parent;
    select(object || null);
  });

  const materials = new Set(); model.traverse(obj => { if (obj.isMesh) (Array.isArray(obj.material) ? obj.material : [obj.material]).forEach(mat => materials.add(mat)); });
  function setWireframe(enabled) {
    state.wireframe = enabled; materials.forEach(mat => { mat.wireframe = enabled; });
    selector.visible = !!selected && !enabled; $('toggle-wireframe').setAttribute('aria-pressed', String(enabled));
  }
  document.querySelectorAll('[data-view]').forEach(button => button.addEventListener('click', () => setView(button.dataset.view)));
  $('toggle-rotate').addEventListener('click', () => { state.autoRotate = !state.autoRotate; controls.autoRotate = state.autoRotate; $('toggle-rotate').setAttribute('aria-pressed', String(state.autoRotate)); });
  $('toggle-labels').addEventListener('click', () => { state.labels = !state.labels; $('toggle-labels').setAttribute('aria-pressed', String(state.labels)); updateLabels(); });
  $('toggle-wireframe').addEventListener('click', () => setWireframe(!state.wireframe));

  async function exportGlbBuffer() {
    // 线框是查看模式；导出的材质始终保留建筑原色。
    const wireframe = state.wireframe; setWireframe(false);
    try { return await new GLTFExporter().parseAsync(model, { binary: true, onlyVisible: true, maxTextureSize: 1024 }); }
    finally { setWireframe(wireframe); }
  }
  $('export-glb').addEventListener('click', async () => {
    const button = $('export-glb'); button.disabled = true; $('status-text').textContent = '正在打包模型…';
    try {
      const buffer = await exportGlbBuffer(); download(new Blob([buffer], { type: 'model/gltf-binary' }), 'handan-no1-congtai.glb');
      notify('模型已导出，可在 Blender 等 3D 软件中打开。');
    } catch (error) { console.error('模型导出失败', error); notify(`导出失败：${error.message}`); }
    finally { button.disabled = false; $('status-text').textContent = '校园漫游 · 可交互'; }
  });
  $('export-png').addEventListener('click', () => {
    renderer.render(scene, camera);
    // 截图附带概念复原说明，避免单张截图脱离网页后被当成测绘成果。
    const canvas = document.createElement('canvas'); canvas.width = renderer.domElement.width; canvas.height = renderer.domElement.height;
    const ctx = canvas.getContext('2d'); ctx.drawImage(renderer.domElement, 0, 0);
    const fontSize = Math.max(12, Math.round(canvas.width / 85)); const pad = fontSize * 1.4;
    ctx.fillStyle = '#f7f8eedb'; ctx.fillRect(0, canvas.height - fontSize * 4.5, canvas.width, fontSize * 4.5);
    ctx.fillStyle = '#344b36'; ctx.font = `500 ${fontSize * 1.2}px sans-serif`; ctx.fillText('重返一中 · 丛台老校区', pad, canvas.height - fontSize * 2.5);
    ctx.fillStyle = '#79806e'; ctx.font = `${fontSize * 0.8}px sans-serif`; ctx.fillText('参考校园视频、照片与校友记忆；未见细节仍有估算。', pad, canvas.height - fontSize * 1.1);
    canvas.toBlob(blob => { if (blob) download(blob, 'congtai-campus.png'); else notify('当前浏览器无法生成图片，请重试。'); }, 'image/png');
  });

  function resize() {
    const width = viewport.clientWidth, height = viewport.clientHeight;
    renderer.setSize(width, height); camera.aspect = width / height; camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(viewport); resize(); setView('overview', false);
  const clock = new THREE.Clock();
  function frame(time) {
    requestAnimationFrame(frame);
    if (cameraTransition) {
      const t = Math.min(1, (time - cameraTransition.start) / 1100); const ease = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
      camera.position.lerpVectors(cameraTransition.fromPosition, cameraTransition.position, ease); controls.target.lerpVectors(cameraTransition.fromTarget, cameraTransition.target, ease);
      if (t === 1) cameraTransition = null;
    }
    controls.update(Math.min(clock.getDelta(), 0.05)); renderer.render(scene, camera); updateLabels();
  }
  requestAnimationFrame(frame);
  renderer.domElement.addEventListener('webglcontextlost', event => { event.preventDefault(); notify('图形上下文中断，请刷新页面恢复模型。'); });
  let triangleCount = 0; model.traverse(obj => { if (obj.isMesh) triangleCount += (obj.geometry.index?.count ?? obj.geometry.attributes.position.count) / 3; });
  $('object-count').textContent = `${landmarks.length} 处建筑与场地`;
  $('status-text').textContent = '校园漫游 · 可交互'; $('loading').hidden = true;
  scene.userData.note = RECONSTRUCTION_NOTE;
  return { scene, camera, controls, model, landmarks, renderer, setView, select, exportGlbBuffer, getState: () => ({ ...state, triangleCount: Math.round(triangleCount), drawCalls: renderer.info.render.calls }) };
}

async function start() {
  initPhotoUploadModal({ pageName: 'index', autoOpen: true });
  await loadReferences();
  try { viewer = createViewer(); window.__CAMPUS_VIEWER__ = viewer; }
  catch (error) {
    console.error('3D 场景初始化失败', error); $('loading').hidden = true; $('webgl-error').hidden = false; $('status-text').textContent = '3D 暂不可用';
    document.querySelectorAll('[data-view], #export-glb, #export-png, #toggle-rotate, #toggle-labels, #toggle-wireframe').forEach(button => { button.disabled = true; });
  }
}
start();
