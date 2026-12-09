import * as THREE from 'three';
import { resolveAppUrl, resolveDeepUrls } from './base-url.js';
import frame from './data/reconstructed-frame.json';
import landmarks from './data/reconstructed-landmarks.json';
import evidenceFrames from '../public/reconstruction/structure/evidence-frames.json';
import panoramaEvidence from '../public/reconstruction/panorama/evidence-frames.json';
import detailedEvidence from '../public/reconstruction/detailed/evidence-frames.json';
import panoramaRegistration from './data/panorama-registration.json';
import observatory from '../reference/spatial-layout/landmarks/science-observatory.json';
import { createStructureBuildings } from './structure-buildings.js';
import { createPanoramaDetails } from './panorama-details.js';
import { createObservedSports } from './structure-sports.js';
import { createGardenDetails, gardenObservations } from './garden-details.js';
import { createGardenBDetails, gardenBObservations } from './garden-b-details.js';
import mainAxis from './data/reconstructed-main-axis.json';
import northAxis from './data/reconstructed-north-axis.json';
import roadNetwork from './data/reconstructed-road-network.json';
import { createCirculationMaterials, applyGroundMaterialUVs } from './circulation-materials.js';
import { createEntranceDetails } from './entrance-details.js';
import northSports from './data/reconstructed-north-sports.json';
import elevatedLinks from './data/reconstructed-elevated-links.json';
import { createNorthSportsDetails } from './north-sports-details.js';
import { createSouthTeachingDetails, southTeachingDetailEvidence } from './south-teaching-details.js';
import { createUTeachingDetails, uTeachingDetailEvidence } from './u-teaching-details.js';
import { prepareBoxueStairDisplay, createBoxueCourtyardStair } from './boxue-courtyard-stair.js';
import { prepareLizhiStairDisplay, createLizhiCourtyardStair } from './lizhi-courtyard-stair.js';
import { createTeachingCourtGround } from './teaching-court-ground.js';
import {prepareInternalTeachingStairs,createInternalTeachingStairs} from './internal-teaching-stairs.js';
import {createUTeachingExterior,uTeachingExteriorEvidence} from './u-teaching-exterior.js';
import {prepareClassroomJunctions,createClassroomJunctions} from './classroom-junctions.js';
import {prepareClassroomInteriors,createClassroomInteriors} from './classroom-interiors.js';
import {paintTeachingWalkingSurfaces} from './teaching-walking-surfaces.js';

// All placement comes from the new video frame. This module deliberately has
// no dependency on map-layout.json or the previous procedural campus scene.
const palette = {
  ground: new THREE.MeshStandardMaterial({ color: '#e8e8df', roughness: 1 }),
  road: new THREE.MeshStandardMaterial({ color: '#b9bbb5', roughness: 1, side: THREE.DoubleSide }),
  walkway: new THREE.MeshStandardMaterial({ color: '#d2c9b8', roughness: 1, side: THREE.DoubleSide }),
  garden: new THREE.MeshStandardMaterial({ color: '#a9b49b', roughness: 1, side: THREE.DoubleSide }),
  hedge: new THREE.MeshStandardMaterial({ color: '#77876e', roughness: 1 }),
  tree: new THREE.MeshStandardMaterial({ color: '#9baa91', roughness: 1 }),
  trunk: new THREE.MeshStandardMaterial({ color: '#aaa395', roughness: 1 }),
  fence: new THREE.LineBasicMaterial({ color: '#536b69' }),
  track: new THREE.MeshStandardMaterial({ color: '#bdaca0', roughness: 1, side: THREE.DoubleSide }),
  field: new THREE.MeshStandardMaterial({ color: '#b2bca7', roughness: 1, side: THREE.DoubleSide }),
  paint: new THREE.LineBasicMaterial({ color: '#faf9f4' }),
  estimated: new THREE.LineDashedMaterial({ color: '#a17b4e', dashSize: 1.5, gapSize: 1 }),
};

function surface(polygon, material, y = .06, materialUVs = false, holes = []) {
  if (!polygon?.length) return null;
  const shape = new THREE.Shape(polygon.map(([x, z]) => new THREE.Vector2(x, -z)));
  for (const hole of holes) shape.holes.push(new THREE.Path(hole.map(([x, z]) => new THREE.Vector2(x, -z))));
  const mesh = new THREE.Mesh(new THREE.ShapeGeometry(shape), material);
  if (materialUVs) applyGroundMaterialUVs(mesh.geometry);
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.y = y;
  mesh.receiveShadow = true;
  return mesh;
}

function curbGeometry(feature, material) {
  const group = new THREE.Group();
  for (let i = 1; i < feature.polyline.length; i++) {
    const a = feature.polyline[i - 1], b = feature.polyline[i];
    const dx = b[0] - a[0], dz = b[1] - a[1];
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(Math.hypot(dx, dz), feature.height, feature.width), material);
    mesh.position.set((a[0] + b[0]) / 2, feature.baseY + feature.height / 2, (a[1] + b[1]) / 2);
    mesh.rotation.y = -Math.atan2(dz, dx);
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.userData = { entityId: feature.id, partId: `${feature.id}-${i}`, sourceData: feature.sourceData };
    group.add(mesh);
  }
  return group;
}

function line(points, material, y = .15, close = false) {
  const vertices = points.map(p => new THREE.Vector3(p[0], p.length > 2 ? p[1] : y, p.length > 2 ? p[2] : p[1]));
  if (close) vertices.push(vertices[0].clone());
  const mesh = new THREE.Line(new THREE.BufferGeometry().setFromPoints(vertices), material);
  if (material.isLineDashedMaterial) mesh.computeLineDistances();
  return mesh;
}

function ribbon(points, width) {
  const pos = [], indices = [];
  for (let i = 0; i < points.length; i++) {
    const previous = points[Math.max(0, i - 1)], next = points[Math.min(points.length - 1, i + 1)];
    const dx = next[0] - previous[0], dz = next[1] - previous[1], length = Math.hypot(dx, dz);
    if (!length) throw new Error('A route has a zero-length direction');
    const nx = -dz / length * width / 2, nz = dx / length * width / 2;
    pos.push(points[i][0] + nx, .08, points[i][1] + nz, points[i][0] - nx, .08, points[i][1] - nz);
    if (i) {
      const k = i * 2;
      indices.push(k - 2, k - 1, k, k - 1, k + 1, k);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

function fence(feature) {
  const group = new THREE.Group(), points = feature.polyline;
  const height = feature.height ?? 1.8;
  for (const y of [.2, height * .5, height]) group.add(line(points, palette.fence, y));
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1], b = points[i], n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 3));
    for (let j = 0; j <= n; j++) {
      const x = a[0] + (b[0] - a[0]) * j / n, z = a[1] + (b[1] - a[1]) * j / n;
      group.add(line([[x, 0, z], [x, height, z]], palette.fence));
    }
  }
  return group;
}

function sports(feature) {
  const group = new THREE.Group();
  if (feature.polygon) group.add(surface(feature.polygon, palette.track));
  if (feature.innerPolygon) {
    group.add(surface(feature.innerPolygon, palette.field, .09));
    group.add(line(feature.innerPolygon, palette.paint, .13, true));
  }
  // Painted paths come from observed markings. No assumed standard 400 m track.
  for (const marking of feature.markings ?? []) group.add(line(marking.points, palette.paint, .14, marking.closed));
  return group;
}

function landmarkObjects() {
  const result = new Map();
  for (const part of landmarks.features ?? []) {
    if (!result.has(part.entityId)) result.set(part.entityId, {
      id: part.entityId, name: part.entityId === 'science' ? '科学馆' : part.entityId === 'library' ? '图书馆' : part.entityId === 'lab' ? '场边长楼（实验楼组）' : part.entityId === 'science-north-hall' ? '蓝顶大厅' : part.name,
      type: 'building', parts: [], evidence: [], reliability: '视频屋面反投影，檐口与墙脚尚有估算', notes: [],
    });
    const entity = result.get(part.entityId);
    entity.parts.push(part);
    entity.evidence.push(...(part.evidence ?? []));
    entity.notes.push(part.notesZh ?? part.notes);
  }
  return [...result.values()].map(o => ({ ...o, evidence: [...new Set(o.evidence)],
    notesZh: landmarks.entityNotes?.[o.id] ?? [...new Set(o.notes.filter(Boolean))] }));
}

function addObservatory(parent) {
  if (!parent) return;
  const data = observatory, detail = data.geometry;
  const sourceCenter = [...data.center];
  const displayCenter = [landmarks.scienceFoyerGeometry?.observatoryDisplayCenterX ?? data.center[0], data.center[1]];
  const material = new THREE.MeshStandardMaterial({ color: '#dce0dc', roughness: 1 });
  const edgeMaterial = new THREE.LineBasicMaterial({ color: '#76827c', transparent: true, opacity: .4 });
  const attach = (geometry, name, y) => {
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(displayCenter[0], y, displayCenter[1]);
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.name = name;
    mesh.userData = { entityId: 'science', partId: name, kind: 'observatory', reliability: data.confidence,
      evidence: data.evidence.referenceSeconds.map(seconds => `aerial:${seconds}`), geometrySource: 'science-observatory.json',
      measuredSourceCenterXZ: sourceCenter, interpretedDisplayCenterXZ: displayCenter,
      displayTranslationXZ: [displayCenter[0] - sourceCenter[0], 0],
      placementPolicyZh: '源观测中心不改；仅解释性圆顶primitive沿X与当前主路/门厅中轴对齐，Y/Z与尺寸保持。' };
    const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geometry, 25), edgeMaterial);
    mesh.add(edges); parent.add(mesh); return mesh;
  };
  const cylinder = (name, radius, bottom, top) => attach(new THREE.CylinderGeometry(radius, radius, top - bottom, 48), name, (bottom + top) / 2);
  cylinder('observatory-base-tower', data.towerRadius, data.baseY, data.ringY);
  cylinder('observatory-projecting-ring', detail.outerRingRadius, data.ringY, detail.outerRingUpperYEstimate);
  cylinder('observatory-upper-drum', data.towerRadius, detail.outerRingUpperYEstimate, detail.domeBaseY);
  cylinder('observatory-shell-skirt', data.radius, detail.domeBaseY, detail.sphereCenterY);
  attach(new THREE.SphereGeometry(data.radius, 48, 20, 0, Math.PI * 2, 0, Math.PI / 2), 'observatory-upper-shell', detail.sphereCenterY);
  parent.userData.observatory = { confidence: data.confidence, source: 'reference/spatial-layout/landmarks/science-observatory.json',
    measuredSourceCenterXZ: sourceCenter, interpretedDisplayCenterXZ: displayCenter,
    displayTranslationXZ: [displayCenter[0] - sourceCenter[0], 0], sourceMeasurementsUnchanged: true };
}

export function createStructureCampus() {
  const group = new THREE.Group();
  group.name = 'congtai-campus-video-structure';
  const layers = Object.fromEntries(['buildings', 'roads', 'landscape', 'sports', 'evidence'].map(key => {
    const layer = new THREE.Group(); layer.name = key; group.add(layer); return [key, layer];
  }));
  const objectData = prepareClassroomInteriors(prepareClassroomJunctions(prepareInternalTeachingStairs(prepareLizhiStairDisplay(prepareBoxueStairDisplay([...frame.objects.filter(o => o.type === 'building'), ...landmarkObjects(), ...(northAxis.objects ?? []), ...(roadNetwork.objects ?? []),
    ...northSports.objects.filter(o => o.renderByDefault !== false), ...elevatedLinks.objects])))));
  const buildingGroup = createStructureBuildings(objectData, { edges: true,
    colorsByEntity: { 'student-dining': '#d1c9b5' } });
  addObservatory(buildingGroup.children.find(o => o.userData.entityId === 'science'));
  layers.buildings.add(buildingGroup);
  const objects = [];
  for (const data of objectData) {
    const object3D = buildingGroup.children.find(o => o.userData.entityId === data.id || o.userData.id === data.id);
    if (!object3D) continue;
    const box = new THREE.Box3().setFromObject(object3D), center = box.getCenter(new THREE.Vector3());
    const panoramaScenes = panoramaRegistration.entityScenes[data.id] ?? [];
    objects.push({ ...data, evidence: [...new Set([...(data.evidence ?? []), ...panoramaScenes.map(id => `pano:${id}`)])],
      object3D, position: [center.x, box.max.y + 2, center.z] });
  }
  const unresolvedContacts = (landmarks.unresolved ?? []).filter(note => note.campusPolygon).map(note => ({
    ...note, name: note.nameZh ?? '两馆后侧接合待核区', kind: 'uncertain-building-contact',
    polygon: note.campusPolygon, notesZh: note.reasonZh ?? note.notesZh,
    reliability: '树冠遮挡；虚线仅标待核范围，不代表连接楼足迹',
  }));
  const features = [...(frame.features ?? []), ...(landmarks.groundFeatures ?? []), ...(landmarks.unresolvedGroundFeatures ?? []),
    ...unresolvedContacts, ...(frame.objects ?? []).filter(o => o.type !== 'building'), ...mainAxis.features,
    ...northAxis.features.map(feature => ({ ...feature, sourceData: 'src/data/reconstructed-north-axis.json' })), ...roadNetwork.features];
  const supersededGroundIds = new Set([...mainAxis.supersededGroundFeatureIds, ...(northAxis.supersededGroundFeatureIds ?? []), ...roadNetwork.supersededGroundFeatureIds]);
  const circulationMaterials = createCirculationMaterials();
  for (const feature of features) {
    // This older trace used the same registered 68 s frame. The reviewed
    // garden now supplies its separated paving/platform/hedge observations.
    if (feature.id === 'aerial-coarse-068000-right-walk-visible') continue;
    if (supersededGroundIds.has(feature.id)) continue;
    let mesh, layer;
    const kind = feature.kind ?? feature.type;
    if (['road', 'walkway', 'plaza', 'lane'].includes(kind)) {
      layer = layers.roads;
      const gardenWallWalk = ['garden-a-shiben-side-walk', 'garden-b-chaoyue-wall-walk'].includes(feature.id);
      const material = gardenWallWalk ? circulationMaterials.hexPaving :
        (feature.materialRole && circulationMaterials[feature.materialRole]) || (kind === 'walkway' || kind === 'plaza' ? palette.walkway : palette.road);
      mesh = feature.polygon ? surface(feature.polygon, material, feature.surfaceY ?? .06, Boolean(feature.materialRole), feature.holes ?? []) : feature.polyline?.length >= 2 ? new THREE.Mesh(ribbon(feature.polyline, feature.width ?? 2), material) : null;
    } else if (kind === 'curb') {
      layer = layers.roads;
      mesh = curbGeometry(feature, circulationMaterials.curb);
    } else if (['garden', 'grass', 'flowerbed'].includes(kind)) {
      layer = layers.landscape;
      mesh = surface(feature.polygon, palette.garden, .07);
    } else if (kind === 'hedge' && feature.polygon) {
      layer = layers.landscape;
      const shape = new THREE.Shape(feature.polygon.map(([x, z]) => new THREE.Vector2(x, -z)));
      mesh = new THREE.Mesh(new THREE.ExtrudeGeometry(shape, { depth: feature.height ?? .6, bevelEnabled: false }), palette.hedge);
      mesh.rotation.x = -Math.PI / 2;
      mesh.castShadow = true;
    } else if (['fence', 'gate'].includes(kind) && feature.polyline?.length >= 2) {
      layer = layers.roads;
      mesh = fence(feature);
    } else if (kind === 'uncertain-ground-patch' && feature.polygon) {
      layer = layers.evidence;
      mesh = line(feature.polygon, palette.estimated, .18, true);
    } else if (kind === 'uncertain-building-contact' && feature.polygon) {
      layer = layers.evidence;
      // Raise the review outline above the lower roofs so it remains visible.
      // It is excluded from the structural export with the whole evidence layer.
      mesh = line(feature.polygon, palette.estimated, 13, true);
    } else if (['sports', 'track', 'athletics', 'field'].includes(kind)) {
      layer = layers.sports;
      mesh = sports(feature);
    }
    if (!mesh) continue;
    mesh.name = feature.id;
    mesh.userData = { entityId: feature.id, partId: feature.id, name: feature.name, type: kind, evidence: feature.evidence,
      reliability: feature.reliability, sourceData: feature.sourceData, sourceAnnotations: feature.sourceAnnotations, notesZh: feature.notesZh,
      access: feature.access, inferred: feature.inferred, estimatedBoundaryUncertaintyMetres: feature.estimatedBoundaryUncertaintyMetres,
      passagePartId: feature.passagePartId };
    layer.add(mesh);
    const box = new THREE.Box3().setFromObject(mesh), center = box.getCenter(new THREE.Vector3());
    const panoramaScenes = panoramaRegistration.entityScenes[feature.id] ?? [];
    const featureEvidence = (feature.evidence ?? []).map(value => typeof value === 'string' ? value.replace(/^panorama:([^:]+)(?::[frblud])?$/, 'pano:$1') : value);
    objects.push({ ...feature, evidence: [...new Set([...featureEvidence, ...panoramaScenes.map(id => `pano:${id}`)])],
      type: kind, object3D: mesh, position: [center.x, box.max.y + 2, center.z] });
  }
  for (const station of panoramaRegistration.stations) {
    const marker = new THREE.Group();
    marker.name = station.id;
    marker.userData = { ...station, type: 'panorama-station', entityId: station.id };
    const sphere = new THREE.Mesh(new THREE.SphereGeometry(.7, 16, 10), new THREE.MeshStandardMaterial({ color: '#9a6e3c' }));
    sphere.position.fromArray(station.position);
    marker.add(sphere);
    const direction = new THREE.Vector3(0, 0, 1).applyMatrix3(new THREE.Matrix3().fromArray(station.cameraToWorld.flat()).transpose());
    direction.y = 0; direction.normalize();
    const center = new THREE.Vector3().fromArray(station.position);
    marker.add(line([center.toArray(), center.clone().addScaledVector(direction, 5).toArray()], palette.estimated));
    layers.evidence.add(marker);
    objects.push({ ...station, type: 'panorama-station', object3D: marker,
      position: [station.position[0], station.position[1] + 2, station.position[2]] });
  }
  const observedSports = createObservedSports();
  layers.sports.add(observedSports.group);
  objects.push(...observedSports.objects);
  const observedGardens = createGardenDetails();
  observedGardens.add(createGardenBDetails());
  layers.landscape.add(observedGardens);
  for (const object3D of observedGardens.children) {
    const data = [...gardenObservations.gardens.filter(garden => garden.features.length), gardenBObservations].find(garden => garden.id === object3D.userData.entityId);
    if (!data) continue;
    const box = new THREE.Box3().setFromObject(object3D), center = box.getCenter(new THREE.Vector3());
    objects.push({ ...data, type: 'garden', object3D, reliabilityZh: '有注册航拍支持的局部铺地和绿化边；高度及遮挡边界仍含估算',
      notesZh: ['仅显示源图可见部分；空白处仍待核实。', data.id === 'garden-lizhi-shiben'
        ? 'V形棚架柱脚和高度尚不明确，本轮保留原图，未加入实体。'
        : '像台位置与顶部包络有跨帧核对；本轮只加入前方铺地和红边，雕塑表面及三圆棚仍保留影像依据。'],
      position: [center.x, box.max.y + 2, center.z] });
  }
  const entranceDetails = createEntranceDetails();
  layers.buildings.add(entranceDetails.group);
  objects.push(...entranceDetails.objects);
  const northSportsDetails = createNorthSportsDetails(objects);
  const detailController = createPanoramaDetails({ objects, group });
  const southTeachingDetails = createSouthTeachingDetails({ objects, group });
  const uTeachingDetails = createUTeachingDetails({ objects, group });
  const boxueStair = createBoxueCourtyardStair(objects);
  const lizhiStair = createLizhiCourtyardStair(objects);
  const teachingCourtGround = createTeachingCourtGround({objects,group});
  const internalTeachingStairs = createInternalTeachingStairs(objects);
  const uTeachingExterior = createUTeachingExterior(objects);
  const classroomJunctions = createClassroomJunctions(objects);
  const classroomInteriors = createClassroomInteriors(objects);
  const teachingWalkingSurfaces = paintTeachingWalkingSurfaces(objects);
  for (const object of objects.filter(entry => ['shiben', 'chaoyue'].includes(entry.id))) {
    const facadeSources = southTeachingDetailEvidence.facades.filter(facade => facade.entityId === object.id)
      .flatMap(facade => facade.sourceIds)
      .map(value => value.replace(/^panorama:([^:]+)(?::[frblud])?$/, 'pano:$1'));
    object.evidence = [...new Set([...(object.evidence ?? []), ...facadeSources])];
    object.object3D.userData.evidence = object.evidence;
    object.sourceVisibleFacades = southTeachingDetailEvidence.facades.filter(facade => facade.entityId === object.id)
      .map(({ id, edgeIndex, confidence }) => ({ id, edgeIndex, confidence }));
  }
  for (const object of objects.filter(entry => ['boxue', 'lizhi'].includes(entry.id))) {
    const facades = uTeachingDetailEvidence.facades.filter(facade => facade.entityId === object.id);
    const facadeSources = facades.flatMap(facade => facade.sourceIds)
      .map(value => value.replace(/^panorama:([^:]+)(?::[frblud])?$/, 'pano:$1'));
    object.evidence = [...new Set([...(object.evidence ?? []), ...facadeSources])];
    object.object3D.userData.evidence = object.evidence;
    object.sourceVisibleFacades = facades.map(({ id, edgeIndex, confidence }) => ({ id, edgeIndex, confidence }));
    const exteriorSources=uTeachingExteriorEvidence.facades.filter(f=>f.entityId===object.id).flatMap(f=>f.sourceIds);
    object.evidence=[...new Set([...object.evidence,...exteriorSources])];object.object3D.userData.evidence=object.evidence;
  }
  const bounds = new THREE.Box3().setFromObject(group);
  const center = bounds.getCenter(new THREE.Vector3()), size = bounds.getSize(new THREE.Vector3());
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(size.x + 24, size.z + 24), palette.ground);
  ground.rotation.x = -Math.PI / 2;
  ground.position.set(center.x, -.06, center.z);
  ground.receiveShadow = true;
  ground.name = 'neutral-surrounding-ground';
  group.add(ground);
  // Ground is neutral. Unobserved gaps are not automatically filled with grass.
  group.userData = { schemaVersion: 1, axes: frame.axes, reliability: frame.reliability,
    coordinateSource: 'video-multiview-ground-frame', satelliteRole: 'loose prior only',
    sourceData: 'src/data/reconstructed-frame.json', limitations: frame.limitations,
    generatedAt: frame.generatedAt, surfacePolicy: 'Interpreted structural white model, not a photogrammetric surface or survey',
    observedDetails: detailController.userData,
    observedEntrance: entranceDetails.metadata,
    observedNorthSports: { sourceData: 'src/data/reconstructed-north-sports.json', sourceModel: northSports.sourceModel,
      actualLocalModel: northSports.actualLocalModel, limitationsZh: northSports.limitationsZh,
      architecturalDetails: northSportsDetails,
      unrenderedCandidateIds: northSports.objects.filter(o => o.renderByDefault === false).map(o => o.id) },
    observedSouthTeachingFacades: southTeachingDetails.userData,
    observedUTeachingFacades: uTeachingDetails.userData,
    observedBoxueStair: boxueStair?.userData,
    observedLizhiStair: lizhiStair?.userData,
    observedTeachingCourtGround: teachingCourtGround.userData,
    observedInternalTeachingStairs: internalTeachingStairs.userData,
    observedUTeachingExterior:uTeachingExterior.userData,
    observedClassroomJunctions:classroomJunctions.userData,
    classroomInteriors:classroomInteriors.userData,
    teachingWalkingSurfaces:teachingWalkingSurfaces.userData,
    observedSports: observedSports.metadata,
    observedGardens: { ...observedGardens.userData, additionalSourceData: 'src/data/reconstructed-garden-b.json',
      partialGardenIds: ['garden-lizhi-shiben', 'garden-boxue-chaoyue'],
      supersededGroundFeatureIds: ['aerial-coarse-068000-right-walk-visible'] },
    observedCirculation: { sourceData: 'src/data/reconstructed-main-axis.json', limitationsZh: mainAxis.limitationsZh,
      arterialStraightening: mainAxis.arterialStraightening,
      additionalSourceData: 'src/data/reconstructed-north-axis.json',
      supersededGroundFeatureIds: [...supersededGroundIds], connectionEndpoints: mainAxis.connectionEndpoints },
    unresolvedLandmarks: landmarks.unresolved ?? [],
    reviewedGeometry: (landmarks.reviewedFeatureSets ?? []).map(({ path, partIds, reasonZh, limitations }) => ({ path, partIds, reasonZh, limitations })) };
  return { group, objects, bounds, layers, detailController, southTeachingDetails, uTeachingDetails, boxueStair, lizhiStair, teachingCourtGround, internalTeachingStairs, uTeachingExterior, classroomJunctions, classroomInteriors, teachingWalkingSurfaces, metadata: { ...group.userData, ...frame.metadata, controls: frame.controls,
    evidenceFrames: resolveDeepUrls({ ...evidenceFrames, ...panoramaEvidence, ...detailedEvidence }), panoramaRegistration,
    pointCloudUrl: resolveAppUrl('/reconstruction/structure/campus-qualified.ply'), frame, unresolvedLandmarks: landmarks.unresolved ?? [],
    unresolvedGroundFeatures: landmarks.unresolvedGroundFeatures ?? [] } };
}
