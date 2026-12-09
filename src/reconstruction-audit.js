import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { PLYLoader } from 'three/addons/loaders/PLYLoader.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { resolveAppUrl } from './base-url.js';

const $ = selector => document.querySelector(selector);
const failureStates = new Set(['degenerate_model', 'no_model', 'error', 'process_failed', 'process_timeout', 'insufficient_frames']);
const confidenceLabels = { high: '画面可辨', medium: '有局部线索', low: '位置待核实', none: '尚未定位', unknown: '尚未定位', 'user-confirmed': '用户已确认' };
const reasonLabels = { no_or_insufficient_shared_registered_source_frames: '没有足够的共同注册原帧，暂不能对齐。', insufficient_shared_registered_frames: '共同注册帧不足。' };
let catalog, selected, filtered = [], cloudViewer, cloudRequest = 0;

function time(seconds) {
  const value = Number(seconds) || 0;
  return `${String(Math.floor(value / 60)).padStart(2, '0')}:${(value % 60).toFixed(2).padStart(5, '0')}`;
}
function number(value, digits = 0) { return Number.isFinite(Number(value)) && value !== null ? Number(value).toLocaleString('zh-CN', { maximumFractionDigits: digits }) : '—'; }
function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
function safeResource(path) {
  if (typeof path !== 'string') return null;
  if (/^\/(?!\/)/.test(path)) return resolveAppUrl(path);
  if (/^\.\/(?!\/)/.test(path)) return path;
  return null;
}
function disposeObject(root) {
  root.traverse(object => {
    object.geometry?.dispose();
    for (const material of [].concat(object.material || [])) { for (const value of Object.values(material)) if (value?.isTexture) value.dispose(); material.dispose(); }
  });
}
function subjectBounds(root) {
  let count = 0; root.traverse(object => { if (object.isMesh) count += object.geometry.getAttribute('position')?.count || 0; });
  const step = Math.max(1, Math.floor(count / 40000)), axes = [[], [], []], point = new THREE.Vector3();
  root.traverse(object => {
    if (!object.isMesh) return;
    const positions = object.geometry.getAttribute('position'); if (!positions) return;
    for (let i = 0; i < positions.count; i += step) {
      point.fromBufferAttribute(positions, i).applyMatrix4(object.matrixWorld);
      if ([point.x, point.y, point.z].every(Number.isFinite)) { axes[0].push(point.x); axes[1].push(point.y); axes[2].push(point.z); }
    }
  });
  if (!axes[0].length) return new THREE.Box3().setFromObject(root);
  axes.forEach(axis => axis.sort((a, b) => a - b));
  return new THREE.Box3(new THREE.Vector3(...axes.map(axis => axis[Math.floor(axis.length * .02)])), new THREE.Vector3(...axes.map(axis => axis[Math.min(axis.length - 1, Math.floor(axis.length * .98))])));
}
function stateOf(segment) {
  if (isGroup(segment) && ['verified_local_links_only', 'locally_usable_partial_surface', 'locally_usable_stair_patch'].includes(segment.metrics?.quality)) return 'reviewable';
  if (segment.status === 'reconstructed') return segment.metrics?.quality === 'locally_usable' ? 'usable' : 'fragmentary';
  if (failureStates.has(segment.status)) return 'failed';
  if (segment.status === 'not_attempted' || !segment.sfmSuitable && segment.status === 'pending') return 'not-attempted';
  return 'pending';
}
function statusLabel(segment) {
  if (segment.status === 'started') return '正在处理';
  if (stateOf(segment) === 'reviewable') return segment.metrics?.quality === 'verified_local_links_only' ? '局部连接可审查' : '局部表面可审查';
  if (segment.metrics?.quality === 'small_surface_patch_only') return '仅小片表面';
  return { usable: '局部可用', fragmentary: '片段不完整', failed: segment.status === 'degenerate_model' ? '退化模型' : '未建立可靠模型', pending: '等待处理', 'not-attempted': '不适合重建' }[stateOf(segment)];
}
function statusBadge(segment) {
  const badge = element('span', 'status-badge', statusLabel(segment));
  badge.dataset.status = stateOf(segment);
  return badge;
}
function videoFor(segment) { return catalog.sourceVideos.find(video => video.id === segment.videoId); }
function allEntries() { return [...catalog.segments, ...(catalog.modelGroups || [])]; }
function isGroup(segment) { return Boolean(segment.groupType); }
function unlocated(segment) { return !['high', 'user-confirmed', 'confirmed', 'user_confirmed'].includes(segment.locationConfidence); }
function confidenceText(segment) { return String(segment.locationConfidence).startsWith('user-confirmed') ? '楼名已由用户确认 · 尚未校园定位' : confidenceLabels[segment.locationConfidence] || '位置待核实'; }

function renderTotals() {
  const counts = { usable: 0, fragmentary: 0, failed: 0, pending: 0, 'not-attempted': 0 };
  for (const segment of catalog.segments) counts[stateOf(segment)]++;
  $('#audit-totals').replaceChildren(...[
    [catalog.segments.length, '已审阅切段', 'neutral'], [counts.usable, '局部可用', 'green'],
    [counts.fragmentary, '片段不完整', 'neutral'], [counts.failed, '失败 / 退化', 'red'],
    [counts.pending, '待处理 / 处理中', 'neutral'], [counts['not-attempted'], '不适合重建', 'neutral'],
  ].map(([value, label, tone]) => {
    const node = element('div', 'total'); node.dataset.tone = tone;
    node.append(element('strong', '', number(value)), element('span', '', label));
    return node;
  }));
}

function renderList() {
  const videoId = $('#video-filter').value, state = $('#status-filter').value;
  const query = $('#search-filter').value.trim().toLocaleLowerCase(), onlyUnlocated = $('#unlocated-filter').checked;
  const pool = videoId === '_groups' ? catalog.modelGroups || [] : catalog.segments;
  filtered = pool.filter(segment => (videoId === 'all' || videoId === '_groups' || segment.videoId === videoId)
    && (state === 'all' || stateOf(segment) === state || state === 'usable' && stateOf(segment) === 'reviewable')
    && (!onlyUnlocated || unlocated(segment))
    && (!query || `${segment.id} ${segment.observation} ${segment.locationHypothesis} ${segment.notes}`.toLocaleLowerCase().includes(query)));
  $('#visible-count').textContent = `${filtered.length} / ${pool.length} ${videoId === '_groups' ? '组' : '段'}`;
  const video = catalog.sourceVideos.find(source => source.id === videoId);
  $('#video-summary').textContent = videoId === '_groups' ? `${(catalog.modelGroups || []).length} 个独立的联合 / 对齐结果；每组仍是任意尺度局部模型，尚未拼接到校园。` : video ? `${time(video.durationSeconds)} · ${video.shotCount} 个镜头 · ${video.segmentCount} 个审阅片段` : `${catalog.sourceVideos.length} 部原视频，按各自镜头独立审阅；剪辑相邻不等于空间相邻。`;
  const fragment = document.createDocumentFragment();
  for (const segment of filtered) {
    const button = element('button', 'segment-card'); button.type = 'button'; button.dataset.segment = segment.id;
    button.setAttribute('aria-current', String(selected?.id === segment.id));
    button.setAttribute('aria-label', `${segment.id}，${time(segment.startSeconds)}至${time(segment.endSeconds)}，${statusLabel(segment)}`);
    const thumbnail = element('img', 'segment-thumb'); thumbnail.alt = ''; thumbnail.loading = 'lazy';
    const source = safeResource(segment.images?.[0]?.src || segment.preview);
    if (source) thumbnail.src = source;
    const copy = element('div', 'segment-card-copy'), title = element('div', 'segment-card-title', segment.title || segment.id);
    title.append(element('span', 'segment-time', `${time(segment.startSeconds)}—${time(segment.endSeconds)}`));
    copy.append(title, element('p', 'segment-excerpt', segment.locationHypothesis || segment.observation || '尚未定位'), statusBadge(segment));
    button.append(thumbnail, copy); button.addEventListener('click', () => selectSegment(segment.id)); fragment.append(button);
  }
  $('#segment-list').replaceChildren(fragment);
  $('#empty-list').hidden = filtered.length > 0;
}

function renderKeyframes(segment) {
  $('#keyframes').replaceChildren(...(segment.images || []).map((frame, index) => {
    const figure = element('figure', 'frame-card'), button = element('button', 'frame-open'); button.type = 'button';
    button.setAttribute('aria-label', `放大 ${segment.id} 的 ${time(frame.seconds)} 关键帧`);
    const image = element('img'); image.src = safeResource(frame.src) || ''; image.alt = `${segment.id}，原片 ${time(frame.seconds)} 的实际画面`; image.loading = 'lazy';
    button.append(image); button.addEventListener('click', () => openFrame(segment, index));
    const caption = element('figcaption'); caption.append(element('span', '', time(frame.seconds)), element('span', '', frame.registered === true ? '此帧已注册' : frame.registered === false ? '此帧未注册' : '原片取样'));
    figure.append(button, caption); return figure;
  }));
  if (!segment.images?.length) $('#keyframes').append(element('p', 'small-label', '尚无可用关键帧。'));
}

function openFrame(segment, index) {
  const frame = segment.images[index];
  $('#frame-dialog-title').textContent = `${videoFor(segment)?.title || segment.videoId} · ${segment.id} · ${time(frame.seconds)}`;
  $('#frame-dialog-image').src = safeResource(frame.src) || '';
  $('#frame-dialog-image').alt = `${segment.id} 的原片 ${time(frame.seconds)} 关键帧`;
  $('#frame-original').href = safeResource(frame.src) || '#';
  $('#frame-dialog').showModal();
}

function renderMetrics(segment) {
  const m = segment.metrics || {};
  const values = [
    ['注册帧 / 取样帧', `${number(m.registeredImages)} / ${number(m.keyframes)}`, ''],
    [segment.densePointCloud ? '稀疏三维点' : m.quality === 'verified_local_links_only' ? '可靠三维点子集' : '局部三维点', number(m.points3D), ''],
    ['重投影误差 · 中位', number(m.reprojectionErrorMedian, 2), 'px'],
    ['三角化角 · 中位', number(m.triangulationAngleMedianDegrees, 2), '°'],
  ];
  $('#metrics').replaceChildren(...values.map(([label, value, unit]) => {
    const metric = element('div', 'metric'), strong = element('strong', 'metric-value', value);
    if (unit) strong.append(element('small', '', unit));
    metric.append(element('span', 'metric-label', label), strong); return metric;
  }));
  $('#model-quality').textContent = m.quality === 'locally_usable' ? '通过局部质量检查 · 仍未定位' : { verified_local_links_only: '共享原帧对齐已验收 · 可靠点子集', locally_usable_partial_surface: '局部表面可审查 · 覆盖不完整', locally_usable_stair_patch: '台阶表面局部可审查', small_surface_patch_only: '只有小片表面 · 不足以代表楼宇', fragmented: '注册不完整', low_baseline: '视差不足', weak_geometry: '几何可靠性待核实' }[m.quality] || '';
  const state = stateOf(segment);
  $('#quality-note').dataset.failed = String(state === 'failed');
  $('#quality-note').textContent = state === 'reviewable' ? m.quality === 'verified_local_links_only' ? '展示经过共享原帧连接检验的可靠点子集；各来源片段原质量仍保留。局部连接已验收，整个组件尚未地理配准。' : '这是可观察表面的局部重建，缺失区域不补齐；尺度、朝向和校园位置仍需核实。'
    : state === 'usable' ? '质量检查只针对本段几何；注册完整不代表已确认楼名、绝对尺寸或校园位置。'
    : state === 'fragmentary' ? '本段产生了局部模型，但覆盖或几何质量不完整。保留断裂和未注册帧，不将其视为整段复原。'
      : state === 'failed' ? `未建立可靠局部模型。${m.reason || m.error || (segment.status === 'degenerate_model' ? '模型帧数、三维点或几何条件不足，不能仅凭有点云文件判为成功。' : '失败结果保留，等待核查。')}`
        : state === 'not-attempted' ? `未尝试重建：${m.reason || segment.observation || '仍图、转场或非刚体画面不提供可靠视差。'}`
          : segment.status === 'started' ? '正在处理本段；此处保留原片取样，结果尚未得出。' : '尚未处理本段；不预先判断能否成功。';
}

function renderResources(segment) {
  const fragment = document.createDocumentFragment();
  for (const [key, label] of [['surfaceReview', '四向表面核对图'], ['layoutReview', '楼群与地图方向核对图'], ['mesh', '下载局部网格 · GLB'], ['densePointCloud', '下载稠密点云 · PLY'], ['pointCloud', '下载局部点云 · PLY'], ['rawPointCloud', '含不可靠远点的原始 PLY · 供核查'], ['cameras', '相机记录 · JSON'], ['preview', '点云静态预览']]) {
    const url = safeResource(segment[key]); if (!url) continue;
    const link = element('a', '', `${label} ↗`); link.href = url; link.target = '_blank'; link.rel = 'noopener'; fragment.append(link);
  }
  $('#resource-links').replaceChildren(fragment);
}

function renderLinks(segment) {
  const members = new Set([segment.id, ...(segment.members || []).map(member => typeof member === 'string' ? member : member.id || member.segmentId)]);
  const relations = (catalog.links || []).filter(link => members.has(link.source) && members.has(link.target) || link.source === segment.id || link.target === segment.id);
  const fragment = document.createDocumentFragment();
  if (!relations.length) fragment.append(element('p', '', isGroup(segment) ? segment.groupType === 'aligned-component' ? '本组包含已经验收的共享原帧局部连接；整个组件尚未地理配准，也未与校园全局拼接。' : '本组为独立的联合或受控局部重建。此处没有额外跨组连接，不根据剪辑顺序推断空间位置。' : '暂未建立与其他片段的几何连接。剪辑中的前后关系不作为位置证据。'));
  for (const link of relations) {
    const node = element('div', 'alignment-link');
    const name = element('strong', '', `${link.source} → ${link.target}`);
    const isAligned = ['aligned', 'accepted', 'accepted_local_link'].includes(link.status);
    node.append(name, element('span', '', isAligned ? '存在局部对齐记录，未地理配准' : '尚未可靠对齐'));
    if (link.reason) node.append(element('p', '', reasonLabels[link.reason] || link.reason));
    if (Number.isFinite(link.sharedRegisteredFrameCount)) node.append(element('p', '', `共同注册原帧 ${link.sharedRegisteredFrameCount} 张；${link.absoluteScaleKnown ? '见尺度记录' : '绝对尺度未知'}。`));
    fragment.append(node);
  }
  $('#alignment-links').replaceChildren(fragment);
}

function selectSegment(id, updateHash = true) {
  const segment = allEntries().find(item => item.id === id);
  if (!segment) return;
  selected = segment; cloudRequest++; cloudViewer?.clear();
  $('#cloud-placeholder').hidden = false; $('#cloud-viewport').hidden = true; $('#cloud-controls').hidden = true;
  $('#cloud-caption').hidden = true; $('#cloud-loading').hidden = true;
  const representations = [['mesh', '表面网格'], ['densePointCloud', '稠密点云'], ['pointCloud', '稀疏点云']].filter(([key]) => safeResource(segment[key]));
  const hasCloud = representations.length > 0;
  $('#representation-control').hidden = representations.length < 2;
  $('#cloud-representation').replaceChildren(...representations.map(([key, label]) => new Option(label, key)));
  $('#load-cloud').textContent = representations[0]?.[0] === 'mesh' ? '打开这组局部网格' : '打开这段局部点云';
  $('#load-cloud').hidden = !hasCloud;
  $('#cloud-placeholder-text').textContent = hasCloud ? (stateOf(segment) === 'failed' ? '这份点云已被判为失败或退化；可打开核查，不能作为校园还原结果。' : '每次只查看当前片段。局部点云，尚未拼接到校园。')
    : segment.status === 'started' ? '本段正在处理，尚无局部点云。' : stateOf(segment) === 'pending' ? '本段尚未处理，暂无点云。' : '本段没有可查看的点云；保留上方原片和失败 / 不适合重建的原因。';
  $('#detail-source').textContent = `${isGroup(segment) ? '局部联合 / 对齐结果 · ' : ''}${videoFor(segment)?.title || segment.videoId}`;
  $('#detail-title').textContent = segment.title || segment.id;
  $('#detail-time').textContent = `${time(segment.startSeconds)} — ${time(segment.endSeconds)} · ${number(segment.endSeconds - segment.startSeconds, 2)} 秒 · ${segment.shotId || '独立片段'}`;
  const status = statusBadge(segment); status.id = 'detail-status'; $('#detail-status').replaceWith(status);
  $('#detail-observation').textContent = segment.observation || '尚无审阅说明。';
  $('#detail-location').replaceChildren(element('strong', '', `${confidenceText(segment)} · `), document.createTextNode(segment.locationHypothesis || '尚未定位'));
  $('#detail-location').dataset.uncertain = String(unlocated(segment));
  $('#detail-notes').textContent = [segment.notes || '暂无补充。', segment.members?.length ? `包含片段：${segment.members.map(member => typeof member === 'string' ? member : member.id || member.segmentId || '').filter(Boolean).join('、')}。` : ''].filter(Boolean).join('\n');
  const settings = segment.metrics?.settings;
  $('#method-details').textContent = [videoFor(segment)?.filename, settings ? `取样 ${settings.fps ?? '—'} fps · 最大宽度 ${settings.width ?? '—'} px · ${segment.metrics?.environment?.pycolmap ? `pycolmap ${segment.metrics.environment.pycolmap}` : 'CPU SfM'}` : '', '相机与点云为本段任意尺度局部坐标，不代表校园东西南北。'].filter(Boolean).join('\n');
  renderKeyframes(segment); renderMetrics(segment); renderResources(segment); renderLinks(segment);
  $('#segment-detail').hidden = false;
  for (const button of $('#segment-list').querySelectorAll('[data-segment]')) button.setAttribute('aria-current', String(button.dataset.segment === id));
  if (updateHash) history.replaceState(null, '', `#${encodeURIComponent(id)}`);
}

class LocalCloudViewer {
  constructor(container) {
    this.container = container;
    this.renderer = new THREE.WebGLRenderer({ antialias: true, logarithmicDepthBuffer: true, powerPreference: 'high-performance' });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5)); this.renderer.setClearColor('#1d3132');
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    container.append(this.renderer.domElement);
    this.renderer.domElement.setAttribute('aria-label', '当前片段局部点云，可拖动旋转和缩放');
    this.scene = new THREE.Scene(); this.camera = new THREE.PerspectiveCamera(43, 1, .001, 100000);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement); this.controls.enableDamping = true;
    this.group = new THREE.Group(); this.scene.add(this.group);
    this.scene.add(new THREE.HemisphereLight('#edf0f4', '#73837b', 2.2));
    this.sun = new THREE.DirectionalLight('#fff9eb', 2); this.sun.position.set(3, -5, -4); this.scene.add(this.sun);
    this.resizeObserver = new ResizeObserver(() => this.resize()); this.resizeObserver.observe(container);
    this.renderer.setAnimationLoop(() => { if (this.container.hidden) return; this.controls.update(); this.renderer.render(this.scene, this.camera); });
  }
  resize() { const width = this.container.clientWidth, height = this.container.clientHeight; if (!width || !height) return; this.renderer.setSize(width, height, false); this.camera.aspect = width / height; this.camera.updateProjectionMatrix(); }
  clear() {
    for (const child of [...this.group.children]) { this.group.remove(child); disposeObject(child); }
    this.points = null; this.cameras = null; this.mesh = null;
  }
  show(geometry, cameras) {
    this.clear(); this.displayYUp = false;
    const positions = geometry.getAttribute('position');
    if (!positions?.count) throw new Error('点云文件没有顶点。');
    const coordinates = [[], [], []], step = Math.max(1, Math.floor(positions.count / 40000));
    for (let i = 0; i < positions.count; i += step) {
      const p = [positions.getX(i), positions.getY(i), positions.getZ(i)];
      if (p.every(Number.isFinite)) p.forEach((value, axis) => coordinates[axis].push(value));
    }
    if (!coordinates[0].length) throw new Error('点云没有有限坐标。');
    const bounds = coordinates.map(axis => { axis.sort((a, b) => a - b); return [axis[Math.floor(axis.length * .02)], axis[Math.min(axis.length - 1, Math.floor(axis.length * .98))]]; });
    this.fitBounds = new THREE.Box3(new THREE.Vector3(...bounds.map(pair => pair[0])), new THREE.Vector3(...bounds.map(pair => pair[1])));
    this.center = new THREE.Vector3(...bounds.map(([a, b]) => (a + b) / 2));
    this.radius = Math.max(.001, Math.hypot(...bounds.map(([a, b]) => (b - a) / 2)));
    const material = new THREE.PointsMaterial({ size: Number($('#point-size').value), sizeAttenuation: false, vertexColors: geometry.hasAttribute('color'), color: geometry.hasAttribute('color') ? '#ffffff' : '#c6d4ab' });
    this.points = new THREE.Points(geometry, material); this.group.add(this.points);
    if (cameras?.length) this.addCameras(cameras);
    this.resize(); this.reset();
    $('#cloud-caption').textContent = '局部点云，尚未拼接到校园 · 主体范围取景，文件保留全部点 · 拖动旋转 / 滚轮缩放';
  }
  addCameras(records) {
    const points = [], paths = new Map(), depth = this.radius * .055;
    for (const record of records) {
      if (!record.center?.every(Number.isFinite)) continue;
      const center = new THREE.Vector3(...record.center), matrix = record.worldToCamera;
      const key = JSON.stringify(record.sourceModel ?? record.sourceSegment ?? 'single');
      if (!paths.has(key)) paths.set(key, []);
      paths.get(key).push({ center, seconds: record.seconds ?? 0 });
      if (!matrix?.[0] || !record.imageSize) continue;
      const focal = record.cameraParameters?.[0] || record.imageSize[0], x = record.imageSize[0] / (2 * focal) * depth, y = record.imageSize[1] / (2 * focal) * depth;
      const corners = [[-x, -y], [x, -y], [x, y], [-x, y]].map(([px, py]) => center.clone().add(new THREE.Vector3(matrix[0][0] * px + matrix[1][0] * py + matrix[2][0] * depth, matrix[0][1] * px + matrix[1][1] * py + matrix[2][1] * depth, matrix[0][2] * px + matrix[1][2] * py + matrix[2][2] * depth)));
      for (let i = 0; i < 4; i++) points.push(center, corners[i], corners[i], corners[(i + 1) % 4]);
    }
    this.cameras = new THREE.Group();
    const frusta = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({ color: '#e4a46e', transparent: true, opacity: .8 }));
    this.cameras.add(frusta);
    for (const path of paths.values()) {
      path.sort((a, b) => a.seconds - b.seconds);
      let run = [];
      const addRun = () => { if (run.length > 1) this.cameras.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(run.map(item => item.center)), new THREE.LineBasicMaterial({ color: '#a8c3af' }))); };
      for (const item of path) {
        if (run.length && item.seconds - run.at(-1).seconds > 1.5) { addRun(); run = []; }
        run.push(item);
      }
      addRun();
    }
    this.cameras.visible = $('#show-cameras').checked; this.group.add(this.cameras);
  }
  showMesh(scene, cameras) {
    this.clear(); this.displayYUp = true; scene.updateMatrixWorld(true);
    const bounds = subjectBounds(scene);
    if (bounds.isEmpty()) throw new Error('网格文件没有可见几何。');
    this.fitBounds = bounds.clone();
    scene.traverse(object => {
      if (!object.isMesh) return;
      for (const material of [].concat(object.material || [])) if (material.vertexColors && material.metalness >= .99) { material.metalness = 0; material.roughness = .95; material.needsUpdate = true; }
    });
    this.center = bounds.getCenter(new THREE.Vector3()); this.radius = Math.max(.001, bounds.getSize(new THREE.Vector3()).length() / 2);
    this.mesh = scene; this.group.add(scene);
    // Display meshes may be rotated to Y-up while source camera coordinates
    // remain in the native COLMAP frame. Keep those cameras off this view.
    this.resize(); this.reset();
    $('#cloud-caption').textContent = '局部表面网格，尚未拼接到校园 · 主体范围取景，保留全部几何 · 原始相机不叠加';
  }
  reset() {
    if (!this.center) return;
    this.camera.near = Math.max(this.radius * .0001, .000001); this.camera.far = Math.max(this.radius * 1000, 100);
    const direction = new THREE.Vector3(1, this.displayYUp ? .65 : -.65, -1.2).normalize();
    this.camera.up.set(0, this.displayYUp ? 1 : -1, 0);
    const right = new THREE.Vector3().crossVectors(this.camera.up, direction).normalize(), vertical = new THREE.Vector3().crossVectors(direction, right).normalize();
    const tangent = Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2));
    let distance = this.radius;
    for (const x of [this.fitBounds.min.x, this.fitBounds.max.x]) for (const y of [this.fitBounds.min.y, this.fitBounds.max.y]) for (const z of [this.fitBounds.min.z, this.fitBounds.max.z]) {
      const point = new THREE.Vector3(x, y, z).sub(this.center);
      distance = Math.max(distance, point.dot(direction) + Math.max(Math.abs(point.dot(right)) / (tangent * this.camera.aspect), Math.abs(point.dot(vertical)) / tangent));
    }
    this.camera.position.copy(this.center).addScaledVector(direction, distance * 1.12);
    this.sun.position.set(3, this.displayYUp ? 5 : -5, -4); this.camera.updateProjectionMatrix();
    this.controls.target.copy(this.center); this.controls.minDistance = this.radius * .005; this.controls.maxDistance = this.radius * 100;
    this.controls.update();
  }
}

async function loadCloud() {
  const representation = $('#cloud-representation').value || 'pointCloud';
  if (!selected?.[representation]) return;
  const segment = selected, request = ++cloudRequest;
  $('#cloud-loading').hidden = false;
  try {
    const geometry = representation === 'mesh' ? (await new GLTFLoader().loadAsync(safeResource(segment.mesh))).scene : await new PLYLoader().loadAsync(safeResource(segment[representation]));
    let cameras = [];
    const camerasUrl = safeResource(segment.cameras);
    if (camerasUrl) {
      const response = await fetch(camerasUrl); if (response.ok) cameras = await response.json();
    }
    if (request !== cloudRequest) { if (geometry.isBufferGeometry) geometry.dispose(); else disposeObject(geometry); return; }
    cloudViewer ||= new LocalCloudViewer($('#cloud-viewport'));
    $('#cloud-placeholder').hidden = true; $('#cloud-viewport').hidden = false;
    const records = Array.isArray(cameras) ? cameras : cameras.cameras || [];
    if (representation === 'mesh') cloudViewer.showMesh(geometry, records); else cloudViewer.show(geometry, records);
    if (representation !== 'mesh') $('#cloud-caption').textContent = `${representation === 'densePointCloud' ? '稠密' : '局部'}点云 · ${number(geometry.getAttribute('position').count)} 点 · 尚未拼接到校园 · 主体范围取景，保留全部点`;
    $('#show-cameras').closest('label').hidden = representation === 'mesh';
    $('#cloud-controls').hidden = false; $('#cloud-caption').hidden = false;
  } catch (error) {
    if (request !== cloudRequest) return;
    $('#cloud-placeholder').hidden = false; $('#cloud-viewport').hidden = true;
    $('#cloud-placeholder-text').textContent = `本段点云无法载入：${error.message}。仍可查看原片和下载文件核查。`;
  } finally { if (request === cloudRequest) $('#cloud-loading').hidden = true; }
}

async function loadCatalog() {
  $('#refresh-audit').disabled = true;
  try {
    const response = await fetch(resolveAppUrl(`/reconstruction/index.json?updated=${Date.now()}`), { cache: 'no-store' });
    if (!response.ok) throw new Error(`核查目录 HTTP ${response.status}`);
    const data = await response.json();
    if (!Array.isArray(data.segments) || !Array.isArray(data.sourceVideos)) throw new Error('核查目录格式不完整。');
    catalog = data;
    $('#audit-warning').textContent = catalog.warningZh || '局部点云尚未拼接到校园，尺度与朝向未统一；不将未校准草图作为还原结果。';
    const oldVideo = $('#video-filter').value;
    $('#video-filter').replaceChildren(new Option('全部视频', 'all'), ...catalog.sourceVideos.map(video => new Option(video.title || video.filename, video.id)));
    if (catalog.modelGroups?.length) $('#video-filter').append(new Option(`独立局部联合 / 对齐结果（${catalog.modelGroups.length}组）`, '_groups'));
    if (oldVideo === '_groups' && catalog.modelGroups?.length || catalog.sourceVideos.some(video => video.id === oldVideo)) $('#video-filter').value = oldVideo;
    $('#updated-at').textContent = `记录更新 ${catalog.generatedAt ? new Date(catalog.generatedAt).toLocaleString('zh-CN', { hour12: false }) : '时间未知'} · 手动刷新读取新进度`;
    renderTotals(); renderList();
    const id = selected?.id || decodeURIComponent(location.hash.slice(1));
    if ((catalog.modelGroups || []).some(group => group.id === id)) { $('#video-filter').value = '_groups'; renderList(); }
    selectSegment(allEntries().some(segment => segment.id === id) ? id : catalog.segments[0]?.id, false);
    $('#audit-error').hidden = true;
  } catch (error) {
    $('#audit-error').textContent = `暂时无法读取审阅目录。${error.message} 请启动本地服务后刷新。`; $('#audit-error').hidden = false;
  } finally { $('#audit-loading').hidden = true; $('#refresh-audit').disabled = false; }
}

for (const selector of ['#video-filter', '#status-filter', '#unlocated-filter']) $(selector).addEventListener('change', () => { renderList(); if (filtered.length && !filtered.some(item => item.id === selected?.id)) selectSegment(filtered[0].id); });
$('#search-filter').addEventListener('input', renderList);
$('#refresh-audit').addEventListener('click', loadCatalog);
$('#load-cloud').addEventListener('click', loadCloud);
$('#cloud-representation').addEventListener('change', loadCloud);
$('#reset-cloud').addEventListener('click', () => cloudViewer?.reset());
$('#show-cameras').addEventListener('change', event => { if (cloudViewer?.cameras) cloudViewer.cameras.visible = event.target.checked; });
$('#point-size').addEventListener('input', event => { if (cloudViewer?.points) cloudViewer.points.material.size = Number(event.target.value); });
$('#close-frame').addEventListener('click', () => $('#frame-dialog').close());
$('#frame-dialog').addEventListener('click', event => { if (event.target === $('#frame-dialog')) $('#frame-dialog').close(); });
window.addEventListener('hashchange', () => { if (catalog) selectSegment(decodeURIComponent(location.hash.slice(1)), false); });
$('#segment-list').addEventListener('keydown', event => {
  if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
  const index = filtered.findIndex(item => item.id === selected?.id), next = filtered[index + (event.key === 'ArrowDown' ? 1 : -1)];
  if (next) { event.preventDefault(); selectSegment(next.id); $(`[data-segment="${CSS.escape(next.id)}"]`)?.focus(); }
});
window.__RECONSTRUCTION_AUDIT__ = { getState: () => ({ selectedId: selected?.id, filteredIds: filtered.map(segment => segment.id), segmentCount: catalog?.segments.length, groupCount: catalog?.modelGroups?.length || 0, cloudPoints: cloudViewer?.points?.geometry.getAttribute('position').count || 0, meshVisible: Boolean(cloudViewer?.mesh), cameraCount: cloudViewer?.cameras?.children.length || 0, cameraVisible: Boolean(cloudViewer?.cameras?.visible), cameraPosition: cloudViewer?.camera.position.toArray(), cameraUp: cloudViewer?.camera.up.toArray(), renderTriangles: cloudViewer?.renderer.info.render.triangles || 0, drawCalls: cloudViewer?.renderer.info.render.calls || 0, webglLost: cloudViewer?.renderer.getContext().isContextLost() || false }), selectSegment, loadCloud };
loadCatalog();
