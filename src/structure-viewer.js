import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { PLYLoader } from 'three/addons/loaders/PLYLoader.js';
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';
import { createStructureCampus } from './structure-campus.js';
import { resolveAppUrl, resolveDeepUrls } from './base-url.js';
import { initPhotoUploadModal } from './photo-upload-modal.js';

const $ = id => document.getElementById(id);
const viewport = $('structure-viewport');
const settings = $('structure-settings');
if (window.innerWidth <= 720) settings.open = false;
const state = { view: 'oblique', area: 'campus', mode: 'white', labels: true, points: false, selected: null,
  classrooms: false, classroomEntity: 'boxue', classroomFloor: 1, classroomCutY: null };
const materialRecords = [];
const classroomMaterialRecords = new Map();
const classroomSectionObjects = new Set();
let classroomSectionPlane = null, classroomSectionCaps = null, classroomViewBefore = null;
const labels = [];
const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();
const tempVector = new THREE.Vector3();
let model, renderer, camera, controls, scene, selectionBox, pointCloud, pointPromise, lastPointer;
let toastTimer;

function showToast(message) {
  clearTimeout(toastTimer);
  $('structure-toast').textContent = message;
  $('structure-toast').hidden = false;
  toastTimer = setTimeout(() => { $('structure-toast').hidden = true; }, 3200);
}

function noteText(value) {
  if (!value) return '';
  if (typeof value === 'string') return value;
  return value.labelZh ?? value.summaryZh ?? value.notesZh ?? value.label ?? value.summary ?? value.note ?? value.description ?? value.status ?? '';
}

function objectNotes(entry) {
  let values;
  if (entry.notesZh) values = [entry.notesZh].flat();
  else if (entry.noteZh) values = [entry.noteZh].flat();
  const translatedParts = entry.parts?.filter(part => part.notesZh);
  if (!values && translatedParts?.length) values = entry.parts.map(part => part.notesZh ?? part.notes).flat();
  values ??= [entry.notes ?? []].flat();
  return [...new Set(values.map(value => noteText(value).trim()).filter(Boolean))];
}

function reliabilityText(entry) {
  const value = entry.reliabilityZh ?? entry.reliability;
  const text = noteText(value);
  if (text) return text;
  if (value?.level === 'structural_estimate') return '建筑结构与高度仍含估算；墙脚、檐口及连廊尺度待核对。';
  return '影像依据仍需逐项核对，未据此认定尺寸准确。';
}

function evidenceLevel(entry) {
  const value = reliabilityText(entry);
  // A named building is not automatically a measured footprint. Estimates stay estimates.
  if (/估|待|推定|反投影|屋面|unknown|inferred|estimate|approx|tentative|provisional|roof|eave|projection/i.test(value)) return 'inferred';
  if (/^(verified-anchor|user-confirmed-position|confirmed-control)$/.test(value)) return 'anchor';
  return 'observed';
}

function setMode(mode) {
  state.mode = mode;
  $('mode-white').setAttribute('aria-pressed', String(mode === 'white'));
  $('mode-evidence').setAttribute('aria-pressed', String(mode === 'evidence'));
  $('structure-legend').hidden = mode !== 'evidence';
  const evidenceColors = { anchor: '#83a28b', inferred: '#be9b6b', observed: '#aab5b4' };
  for (const { material, entry, original } of materialRecords) {
    if (!material.color) continue;
    material.color.set(mode === 'white' ? original : evidenceColors[evidenceLevel(entry)]);
    material.needsUpdate = true;
  }
  for (const { original, temporary } of classroomMaterialRecords.values()) {
    const originals = [original].flat();
    temporary.forEach((material, index) => { if (material.color && originals[index].color) material.color.copy(originals[index].color); });
  }
  if (model?.layers.evidence) model.layers.evidence.visible = mode === 'evidence' || state.points;
}

function modelCenter(bounds = model.bounds) {
  const center = bounds.getCenter(new THREE.Vector3());
  center.y = Math.max(0, center.y * .45);
  return center;
}

function fitBounds(bounds, view = state.view, local = false) {
  const size = bounds.getSize(new THREE.Vector3());
  const target = modelCenter(bounds);
  const direction = view === 'top' ? new THREE.Vector3(0, 1, .00001)
    : (state.area === 'library-science' ? new THREE.Vector3(-.4, .85, -1.25)
      : state.area === 'north-entrance' ? new THREE.Vector3(0, .75, -1.1)
      : state.area === 'north-sports' ? new THREE.Vector3(-.15, .9, 1.1)
      : state.area === 'lizhi' ? new THREE.Vector3(-1, .85, .35)
      : state.area === 'boxue' ? new THREE.Vector3(1, .85, .35)
      : state.area === 'shiben' ? new THREE.Vector3(1, .85, -.5)
      : state.area === 'chaoyue' ? new THREE.Vector3(-1, .85, -.5) : new THREE.Vector3(.85, .9, 1.1)).normalize();
  const sphere = bounds.getBoundingSphere(new THREE.Sphere());
  const fov = THREE.MathUtils.degToRad(camera.fov);
  let distance;
  if (view === 'top') {
    distance = Math.max(size.z, size.x / camera.aspect, size.y) / (2 * Math.tan(fov / 2)) * 1.18;
    distance += Math.max(0, bounds.max.y - target.y);
  } else {
    const limitingFov = Math.min(fov, 2 * Math.atan(Math.tan(fov / 2) * camera.aspect));
    distance = sphere.radius / Math.sin(limitingFov / 2) * (local ? 1.15 : 1.08);
  }
  camera.position.copy(target).addScaledVector(direction, Math.max(distance, 15));
  camera.up.set(0, 1, 0);
  controls.target.copy(target);
  camera.lookAt(target);
  controls.update();
}

function setView(view) {
  state.view = view;
  $('structure-top').setAttribute('aria-pressed', String(view === 'top'));
  $('structure-oblique').setAttribute('aria-pressed', String(view === 'oblique'));
  if (state.classrooms) { focusClassroomSection(view); return; }
  const selectedBuilding = ['boxue', 'lizhi', 'shiben', 'chaoyue', 'lizhi-shiben-elevated-link', 'boxue-chaoyue-elevated-link'].includes(state.area) ? model.objects.find(object => object.id === state.area) : null;
  const northArea = state.area === 'north-entrance' ? northEntranceBounds() : state.area === 'north-sports' ? northSportsBounds() : null;
  fitBounds(selectedBuilding ? new THREE.Box3().setFromObject(selectedBuilding.object3D)
    : northArea ?? (state.area === 'library-science' ? libraryScienceBounds() : state.area === 'main-axis' ? mainAxisBounds() : model.bounds), view, !!selectedBuilding || !!northArea);
}

function classroomRooms(entityId = state.classroomEntity, floor = state.classroomFloor) {
  return (model.classroomInteriors?.rooms ?? []).filter(room => room.entityId === entityId && room.floorIndex === floor - 1);
}

function focusClassroomSection(view = state.view) {
  const rooms = classroomRooms();
  if (!rooms.length) return;
  const bounds = new THREE.Box3();
  for (const room of rooms) for (const [x, z] of room.polygonXZ) {
    bounds.expandByPoint(new THREE.Vector3(x, room.floorTopY, z).applyMatrix4(model.group.matrixWorld));
    bounds.expandByPoint(new THREE.Vector3(x, room.floorTopY + 1.1, z).applyMatrix4(model.group.matrixWorld));
  }
  const target = bounds.getCenter(new THREE.Vector3());
  const direction = view === 'top' ? new THREE.Vector3(0, 1, .00001)
    : new THREE.Vector3(state.classroomEntity === 'boxue' ? 1 : -1, 1.8, .55).normalize();
  const fov = THREE.MathUtils.degToRad(camera.fov);
  const limitingFov = Math.min(fov, 2 * Math.atan(Math.tan(fov / 2) * camera.aspect));
  const distance = bounds.getBoundingSphere(new THREE.Sphere()).radius / Math.sin(limitingFov / 2) * 1.16;
  camera.position.copy(target).addScaledVector(direction, Math.max(distance, 15));
  camera.up.set(0, 1, 0); controls.target.copy(target); camera.lookAt(target); controls.update();
}

function restoreClassroomMaterials() {
  for (const [object, { original, temporary }] of classroomMaterialRecords) {
    object.material = original;
    temporary.forEach(material => material.dispose());
  }
  classroomMaterialRecords.clear(); classroomSectionObjects.clear(); classroomSectionPlane = null;
  if (classroomSectionCaps) {
    scene.remove(classroomSectionCaps);
    const materials = new Set();
    classroomSectionCaps.traverse(object => {
      object.geometry?.dispose();
      if (object.material) for (const material of [object.material].flat()) materials.add(material);
    });
    materials.forEach(material => material.dispose()); classroomSectionCaps = null;
  }
}

function createClassroomSectionCaps(entry) {
  const group = new THREE.Group(); group.name = 'classroom-section-caps';
  group.userData = { temporarySection: true, entityId: entry.id, floor: state.classroomFloor };
  const material = new THREE.MeshStandardMaterial({ color: '#c6c6bb', roughness: .96, side: THREE.DoubleSide });
  entry.object3D.traverse(object => {
    for (const component of object.userData.components ?? []) {
      if (component.kind !== 'classroom-shell-volume' || !component.polygon?.length ||
          !(component.bottomY < state.classroomCutY && state.classroomCutY < component.topY)) continue;
      const shape = new THREE.Shape(component.polygon.map(([x, z]) => new THREE.Vector2(x, -z)));
      const geometry = new THREE.ShapeGeometry(shape);
      geometry.rotateX(-Math.PI / 2); geometry.translate(0, state.classroomCutY, 0); geometry.applyMatrix4(object.matrixWorld);
      const cap = new THREE.Mesh(geometry, material); cap.receiveShadow = true; group.add(cap);
    }
  });
  if (group.children.length) { classroomSectionCaps = group; scene.add(group); }
  else material.dispose();
}

function setClassroomSection(enabled, entityId = state.classroomEntity, floor = state.classroomFloor, options = {}) {
  if (typeof enabled === 'object' && enabled !== null) {
    const spec = enabled; enabled = spec.enabled ?? true;
    entityId = spec.entityId ?? spec.building ?? state.classroomEntity;
    floor = spec.floor ?? state.classroomFloor; options = spec;
  }
  entityId = ['boxue', 'lizhi'].includes(entityId) ? entityId : 'boxue';
  floor = Math.min(4, Math.max(1, Math.round(Number(floor) || 1)));
  const rooms = classroomRooms(entityId, floor);
  if (enabled && !rooms.length) { showToast('教室数据暂不可用'); return false; }
  const wasEnabled = state.classrooms;
  if (enabled && !wasEnabled) classroomViewBefore = {
    position: camera.position.clone(), up: camera.up.clone(), target: controls.target.clone(), area: state.area, view: state.view,
    buildingsVisible: model.layers.buildings.visible,
  };
  restoreClassroomMaterials();
  Object.assign(state, { classrooms: !!enabled, classroomEntity: entityId, classroomFloor: floor, classroomCutY: null });
  if (enabled) {
    const entry = model.objects.find(object => object.id === entityId);
    state.area = entityId; state.classroomCutY = rooms[0].floorTopY + 1.1;
    model.group.updateMatrixWorld(true);
    classroomSectionPlane = new THREE.Plane(new THREE.Vector3(0, -1, 0), state.classroomCutY).applyMatrix4(model.group.matrixWorld);
    entry.object3D.traverse(object => {
      if (!object.material) return;
      classroomSectionObjects.add(object);
      const original = object.material;
      const temporary = [original].flat().map(source => {
        const material = source.clone();
        material.clippingPlanes = [...(source.clippingPlanes ?? []), classroomSectionPlane];
        material.clipShadows = true; material.clipIntersection = false;
        return material;
      });
      classroomMaterialRecords.set(object, { original, temporary });
      object.material = Array.isArray(original) ? temporary : temporary[0];
    });
    createClassroomSectionCaps(entry);
    setLayerVisibility('buildings', true); selectObject(null);
    $('structure-main-axis').setAttribute('aria-pressed', 'false');
    $('structure-library-science').setAttribute('aria-pressed', 'false');
    if (options.focus !== false) setView(options.view ?? 'top');
  } else if (wasEnabled && classroomViewBefore) {
    selectObject(null);
    setLayerVisibility('buildings', classroomViewBefore.buildingsVisible);
    if (options.focus !== false) {
      state.area = classroomViewBefore.area; state.view = classroomViewBefore.view;
      camera.position.copy(classroomViewBefore.position); camera.up.copy(classroomViewBefore.up);
      controls.target.copy(classroomViewBefore.target); camera.lookAt(controls.target); controls.update();
      $('structure-top').setAttribute('aria-pressed', String(state.view === 'top'));
      $('structure-oblique').setAttribute('aria-pressed', String(state.view === 'oblique'));
      $('structure-main-axis').setAttribute('aria-pressed', String(state.area === 'main-axis'));
      $('structure-library-science').setAttribute('aria-pressed', String(state.area === 'library-science'));
    }
    classroomViewBefore = null;
  }
  $('structure-classrooms').checked = state.classrooms;
  $('structure-classroom-building').value = entityId; $('structure-classroom-floor').value = String(floor);
  $('structure-classroom-building').disabled = !state.classrooms; $('structure-classroom-floor').disabled = !state.classrooms;
  $('structure-classroom-status').textContent = state.classrooms
    ? `${entityId === 'boxue' ? '博学楼' : '励志楼'} · ${floor}楼 · ${rooms.length}间教室` : '查看各层教室与隔墙';
  if (options.updateUrl !== false) {
    const url = new URL(window.location.href);
    if (state.classrooms) { url.searchParams.set('area', entityId); url.searchParams.set('classrooms', '1'); url.searchParams.set('floor', String(floor)); }
    else {
      url.searchParams.delete('classrooms'); url.searchParams.delete('floor');
      if (wasEnabled && options.focus !== false) {
        if (state.area === 'campus') url.searchParams.delete('area'); else url.searchParams.set('area', state.area);
      }
    }
    window.history.replaceState(null, '', url);
  }
  return true;
}

function isClassroomSectionHitVisible(hit) {
  return !classroomSectionPlane || !classroomSectionObjects.has(hit.object) || classroomSectionPlane.distanceToPoint(hit.point) >= -1e-5;
}

function objectUnionBounds(ids) {
  const bounds = new THREE.Box3();
  for (const id of ids) {
    const entry = model.objects.find(object => object.id === id);
    if (entry) bounds.union(new THREE.Box3().setFromObject(entry.object3D));
  }
  return bounds.isEmpty() ? model.bounds.clone() : bounds;
}

function northEntranceBounds() {
  return objectUnionBounds(['main-entrance', 'gatehouse-west', 'gatehouse-east']);
}

function northSportsBounds() {
  return objectUnionBounds(['student-dining', 'north-sports-white-building']);
}

function focusNorthArea(area, view) {
  if (state.classrooms) setClassroomSection(false, undefined, undefined, { focus: false });
  state.area = area;
  $('structure-main-axis').setAttribute('aria-pressed', 'false');
  $('structure-library-science').setAttribute('aria-pressed', 'false');
  selectObject(null);
  setView(view);
}

function focusNorthEntrance(view = 'oblique') {
  focusNorthArea('north-entrance', view);
}

function focusNorthSports(view = 'oblique') {
  focusNorthArea('north-sports', view);
}

function libraryScienceBounds() {
  const bounds = new THREE.Box3();
  for (const id of ['science', 'library']) {
    const entry = model.objects.find(object => object.id === id);
    if (entry) bounds.union(new THREE.Box3().setFromObject(entry.object3D));
  }
  return bounds.isEmpty() ? model.bounds.clone() : bounds;
}

function focusLibraryScience(view = 'oblique') {
  if (state.classrooms) setClassroomSection(false, undefined, undefined, { focus: false });
  state.area = 'library-science';
  $('structure-library-science').setAttribute('aria-pressed', 'true');
  $('structure-main-axis').setAttribute('aria-pressed', 'false');
  setView(view);
}

function mainAxisBounds() {
  const bounds = new THREE.Box3();
  for (const object of model.objects) {
    if (object.type === 'building' || ['road', 'walkway', 'plaza', 'lane', 'curb', 'gate', 'fence'].includes(object.type)) {
      bounds.union(new THREE.Box3().setFromObject(object.object3D));
    }
  }
  return bounds.isEmpty() ? model.bounds.clone() : bounds;
}

function focusMainAxis(view = 'top') {
  if (state.classrooms) setClassroomSection(false, undefined, undefined, { focus: false });
  state.area = 'main-axis';
  $('structure-main-axis').setAttribute('aria-pressed', 'true');
  $('structure-library-science').setAttribute('aria-pressed', 'false');
  setView(view);
}

function focusTeachingBuilding(id) {
  if (!['boxue', 'lizhi', 'shiben', 'chaoyue', 'lizhi-shiben-elevated-link', 'boxue-chaoyue-elevated-link'].includes(id)) return;
  if (state.classrooms) {
    if (['boxue', 'lizhi'].includes(id)) { setClassroomSection(true, id, state.classroomFloor); return; }
    setClassroomSection(false, undefined, undefined, { focus: false });
  }
  if (['boxue', 'lizhi'].includes(id)) {
    state.classroomEntity = id; $('structure-classroom-building').value = id;
  }
  state.area = id;
  $('structure-main-axis').setAttribute('aria-pressed', 'false');
  $('structure-library-science').setAttribute('aria-pressed', 'false');
  selectObject(id); setView(id.endsWith('-elevated-link') ? 'top' : 'oblique');
}

function resetCampus() {
  if (state.classrooms) setClassroomSection(false, undefined, undefined, { focus: false });
  state.area = 'campus';
  $('structure-library-science').setAttribute('aria-pressed', 'false');
  $('structure-main-axis').setAttribute('aria-pressed', 'false');
  fitBounds(model.bounds);
}

function resourceUrl(value) {
  if (!value || typeof value !== 'string') return null;
  if (/^https?:\/\//.test(value)) return value;
  if (value.startsWith('/')) return resolveAppUrl(value);
  if (/^(?:\.\/)?(reference|artifacts|reconstruction)\//.test(value)) return resolveAppUrl(`/${value.replace(/^\.\//, '')}`);
  if (/^\.\//.test(value)) return value;
  return null;
}

function renderEvidence(entry) {
  const target = $('structure-selection-evidence');
  target.replaceChildren();
  const original = Array.isArray(entry.evidence) ? entry.evidence : entry.evidence ? [entry.evidence] : [];
  const records = [...new Set(original.flatMap(value => {
    if (typeof value !== 'string') return [value];
    const panorama = value.match(/^panorama:([^:]+)(?::.+)?$/);
    if (panorama) return [`pano:${panorama[1]}`];
    const combinedTimes = value.match(/^(aerial|immersive):([\d./]+)$/);
    if (combinedTimes?.[2].includes('/')) return combinedTimes[2].split('/').map(time => `${combinedTimes[1]}:${time}`);
    return [value];
  }))];
  if (!records.length) return;
  const caption = document.createElement('p');
  caption.className = 'evidence-caption';
  caption.textContent = '原片依据';
  target.append(caption);
  for (const value of records) {
    const reference = typeof value === 'string' ? value : value.id ?? value.sourceId;
    const panoramaSceneReference = typeof reference === 'string' ? reference.match(/^(pano:[^:]+):[^:]+$/)?.[1] : null;
    const mapped = reference ? model.metadata.evidenceFrames?.[reference]
      ?? (panoramaSceneReference ? model.metadata.evidenceFrames?.[panoramaSceneReference] : null) : null;
    const record = mapped ? { ...mapped, reference, ...(typeof value === 'object' ? value : {}) } : value;
    const item = document.createElement('div');
    item.className = 'evidence-entry';
    const text = typeof record === 'string' ? record : record.title ?? record.label ?? record.name ?? record.frameId ?? record.sourceFile ?? reference ?? '原片记录';
    const imagePath = typeof record === 'object' ? record.image ?? record.src ?? record.annotatedImage : /\.(jpe?g|png|webp)$/i.test(record) ? record : null;
    const link = resourceUrl(typeof record === 'string' ? record : record.url ?? record.path ?? imagePath);
    if (link) {
      const anchor = document.createElement('a');
      anchor.href = link;
      anchor.target = '_blank';
      anchor.rel = 'noopener';
      anchor.textContent = text;
      item.append(anchor);
    } else item.textContent = text;
    if (record.note) {
      const note = document.createElement('p'); note.textContent = record.note; item.append(note);
    }
    const image = resourceUrl(imagePath);
    if (image) {
      const button = document.createElement('button');
      button.type = 'button'; button.className = 'evidence-thumb'; button.setAttribute('aria-label', `查看${text}`);
      const img = document.createElement('img'); img.src = image; img.alt = text; img.loading = 'lazy';
      button.append(img);
      button.addEventListener('click', () => {
        $('structure-evidence-image').src = image;
        $('structure-evidence-image').alt = text;
        $('structure-evidence-caption').textContent = text;
        $('structure-image-dialog').showModal();
      });
      item.append(button);
    }
    target.append(item);
  }
}

async function refreshEvidenceFrames() {
  // Public source cards may be published while the dev server stays running.
  // Refresh their registry independently of cached JSON-module transforms.
  const results = await Promise.allSettled(['/reconstruction/structure/evidence-frames.json', '/reconstruction/panorama/evidence-frames.json', '/reconstruction/detailed/evidence-frames.json'].map(async path => {
    const response = await fetch(resolveAppUrl(path), { cache: 'no-store' });
    if (!response.ok) throw new Error(`Source registry unavailable: ${response.status}`);
    return resolveDeepUrls(await response.json());
  }));
  for (const result of results) if (result.status === 'fulfilled') Object.assign(model.metadata.evidenceFrames, result.value);
  const entry = model.objects.find(object => object.id === state.selected);
  if (entry) renderEvidence(entry);
}

function selectObject(id) {
  const entry = model.objects.find(object => object.id === id);
  state.selected = entry?.id ?? null;
  if (selectionBox) { scene.remove(selectionBox); selectionBox.geometry.dispose(); selectionBox.material.dispose(); selectionBox = null; }
  $('structure-inspector').hidden = !entry;
  for (const label of labels) label.element.setAttribute('aria-pressed', String(label.entry.id === state.selected));
  for (const button of $('structure-object-list').children) button.setAttribute('aria-pressed', String(button.dataset.objectId === state.selected));
  if (!entry) return;
  $('structure-selection-name').textContent = entry.name ?? entry.id;
  if ($('structure-selection-upload')) $('structure-selection-upload').dataset.uploadArea = entry.name ?? entry.id;
  $('structure-selection-type').textContent = { building: '建筑与院落', road: '道路', walkway: '步道', plaza: '铺地前场', garden: '庭园', gate: '门与屏障', fence: '围栏', curb: '路缘石', track: '运动场地', court: '可见球场', 'sports-surface': '场地与场线', 'panorama-station': '全景与航拍共同定位' }[entry.type] ?? '空间对象';
  $('structure-selection-reliability').textContent = reliabilityText(entry);
  const notes = $('structure-selection-notes'); notes.replaceChildren();
  for (const value of objectNotes(entry)) {
    const p = document.createElement('p'); p.textContent = noteText(value); notes.append(p);
  }
  renderEvidence(entry);
  selectionBox = new THREE.Box3Helper(new THREE.Box3().setFromObject(entry.object3D).expandByScalar(.25), '#8a6f4d');
  selectionBox.material.depthTest = false;
  if (state.classrooms && entry.id === state.classroomEntity) selectionBox.material.clippingPlanes = [classroomSectionPlane];
  selectionBox.renderOrder = 10;
  scene.add(selectionBox);
}

function setLayerVisibility(key, visible) {
  if (model.layers[key]) model.layers[key].visible = visible;
  const checkbox = document.querySelector(`[data-layer="${key}"]`);
  if (checkbox) checkbox.checked = visible;
}

async function togglePoints(visible) {
  state.points = visible;
  $('structure-points').checked = visible;
  $('point-size-control').hidden = !visible;
  $('structure-points-download').hidden = !visible;
  if (pointCloud) { pointCloud.visible = visible; setMode(state.mode); return; }
  if (!visible) return;
  if (!model.metadata.pointCloudUrl) { showToast('定位点尚未发布'); $('structure-points').checked = false; $('structure-points-download').hidden = true; state.points = false; return; }
  $('point-count').textContent = '加载中';
  try {
    if (!pointPromise) pointPromise = new PLYLoader().loadAsync(model.metadata.pointCloudUrl);
    const geometry = await pointPromise;
    if (!pointCloud) {
      // Three 0.170 PLYLoader already converts sRGB bytes into linear colors.
      // Keep that result; a second conversion would darken the evidence points.
      const color = geometry.getAttribute('color');
      const material = new THREE.PointsMaterial({ size: Number($('structure-point-size').value), vertexColors: !!color, color: color ? '#ffffff' : '#6b7769', sizeAttenuation: true });
      pointCloud = new THREE.Points(geometry, material);
      pointCloud.name = 'qualified-video-positioning-points';
      pointCloud.userData = { note: '原片多视角定位点，完整点集；没有据此填补未见表面。', coordinateSystem: 'x-east-y-up-z-south' };
      model.layers.evidence.add(pointCloud);
      $('point-count').textContent = geometry.getAttribute('position').count.toLocaleString('zh-CN');
    }
    pointCloud.visible = state.points;
    setMode(state.mode);
  } catch (error) {
    pointPromise = null; state.points = false; $('structure-points').checked = false;
    $('point-size-control').hidden = true; $('structure-points-download').hidden = true; $('point-count').textContent = '';
    showToast('定位点暂不可用，结构视图可继续查看');
    console.warn('Structure positioning points could not be loaded:', error.message);
  }
}

function updateLabels() {
  const rect = viewport.getBoundingClientRect();
  const occupied = [];
  const ordered = [...labels].sort((a, b) => Number(b.entry.id === state.selected) - Number(a.entry.id === state.selected));
  for (const label of ordered) {
    let visible = state.labels;
    for (let object = label.entry.object3D; object; object = object.parent) if (!object.visible) visible = false;
    const p = tempVector.fromArray(label.entry.position).project(camera);
    const x = (p.x * .5 + .5) * rect.width, y = (-p.y * .5 + .5) * rect.height;
    visible = visible && p.z > -1 && p.z < 1 && x > 35 && x < rect.width - 35 && y > 55 && y < rect.height - 40;
    if (visible) {
      const width = label.element.offsetWidth || 70;
      const box = { left: x - width / 2 - 3, right: x + width / 2 + 3, top: y - 13, bottom: y + 13 };
      if (box.left < 9 || box.right > rect.width - 9) visible = false;
      else if (occupied.some(other => !(box.right < other.left || box.left > other.right || box.bottom < other.top || box.top > other.bottom))) visible = false;
      else occupied.push(box);
    }
    label.element.style.display = visible ? '' : 'none';
    label.element.style.left = `${x}px`; label.element.style.top = `${y}px`;
  }
  const origin = controls.target.clone().project(camera);
  const north = controls.target.clone().add(new THREE.Vector3(0, 0, -10)).project(camera);
  const angle = Math.atan2((north.x - origin.x) * rect.width, (north.y - origin.y) * rect.height) * 180 / Math.PI;
  $('structure-north-arrow').style.transform = `rotate(${angle}deg)`;
}

function resize() {
  const { width, height } = viewport.getBoundingClientRect();
  if (!width || !height) return;
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  renderer.setSize(width, height);
}

function setupObjects() {
  $('structure-object-count').textContent = `${model.objects.length}项`;
  for (const entry of model.objects) {
    const button = document.createElement('button');
    button.type = 'button'; button.dataset.objectId = entry.id;
    button.textContent = entry.name ?? entry.id; button.setAttribute('aria-pressed', 'false');
    button.addEventListener('click', () => selectObject(entry.id));
    $('structure-object-list').append(button);
    if (entry.type !== 'building') continue;
    const element = document.createElement('button');
    element.type = 'button'; element.className = 'structure-label'; element.textContent = entry.name ?? entry.id;
    element.dataset.objectId = entry.id; element.setAttribute('aria-pressed', 'false');
    element.addEventListener('click', () => selectObject(entry.id));
    $('structure-label-layer').append(element);
    labels.push({ entry, element });
    entry.object3D.traverse(object => {
      if (!object.isMesh || !object.material) return;
      const materials = [object.material].flat().map(material => {
        const cloned = material.clone();
        materialRecords.push({ material: cloned, entry, original: material.color?.clone() ?? new THREE.Color('#e6e4dc') });
        return cloned;
      });
      object.material = Array.isArray(object.material) ? materials : materials[0];
    });
  }
}

function setupBoundaryNotes() {
  const metadata = model.metadata;
  const records = [
    ...(metadata.unresolvedLandmarks ?? []).map(relation => {
      const chineseNotes = [relation.reasonZh, relation.notesZh].flat().filter(Boolean);
      const title = relation.nameZh ?? relation.titleZh ?? relation.entityNameZh
        ?? (/[\u3400-\u9fff]/.test(relation.name ?? '') ? relation.name : '未决楼体关系');
      return {
        title,
        text: [...new Set(chineseNotes.map(noteText).filter(Boolean))].join(' ')
          || '楼体连接、边界或层数关系尚待原片核对。',
      };
    }),
    ...(metadata.unresolvedGroundFeatures ?? []).map(feature => ({
      title: feature.nameZh ?? feature.titleZh ?? feature.name ?? '一处地面边界',
      text: [feature.notesZh ?? feature.notes, feature.reliabilityZh ?? feature.reliability].map(noteText).filter(Boolean).join(' '),
    })),
    ...[metadata.otherLimits ?? []].flat().map(value => ({ text: noteText(value) })),
    ...[metadata.limitations ?? []].flat().map(value => ({ text: noteText(value) })),
  ].filter(record => record.text);
  if (!records.length) return;
  $('structure-boundaries').hidden = false;
  $('structure-boundary-count').textContent = `${records.length}项`;
  const container = $('structure-boundary-notes');
  for (const record of records) {
    const item = document.createElement('p');
    if (record.title) {
      const title = document.createElement('strong'); title.textContent = record.title;
      item.append(title, document.createElement('br'));
    }
    item.append(document.createTextNode(record.text));
    container.append(item);
  }
}

async function exportModel() {
  const button = $('structure-export');
  button.disabled = true;
  showToast('正在整理结构模型…');
  try {
    // glTF has no Three.visible equivalent. Export the structure independently
    // of temporary viewer toggles and keep uncertainty overlays / PLY separate.
    const structure = model.group.clone(true);
    for (const layer of [...structure.children]) if (layer.name === 'evidence') structure.remove(layer);
    structure.traverse(object => {
      if (!object.material) return;
      const materials = [object.material].flat().map(material => {
        if (!material.clippingPlanes?.length) return material;
        const complete = material.clone(); complete.clippingPlanes = null; return complete;
      });
      object.material = Array.isArray(object.material) ? materials : materials[0];
    });
    const buffer = await new GLTFExporter().parseAsync(structure, { binary: true, onlyVisible: false });
    const url = URL.createObjectURL(new Blob([buffer], { type: 'model/gltf-binary' }));
    const anchor = document.createElement('a'); anchor.href = url; anchor.download = 'handan-no1-congtai-structure.glb'; anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    showToast('结构模型已导出，包含证据状态说明');
  } catch (error) { showToast(`导出未完成：${error.message}`); }
  finally { button.disabled = false; }
}

function init() {
  scene = new THREE.Scene();
  scene.background = new THREE.Color('#eeeee5');
  camera = new THREE.PerspectiveCamera(42, 1, .4, 3500);
  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, logarithmicDepthBuffer: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.localClippingEnabled = true;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.25;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.domElement.setAttribute('aria-label', '校园结构与实景细节，可拖动旋转、滚轮缩放');
  renderer.domElement.setAttribute('tabindex', '0');
  viewport.prepend(renderer.domElement);
  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  controls.dampingFactor = .08;
  controls.maxPolarAngle = Math.PI / 2 - .025;
  controls.minDistance = 8; controls.maxDistance = 2200;
  const ambient = new THREE.HemisphereLight('#fffdf2', '#a5afa1', 2.2);
  scene.add(ambient);
  const sun = new THREE.DirectionalLight('#fff4df', 3);
  sun.position.set(-120, 210, -110);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.bias = -.0003;
  sun.shadow.normalBias = .12;
  scene.add(sun, sun.target);
  model = createStructureCampus();
  scene.add(model.group);
  if (model.bounds.isEmpty()) throw new Error('结构数据尚未生成，请稍后刷新。');
  const size = model.bounds.getSize(new THREE.Vector3());
  const center = modelCenter();
  const extent = Math.max(size.x, size.z) * .7;
  sun.target.position.copy(center);
  sun.position.copy(center).add(new THREE.Vector3(-extent * .7, extent * 1.35, -extent * .8));
  Object.assign(sun.shadow.camera, { left: -extent, right: extent, top: extent, bottom: -extent, near: .5, far: extent * 5 });
  sun.shadow.camera.updateProjectionMatrix();
  setupObjects(); setupBoundaryNotes();
  resize();
  const requestedParams = new URLSearchParams(window.location.search);
  const requestedArea = requestedParams.get('area') ?? 'road-network';
  if (requestedArea === 'library-science') focusLibraryScience();
  else if (['main-axis', 'road-network'].includes(requestedArea)) focusMainAxis();
  else if (['boxue', 'lizhi', 'shiben', 'chaoyue', 'lizhi-shiben-elevated-link', 'boxue-chaoyue-elevated-link'].includes(requestedArea)) focusTeachingBuilding(requestedArea);
  else if (requestedArea === 'north-entrance') focusNorthEntrance();
  else if (requestedArea === 'north-sports') focusNorthSports();
  else setView('oblique');
  setMode('white');
  if (model.metadata.frame?.limitations?.length) $('structure-status').textContent = '未观测边界保留空白 · 点击对象核对依据';
  if (requestedParams.get('classrooms') === '1') {
    settings.open = true;
    setClassroomSection(true, ['boxue', 'lizhi'].includes(requestedArea) ? requestedArea : 'boxue', requestedParams.get('floor') ?? 1);
  }
  $('structure-loading').hidden = true;

  $('mode-white').addEventListener('click', () => setMode('white'));
  $('mode-evidence').addEventListener('click', () => setMode('evidence'));
  $('structure-classrooms').addEventListener('change', event => setClassroomSection(event.target.checked));
  $('structure-classroom-building').addEventListener('change', event => setClassroomSection(true, event.target.value, state.classroomFloor));
  $('structure-classroom-floor').addEventListener('change', event => setClassroomSection(true, state.classroomEntity, event.target.value));
  $('structure-top').addEventListener('click', () => setView('top'));
  $('structure-oblique').addEventListener('click', () => setView('oblique'));
  $('structure-library-science').addEventListener('click', () => focusLibraryScience());
  $('structure-main-axis').addEventListener('click', () => focusMainAxis());
  $('structure-reset').addEventListener('click', resetCampus);
  $('structure-close-selection').addEventListener('click', () => selectObject(null));
  $('structure-focus-selection').addEventListener('click', () => {
    const entry = model.objects.find(o => o.id === state.selected);
    if (state.classrooms && entry?.id === state.classroomEntity) focusClassroomSection();
    else if (entry) fitBounds(new THREE.Box3().setFromObject(entry.object3D), state.view, true);
  });
  $('structure-labels').addEventListener('change', event => { state.labels = event.target.checked; });
  $('structure-points').addEventListener('change', event => togglePoints(event.target.checked));
  $('structure-point-size').addEventListener('input', event => { if (pointCloud) pointCloud.material.size = Number(event.target.value); });
  for (const checkbox of document.querySelectorAll('[data-layer]')) checkbox.addEventListener('change', () => setLayerVisibility(checkbox.dataset.layer, checkbox.checked));
  $('structure-export').addEventListener('click', exportModel);
  $('structure-close-image').addEventListener('click', () => $('structure-image-dialog').close());
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !$('structure-image-dialog').open && !document.getElementById('photo-upload-dialog')?.open) selectObject(null);
  });
  renderer.domElement.addEventListener('pointerdown', event => { lastPointer = [event.clientX, event.clientY]; });
  renderer.domElement.addEventListener('pointerup', event => {
    if (!lastPointer || Math.hypot(event.clientX - lastPointer[0], event.clientY - lastPointer[1]) > 6) return;
    const rect = renderer.domElement.getBoundingClientRect();
    pointer.set((event.clientX - rect.left) / rect.width * 2 - 1, -(event.clientY - rect.top) / rect.height * 2 + 1);
    raycaster.setFromCamera(pointer, camera);
    const hits = raycaster.intersectObject(model.group, true);
    for (const hit of hits) {
      let visible = true;
      for (let o = hit.object; o; o = o.parent) if (!o.visible) visible = false;
      if (!visible || !isClassroomSectionHitVisible(hit)) continue;
      for (let object = hit.object; object; object = object.parent) {
        const entry = model.objects.find(o => o.object3D === object);
        if (entry) { selectObject(entry.id); return; }
      }
    }
    selectObject(null);
  });
  const observer = new ResizeObserver(resize);
  observer.observe(viewport);
  renderer.setAnimationLoop(() => { controls.update(); updateLabels(); renderer.render(scene, camera); });
  window.__STRUCTURE_VIEWER__ = {
    scene, camera, renderer, controls, model, state, setView, setMode, selectObject, setLayerVisibility, togglePoints, focusLibraryScience, focusMainAxis, focusTeachingBuilding, focusNorthEntrance, focusNorthSports,
    setClassroomSection, isClassroomSectionHitVisible,
    getState: () => ({ ...state, layers: Object.fromEntries(Object.entries(model.layers).map(([key, group]) => [key, group.visible])) }),
  };
  window.__STRUCTURE_VIEWER__.evidenceReady = refreshEvidenceFrames();
  initPhotoUploadModal({ pageName: 'structure', autoOpen: true });
}

try { init(); }
catch (error) {
  $('structure-loading').hidden = true;
  $('structure-error').hidden = false;
  $('structure-error-message').textContent = error.message;
  console.error(error);
}
