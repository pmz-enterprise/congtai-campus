import * as THREE from 'three';
import boundaryData from './data/campus-boundary.json';
import mapData from './data/map-layout.json';
import { createGate, consolidate } from './campus.js';
import { createScienceHall, createLibrary } from './landmarks.js';
import { createVideoBuilding } from './video-buildings.js';
import { createVideoLandscape, createWallIvy } from './video-landscape.js';
import { createVideoSports } from './video-sports.js';
import { videoMaterials, metreUvs } from './video-materials.js';
import { MAP_REFERENCE, GEO_ORIGIN, mapPixelToLocal, lonLatToLocal, footprintTransform } from './geography.js';
import { CAMPUS_SPEC, RECONSTRUCTION_NOTE } from './campus-data.js';

const feature = id => mapData.features.find(item => item.id === id);
const boundary = boundaryData.features.find(item => item.properties.osm_id === '1466153441').geometry.coordinates[0].map(lonLatToLocal);

function box(parent, size, position, material, rotation = 0) {
  const geometry = new THREE.BoxGeometry(...size); if (material.userData.worldTexture) metreUvs(geometry);
  const mesh = new THREE.Mesh(geometry, material); mesh.position.set(...position); mesh.rotation.y = rotation;
  mesh.castShadow = mesh.receiveShadow = true; parent.add(mesh); return mesh;
}
function solid(parent, points, height, material, y = 0) {
  const shape = new THREE.Shape(points.map(([x, z]) => new THREE.Vector2(x, -z)));
  const geometry = new THREE.ExtrudeGeometry(shape, { depth: height, bevelEnabled: false, steps: 1 });
  geometry.rotateX(-Math.PI / 2); if (material.userData.worldTexture) metreUvs(geometry);
  const mesh = new THREE.Mesh(geometry, material); mesh.position.y = y; mesh.castShadow = mesh.receiveShadow = true; parent.add(mesh); return mesh;
}
function path(parent, pixels, width, material, y = .1) {
  const points = pixels.map(mapPixelToLocal);
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1], b = points[i], dx = b[0] - a[0], dz = b[1] - a[1];
    box(parent, [Math.hypot(dx, dz) + .1, .07, width], [(a[0] + b[0]) / 2, y, (a[1] + b[1]) / 2], material, -Math.atan2(dz, dx));
  }
}

function groundAndRoads() {
  const group = new THREE.Group(), m = videoMaterials(); group.name = '底图约束的地面与校园道路';
  group.userData = { referenceIds: ['esri-wayback-2017', 'osm-boundary', 'video-immersive-season'], note: '边界与道路从底图起步，地面观感按主视频；植被在另一个分组保留视频证据。' };
  solid(group, boundary, .4, m.concrete, -.43);
  solid(group, boundary, .06, m.grass, -.04);
  path(group, feature('gate-approach').pathPixels, 8, m.asphalt, .11);
  path(group, [[320, 194], [608, 224]], 17, m.asphalt);
  const crossPaths = [
    [[438, 258], [515, 267], [580, 275]], [[439, 313], [508, 321], [575, 329]],
    [[437, 350], [505, 359], [573, 366]], [[428, 397], [498, 405], [551, 410]],
    [[432, 248], [417, 401]],
  ];
  for (const pixels of crossPaths) { path(group, pixels, 7.3, m.brick, .09); path(group, pixels, 4.2, m.asphalt, .14); }
  solid(group, [[478, 365], [554, 374], [549, 404], [475, 396]].map(mapPixelToLocal), .07, m.brick, .08);
  return consolidate(group);
}

function placeLibrary() {
  const item = feature('library'), group = consolidate(createLibrary());
  const transform = footprintTransform(item.footprintPixels);
  const bounds = new THREE.Box3().setFromObject(group), size = bounds.getSize(new THREE.Vector3()), center = bounds.getCenter(new THREE.Vector3());
  const wrapper = new THREE.Group(); wrapper.name = group.name;
  wrapper.userData = { ...group.userData, id: 'library', title: '图书馆', kind: 'reference', referenceIds: item.evidenceIds,
    confidence: '航拍与地面视频交叉核对 · 尺寸估算', footprintPixels: item.footprintPixels,
    placementEvidence: item.placementEvidence, facadeEvidence: item.facadeEvidence, previousIncorrectFootprintPixels: item.previousIncorrectFootprintPixels,
    description: '从北门入校看，图书馆位于中轴左侧（东侧），西端弧形大厅朝向中轴，三层长翼向东延伸。完整体量参照鸟瞰120、145、150秒，蓝玻璃入口、弧形台阶与银栅门参照主视频208秒。玻璃保持校友确认的弧面侧。模型尺寸与背面细节仍为估算。',
    videoRefined: true, observedFloors: 3 };
  group.position.set(-center.x, 0, -center.z); wrapper.add(group);
  // Scale the full long wing to its aerially checked envelope. The geometry
  // owns the glazing partition; neither the curve nor wordmarks are mirrored.
  wrapper.scale.set(transform.depth / size.x, item.heightEstimate / size.y, transform.width / size.z);
  wrapper.rotation.y = transform.rotation + item.rotationRadians; wrapper.position.set(...transform.position);
  return wrapper;
}

function scienceComplex() {
  const group = new THREE.Group(); group.name = '科学馆';
  group.userData = { id: 'science', title: '科学馆', kind: 'reference', referenceIds: ['science', 'video-science-front', 'video-aerial-layout', 'video-aerial-2023', 'esri-wayback-2017'],
    confidence: '航拍与地面视频交叉核对 · 尺寸估算', videoRefined: true, observedFloors: 3,
    description: '三层后横楼、天文圆顶、北向褐色弧形门厅以及西侧三角采光顶参照航拍和地面视频分别重建。已纠正早期将前门厅误作圆顶锚点的放置：后部圆顶与前亭各有独立位置。尺度、被遮挡连接及屋顶投影偏移仍为估算。' };
  const main = consolidate(createScienceHall()); main.rotation.y = Math.PI - .08;
  const dome = mapPixelToLocal(feature('science-dome').pointPixels);
  const domeOffset = new THREE.Vector3(0, 0, -2.1).applyAxisAngle(new THREE.Vector3(0, 1, 0), main.rotation.y);
  main.position.set(dome[0] - domeOffset.x, 0, dome[1] - domeOffset.z); group.add(main);
  const wingPixels = [[446, 382], [469, 385], [466, 419], [439, 415]];
  group.add(createVideoBuilding({ id: 'science-west-wing', name: '科学馆西侧采光厅', footprintPixels: wingPixels, heightEstimate: 8.5, evidenceIds: ['video-aerial-layout'], note: '三绿色采光顶所在西翼，高度与连接边缘按航拍估算。' }));
  const transform = footprintTransform(wingPixels), lights = new THREE.Group();
  for (let i = 0; i < 3; i++) {
    const roof = new THREE.Mesh(new THREE.ConeGeometry(4.2, 4.2, 4, 1, true), new THREE.MeshStandardMaterial({ color: '#35756b', roughness: .25, metalness: .36, side: THREE.DoubleSide }));
    roof.position.set((i - 1) * 5.4, 10.6, 0); roof.rotation.y = Math.PI / 4; lights.add(roof);
    const edge = new THREE.LineSegments(new THREE.EdgesGeometry(roof.geometry), new THREE.LineBasicMaterial({ color: '#467d64' })); edge.position.copy(roof.position); edge.rotation.copy(roof.rotation); lights.add(edge);
  }
  lights.rotation.y = transform.rotation + Math.PI / 2; lights.position.set(...transform.position); group.add(lights);
  return group;
}

function stageAtField(building, item) {
  const m = videoMaterials(), corners = item.footprintPixels.map(mapPixelToLocal);
  const a = corners[3], b = corners[0], dx = b[0] - a[0], dz = b[1] - a[1], rotation = -Math.atan2(dz, dx), t = .47;
  const stage = new THREE.Group(); stage.name = '场边长楼 · 主席台'; stage.position.set(a[0] + dx * t, 0, a[1] + dz * t); stage.rotation.y = rotation; building.add(stage);
  box(stage, [15.6, 5.3, .13], [0, 3.5, -.32], m.dark);
  box(stage, [17.0, .55, 1.9], [0, 7.0, -.65], m.tile);
  box(stage, [16.5, 1.0, 1.5], [0, .5, -.65], m.concrete);
  for (const side of [-1, 1]) box(stage, [.55, 6.2, .65], [side * 7.9, 3.9, -.85], m.white);
  for (let i = 0; i < 3; i++) box(stage, [4, .15, 1.0 - i * .24], [10, .15 + i * .15, -.8 + i * .15], m.concrete);
  stage.userData.note = '主席台开口与平台参照航拍110秒，细尺寸估算。';
}

export function createCampus() {
  const model = new THREE.Group(); model.name = '邯郸一中丛台老校区_视频参考复原';
  model.userData = { targetYear: null, reconstruction: CAMPUS_SPEC.reconstruction, referencePeriod: CAMPUS_SPEC.referencePeriod,
    season: CAMPUS_SPEC.season, mainVideo: CAMPUS_SPEC.mainVideo, videoRefined: true, disclaimer: RECONSTRUCTION_NOTE,
    geography: { origin: GEO_ORIGIN, axes: 'x East / y Up / z South', mapReference: MAP_REFERENCE },
    boundarySource: 'https://www.openstreetmap.org/way/1466153441', boundaryDate: '2026-01-11', limitations: mapData.limitations,
    corrections: mapData.corrections, reconstructionMethod: 'Unverified historical-image parametric draft. Building placement, connectivity, roads and vegetation remain under review; independent video geometry is audited separately at reconstruction.html.' };
  model.add(groundAndRoads(), createVideoLandscape()); const landmarks = [];
  const add = object => { model.add(object); landmarks.push(object); };
  const gate = createGate(), gatePoint = mapPixelToLocal(feature('gate').pointPixels);
  gate.position.set(gatePoint[0], 0, gatePoint[1]); gate.rotation.y = Math.PI - .11; gate.scale.setScalar(.8);
  gate.userData.referenceIds = [...new Set([...gate.userData.referenceIds, 'video-gate', 'esri-wayback-2017', 'exam-map-2023'])]; add(gate);
  add(scienceComplex()); add(placeLibrary()); add(createVideoSports());
  const alias = { boxue: 'teaching', lizhi: 'activity', shiben: 'shiben', chaoyue: 'chaoyue', lab: 'laboratory', 'dorm-male': 'boys', 'dorm-female': 'girls', 'south-annex': 'trackside', 'northwest-annex': 'northwest' };
  for (const [id, appId] of Object.entries(alias)) {
    const item = feature(id), building = createVideoBuilding(item); building.userData.id = appId;
    if (id === 'dorm-male') building.userData.referenceIds = [...new Set([...building.userData.referenceIds, 'video-portrait'])];
    if (id === 'lizhi') building.userData.referenceIds = [...new Set([...building.userData.referenceIds, 'video-lizhi-courtyard'])];
    if (id === 'shiben' || id === 'chaoyue') building.add(createWallIvy(item));
    if (id === 'lab') {
      const annexItem = feature('laboratory-annex'); building.add(createVideoBuilding(annexItem));
      building.userData.referenceIds = [...new Set([...building.userData.referenceIds, ...annexItem.evidenceIds])];
      building.userData.description += ' 原误放图书馆的蓝顶位置按校友反馈归回实验楼附属大厅；蓝色金属屋面与主楼高低分开。';
      building.userData.additionalFootprints = [annexItem.footprintPixels]; stageAtField(building, item);
    }
    if (id === 'south-annex' || id === 'northwest-annex') building.userData.kind = 'inferred';
    add(building);
  }
  model.updateMatrixWorld(true); return { model, landmarks };
}
