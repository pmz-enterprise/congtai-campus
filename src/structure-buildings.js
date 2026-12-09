import * as THREE from 'three';
import {subtractConvexPlan} from './solid-cuts.js';

// Polygons already use the reconstructed campus X/Z frame. In particular,
// rotationObserved is evidence metadata, not a second transform to apply here.
// Heights/baseY are estimates supplied by the caller; this module fits no data.
const EPSILON = 1e-7;
const COURT_TOLERANCE = .003; // Millimetre rounding on separately saved shared edges.
const OPEN_PART = /gallery|corridor|colonnade|bridge/;

function positive(value, label) {
  if (!Number.isFinite(value) || value <= 0) throw new RangeError(`${label} must be positive and finite`);
  return value;
}

function polygon(points, label) {
  if (!Array.isArray(points)) throw new TypeError(`${label}: polygon must be an array`);
  const result = points.map(point => {
    if (!Array.isArray(point) || point.length < 2 || !point.slice(0, 2).every(Number.isFinite)) {
      throw new TypeError(`${label}: expected finite [x, z] coordinates`);
    }
    return [point[0], point[1]];
  });
  if (result.length > 3 && Math.hypot(result[0][0] - result.at(-1)[0], result[0][1] - result.at(-1)[1]) < EPSILON) result.pop();
  const area = result.reduce((sum, a, i) => {
    const b = result[(i + 1) % result.length];
    return sum + a[0] * b[1] - b[0] * a[1];
  }, 0);
  if (result.length < 3 || Math.abs(area) < EPSILON) throw new RangeError(`${label}: degenerate polygon`);
  return result;
}

function pointLocation(point, loop) {
  let inside = false;
  for (let i = 0, j = loop.length - 1; i < loop.length; j = i++) {
    const a = loop[j], b = loop[i];
    const dx = b[0] - a[0], dz = b[1] - a[1];
    const cross = dx * (point[1] - a[1]) - dz * (point[0] - a[0]);
    if (Math.abs(cross) < COURT_TOLERANCE * Math.max(1, Math.hypot(dx, dz)) &&
        point[0] >= Math.min(a[0], b[0]) - COURT_TOLERANCE && point[0] <= Math.max(a[0], b[0]) + COURT_TOLERANCE &&
        point[1] >= Math.min(a[1], b[1]) - COURT_TOLERANCE && point[1] <= Math.max(a[1], b[1]) + COURT_TOLERANCE) return 0;
    if ((a[1] > point[1]) !== (b[1] > point[1]) && point[0] < a[0] + dx * (point[1] - a[1]) / dz) inside = !inside;
  }
  return inside ? 1 : -1;
}

function crossing(a, b, c, d) {
  const side = (p, q, r) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
  const first = COURT_TOLERANCE * Math.hypot(b[0] - a[0], b[1] - a[1]);
  const second = COURT_TOLERANCE * Math.hypot(d[0] - c[0], d[1] - c[1]);
  const ac = side(a, b, c), ad = side(a, b, d), ca = side(c, d, a), cb = side(c, d, b);
  return Math.abs(ac) > first && Math.abs(ad) > first && Math.abs(ca) > second && Math.abs(cb) > second && ac * ad < 0 && ca * cb < 0;
}

function courtyardHoles(outline, courts, label) {
  const holes = [];
  for (const court of courts) {
    const locations = court.map(point => pointLocation(point, outline));
    const crosses = outline.some((a, i) => court.some((c, j) => crossing(a, outline[(i + 1) % outline.length], c, court[(j + 1) % court.length])));
    if (locations.every(value => value === 1) && !crosses) holes.push(court);
    else if (crosses || locations.some(value => value === 1) || outline.some(point => pointLocation(point, court) === 1)) {
      // Subtracting a partly crossing court requires an explicitly split part.
      // Reject it instead of silently closing the yard with a rectangular box.
      throw new RangeError(`${label}: part overlaps an open courtyard; split its footprint into separate wings`);
    }
  }
  return holes;
}

function prism(outline, holes, bottom, height) {
  const shape = new THREE.Shape(outline.map(([x, z]) => new THREE.Vector2(x, -z)));
  for (const hole of holes) shape.holes.push(new THREE.Path(hole.map(([x, z]) => new THREE.Vector2(x, -z))));
  const geometry = new THREE.ExtrudeGeometry(shape, { depth: height, bevelEnabled: false, steps: 1, curveSegments: 1 });
  geometry.rotateX(-Math.PI / 2);
  geometry.translate(0, bottom, 0);
  return geometry;
}

function box(width, height, depth, x, y, z, rotationY = 0) {
  const geometry = new THREE.BoxGeometry(width, height, depth);
  geometry.rotateY(rotationY);
  geometry.translate(x, y, z);
  return geometry;
}

function supportPoints(part, outline, spacing) {
  if (Array.isArray(part.supports)) return part.supports.map(point => {
    if (!Array.isArray(point) || !point.slice(0, 2).every(Number.isFinite) || point.length < 2) throw new TypeError('supports must contain finite [x, z] coordinates');
    return [point[0], point[1]];
  });
  const edges = part.supportEdges ?? outline.map((_, i) => i), points = [];
  for (const index of edges) {
    const a = outline[index], b = outline[(index + 1) % outline.length];
    if (!a || !b) throw new RangeError('supportEdges references a nonexistent polygon edge');
    const count = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / spacing));
    for (let i = 0; i <= count; i++) {
      const point = [a[0] + (b[0] - a[0]) * i / count, a[1] + (b[1] - a[1]) * i / count];
      if (!points.some(p => Math.hypot(p[0] - point[0], p[1] - point[1]) < EPSILON)) points.push(point);
    }
  }
  return points;
}

// Preserve one selectable mesh per semantic part. Individual slabs/columns
// retain vertex ranges and component kinds in mesh.userData.components.
function combine(components) {
  if (!components.length) throw new RangeError('An open structural part must contain a slab or support');
  const arrays = components.map(component => component.geometry.index ? component.geometry.toNonIndexed() : component.geometry);
  const counts = arrays.map(geometry => geometry.attributes.position.count);
  const geometry = new THREE.BufferGeometry(), total = counts.reduce((sum, count) => sum + count, 0);
  for (const [name, size] of [['position', 3], ['normal', 3], ['uv', 2]]) {
    const array = new Float32Array(total * size);
    let offset = 0;
    arrays.forEach(source => { array.set(source.attributes[name].array, offset); offset += source.attributes[name].array.length; });
    geometry.setAttribute(name, new THREE.BufferAttribute(array, size));
  }
  let start = 0;
  const semantics = components.map((component, i) => {
    const { geometry: source, ...detail } = component;
    const row = { ...detail, vertexStart: start, vertexCount: counts[i] };
    start += counts[i];
    source.dispose();
    if (arrays[i] !== source) arrays[i].dispose();
    return row;
  });
  geometry.computeBoundingBox(); geometry.computeBoundingSphere();
  return { geometry, semantics };
}

function partGeometry(part, outline, holes, height, baseY) {
  const components = [], add = (geometry, kind, detail = {}) => components.push({ geometry, kind, ...detail });
  if(part.classroomVoids?.length){
    if(holes.length||outline.length!==4)throw new RangeError('Reviewed classroom shells require four-sided wings');
    const bounds=p=>[Math.min(...p.map(q=>q[0])),Math.max(...p.map(q=>q[0])),Math.min(...p.map(q=>q[1])),Math.max(...p.map(q=>q[1]))];
    const overlap=(a,b)=>a[1]>b[0]+EPSILON&&a[0]<b[1]-EPSILON&&a[3]>b[2]+EPSILON&&a[2]<b[3]-EPSILON;
    const outlineBounds=bounds(outline),voids=part.classroomVoids.filter(v=>overlap(bounds(v.polygon),outlineBounds));
    const lerp=(a,b,t)=>a.map((v,k)=>v+(b[k]-v)*t);
    for(const r of part.interiorRecesses??[]){
      if(r.edgeIndex!==3)throw new RangeError('Interior recess axis must remain at edge3');
      const depth=Math.hypot(outline[2][0]-outline[3][0],outline[2][1]-outline[3][1]);
      if(r.depth>=depth)throw new RangeError('Classroom junction must retain the main-road exterior wall');
      const at=(u,v)=>lerp(lerp(outline[3],outline[0],u),lerp(outline[2],outline[1],u),v);
      const [lo,hi]=r.fractionRange;
      voids.push({...r,polygon:[at(lo,0),at(hi,0),at(hi,r.depth/depth),at(lo,r.depth/depth)]});
    }
    for(const r of part.openings??[]){
      if(r.axisEdgeIndex!==1)throw new RangeError('Existing passage must retain its reviewed axis');
      const [lo,hi]=r.fractionRange;
      voids.push({id:r.id,bottomY:baseY,topY:baseY+r.clearHeight,
        polygon:[lerp(outline[1],outline[2],lo),lerp(outline[1],outline[2],hi),lerp(outline[0],outline[3],hi),lerp(outline[0],outline[3],lo)]});
    }
    const ys=[...new Set([baseY,baseY+height,...voids.flatMap(v=>[Math.max(baseY,v.bottomY),Math.min(baseY+height,v.topY)])])]
      .filter(y=>y>=baseY&&y<=baseY+height).sort((a,b)=>a-b);
    for(let i=1;i<ys.length;i++){
      if(ys[i]-ys[i-1]<EPSILON)continue;
      const y=(ys[i]+ys[i-1])/2;
      let retained=[outline];
      for(const v of voids.filter(v=>y>v.bottomY&&y<v.topY)){
        const vb=bounds(v.polygon);
        retained=retained.flatMap(p=>overlap(bounds(p),vb)?subtractConvexPlan(p,v.polygon):[p]);
      }
      for(const p of retained)add(prism(p,[],ys[i-1],ys[i]-ys[i-1]),'classroom-shell-volume',
        {bottomY:ys[i-1],topY:ys[i],polygon:p,policy:'Retained walls, shared classroom partitions and storey slabs after actual cavity subtraction'});
    }
    return combine(components);
  }
  if(part.interiorRecesses?.length) {
    if(outline.length!==4||holes.length)throw new RangeError('Interior recesses require a quadrilateral closed wing');
    const edge=part.interiorRecesses[0].edgeIndex;
    if(edge!==3)throw new RangeError('Reviewed interior recesses currently use inner facade edge3');
    const along=(a,b,t)=>[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t];
    const at=(u,v)=>{const a=along(outline[3],outline[0],u),b=along(outline[2],outline[1],u);return along(a,b,v);};
    const depth=Math.hypot(outline[2][0]-outline[3][0],outline[2][1]-outline[3][1]);
    const cuts=part.interiorRecesses.map(r=>{
      if(!Number.isFinite(r.depth)||r.depth<=0||r.depth>=depth)throw new RangeError('Interior stair recess must retain the outer facade');
      return{u:r.fractionRange,v:[0,r.depth/depth],y:[r.bottomY,r.topY],id:r.id};
    });
    for(const opening of part.openings??[]){
      if(opening.axisEdgeIndex!==1)throw new RangeError('Recess and passage axes must follow the same wing');
      cuts.push({u:[1-opening.fractionRange[1],1-opening.fractionRange[0]],v:[0,1],y:[baseY,baseY+opening.clearHeight],id:opening.id});
    }
    const values=(a)=>[...new Set(a)].sort((a,b)=>a-b);
    const us=values([0,1,...cuts.flatMap(c=>c.u)]),vs=values([0,1,...cuts.flatMap(c=>c.v)]),ys=values([baseY,baseY+height,...cuts.flatMap(c=>c.y)]);
    for(const c of cuts)if(c.u[0]<0||c.u[1]>1||c.y[0]<baseY||c.y[1]>baseY+height)throw new RangeError('Interior cut exceeds its reviewed wing');
    for(let i=1;i<us.length;i++)for(let j=1;j<vs.length;j++)for(let k=1;k<ys.length;k++){
      const u=(us[i-1]+us[i])/2,v=(vs[j-1]+vs[j])/2,y=(ys[k-1]+ys[k])/2;
      if(cuts.some(c=>u>c.u[0]-EPSILON&&u<c.u[1]+EPSILON&&v>c.v[0]-EPSILON&&v<c.v[1]+EPSILON&&y>c.y[0]-EPSILON&&y<c.y[1]+EPSILON))continue;
      const polygon=[at(us[i-1],vs[j-1]),at(us[i],vs[j-1]),at(us[i],vs[j]),at(us[i-1],vs[j])];
      add(prism(polygon,[],ys[k-1],ys[k]-ys[k-1]),'retained-volume-around-interior-recess',{uRange:[us[i-1],us[i]],depthFractionRange:[vs[j-1],vs[j]],bottomY:ys[k-1],topY:ys[k]});
    }
    return combine(components);
  }
  // A local roof lowering partitions the same building footprint into
  // disjoint solid regions. No full-height box survives beneath the lower
  // roof, and the semantic building part keeps its original footprint.
  if (part.solidRegions?.length) {
    if (holes.length || part.openings?.length || part.structure === 'open') {
      throw new RangeError('Roof-region solids require explicitly partitioned closed parts');
    }
    for (const [index, region] of part.solidRegions.entries()) {
      const regionOutline = polygon(region.polygon, `${part.id}: roof region ${index}`);
      const regionBase = region.baseY ?? baseY;
      const regionHeight = positive(region.height, 'roof region height');
      if (!Number.isFinite(regionBase) || regionBase < baseY || regionBase + regionHeight > baseY + height + EPSILON) {
        throw new RangeError('Roof region exceeds its parent building height');
      }
      const regionHoles = (region.holes ?? []).map((loop, i) => polygon(loop, `${part.id}: region hole ${i}`));
      add(prism(regionOutline, regionHoles, regionBase, regionHeight), 'roof-region-solid', {
        regionId: region.id ?? `${part.id}-roof-region-${index}`, roofY: regionBase + regionHeight,
        polygon: regionOutline, holes: regionHoles, baseY: regionBase, height: regionHeight,
      });
    }
    return combine(components);
  }
  if (part.openings?.length) {
    if (outline.length !== 4 || holes.length) throw new RangeError('Passage openings require an explicitly quadrilateral wing without courtyard holes');
    const axis = part.openings[0].axisEdgeIndex;
    if (axis !== 0 && axis !== 1) throw new RangeError('Passage axisEdgeIndex must be 0 or 1');
    const q = outline.map((_, i) => outline[(i + axis) % 4]);
    const along = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
    const strip = (a, b) => [along(q[0], q[1], a), along(q[0], q[1], b), along(q[3], q[2], b), along(q[3], q[2], a)];
    let previous = 0;
    for (const opening of [...part.openings].sort((a, b) => a.fractionRange[0] - b.fractionRange[0])) {
      const [start, end] = opening.fractionRange;
      if (opening.axisEdgeIndex !== axis || !Number.isFinite(start) || !Number.isFinite(end) || start < previous || end > 1 || end <= start) throw new RangeError('Passage ranges must be nonoverlapping fractions of one common wing axis');
      const clearHeight = positive(opening.clearHeight, 'passage clearHeight');
      if (clearHeight >= height) throw new RangeError('A ground passage must preserve its upper building volume');
      if (start > previous) add(prism(strip(previous, start), [], baseY, height), 'passage-side-volume');
      add(prism(strip(start, end), [], baseY + clearHeight, height - clearHeight), 'volume-above-passage', { openingId: opening.id, clearHeight });
      previous = end;
    }
    if (previous < 1) add(prism(strip(previous, 1), [], baseY, height), 'passage-side-volume');
    return combine(components);
  }
  const open = part.structure === 'open' || OPEN_PART.test(part.kind ?? '');
  if (!open && !part.openGroundFloor) {
    add(prism(outline, holes, baseY, height), part.kind ?? 'volume');
    return combine(components);
  }
  const floors = Math.max(1, Math.round(positive(part.floors ?? part.storeys ?? 1, 'floors')));
  const thickness = positive(part.slabThickness ?? Math.min(.18, height / 20), 'slabThickness');
  if (thickness > height) throw new RangeError('slabThickness must not exceed part height');
  const columnWidth = positive(part.columnWidth ?? .28, 'columnWidth');
  const columnHeight = part.openGroundFloor && !open ? height / floors : height;
  if (part.openGroundFloor && !open) {
    if (floors < 2) throw new RangeError('openGroundFloor requires floors >= 2');
    add(prism(outline, holes, baseY + columnHeight, height - columnHeight), 'enclosed-upper-storeys');
  }
  const levels = open ? [...new Set(part.levels ?? Array.from({ length: floors + 1 }, (_, i) => height * i / floors))].sort((a, b) => a - b) : [columnHeight];
  for (const level of levels) {
    if (!Number.isFinite(level) || level < 0 || level > height) throw new RangeError('Gallery levels must be relative heights within [0, height]');
    if (level === height && part.roof === false) continue;
    const bottom = Math.max(baseY, Math.min(baseY + level - thickness / 2, baseY + height - thickness));
    add(prism(outline, holes, bottom, thickness), 'slab', { level });
  }
  for (const [x, z] of supportPoints(part, outline, positive(part.supportSpacing ?? 3.8, 'supportSpacing'))) {
    add(box(columnWidth, columnHeight, columnWidth, x, baseY + columnHeight / 2, z), 'column');
  }
  // Rails are added only on explicitly observed edges; no implicit fourth wall.
  for (const index of part.railEdges ?? []) {
    const a = outline[index], b = outline[(index + 1) % outline.length];
    if (!a || !b) throw new RangeError('railEdges references a nonexistent polygon edge');
    const dx = b[0] - a[0], dz = b[1] - a[1], length = Math.hypot(dx, dz), angle = -Math.atan2(dz, dx);
    for (const level of levels.filter(value => value > 0 && value <= height)) {
      const railHeight = positive(part.railHeight ?? 1.0, 'railHeight');
      add(box(length, .06, .06, (a[0] + b[0]) / 2, baseY + level + railHeight, (a[1] + b[1]) / 2, angle), 'handrail', { level, edge: index });
      const count = Math.max(1, Math.ceil(length / positive(part.railPostSpacing ?? 1.5, 'railPostSpacing')));
      for (let i = 0; i <= count; i++) add(box(.06, railHeight, .06, a[0] + dx * i / count, baseY + level + railHeight / 2, a[1] + dz * i / count), 'rail-post', { level, edge: index });
    }
  }
  return combine(components);
}

/**
 * White structural masses in caller-provided campus coordinates.
 *
 * objects: [{id,name,type,parts:[{id?,polygon,height,baseY?,kind,
 *   floors?,levels?,structure?:'open',openGroundFloor?,supports?,
 *   supportEdges?,railEdges?}],courtyards?:[polygon|{polygon}],evidence?,reliability?}]
 *
 * Gallery/corridor/bridge parts use floor slabs and columns. A low wing with
 * rooms over an open passage can set {kind:'low-wing',floors:2,openGroundFloor:true}.
 * No windows, neighbouring connections, courtyard floors or rotation are inferred.
 * Each object is a Group; each part is one Mesh, including open gallery parts.
 */
export function createStructureBuildings(objects, options = {}) {
  const group = new THREE.Group(); group.name = 'Reconstructed building structure';
  const materials = new Map();
  const materialFor = (kind, entityId) => {
    const color = options.colorsByEntity?.[entityId] ?? options.colors?.[kind] ?? options.color ?? '#e4e5e2';
    const key = new THREE.Color(color).getHexString();
    if (!materials.has(key)) materials.set(key, new THREE.MeshStandardMaterial({ color, roughness: 1, metalness: 0, side: THREE.DoubleSide }));
    return materials.get(key);
  };
  const edgeMaterial = new THREE.LineBasicMaterial({ color: options.edgeColor ?? '#687276', transparent: true, opacity: options.edgeOpacity ?? .36 });
  for (const object of objects ?? []) {
    if (!Array.isArray(object.parts) || !object.parts.length) continue;
    const entity = new THREE.Group(); entity.name = object.name ?? object.id ?? 'Building';
    entity.userData = { entityId: object.id, name: entity.name, evidence: object.evidence ?? [], reliability: object.reliability ?? 'unrated', type: object.type ?? 'building',
      canonicalAxisAlignment: object.canonicalAxisAlignment };
    const courts = (object.courtyards ?? []).map((court, i) => polygon(court.polygon ?? court, `${object.id}: courtyard ${i}`));
    for (const [index, part] of object.parts.entries()) {
      const partId = part.id ?? `${object.id}-part-${index}`, label = `${object.id}/${partId}`;
      const outline = polygon(part.polygon, label), height = part.height, baseY = part.baseY ?? 0;
      if (!Number.isFinite(height) || height <= 0 || !Number.isFinite(baseY)) throw new RangeError(`${label}: height must be positive and baseY finite`);
      const holes = [...(part.holes ?? []).map((hole, i) => polygon(hole, `${label}: hole ${i}`)), ...courtyardHoles(outline, courts, label)];
      const { geometry, semantics } = partGeometry(part, outline, holes, height, baseY);
      const mesh = new THREE.Mesh(geometry, materialFor(part.kind, object.id)); mesh.name = part.name ?? partId;
      mesh.castShadow = mesh.receiveShadow = true;
      mesh.userData = { ...entity.userData, partId, kind: part.kind ?? 'volume', height, baseY, polygon: outline, components: semantics,
        evidence: part.evidence ?? entity.userData.evidence, reliability: part.reliability ?? entity.userData.reliability,
        floors: part.floors ?? part.observedFloors, notesZh: part.notesZh,
        floorCountStatusZh: part.floorCountStatusZh, reconstructionMethod: part.reconstructionMethod,
        geometrySource: part.reviewedFeatureSource,
        sourceData: part.sourceData ?? object.sourceData,
        uncertainty: part.uncertainty ?? part.uncertaintyZh, openings: part.openings,
        blueRailEdges: part.blueRailEdges, blueRailPaths: part.blueRailPaths, blueRailLevels: part.blueRailLevels,
        blueRailOpenings: part.blueRailOpenings, solidRegions: part.solidRegions,
        classroomShellPolicy:part.classroomShellPolicy,
        roofLowerings: part.roofLowerings };
      if (options.edges !== false) {
        const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geometry, options.edgeThresholdAngle ?? 28), edgeMaterial);
        edges.name = `${partId}-edges`; edges.userData = { entityId: object.id, partId, kind: 'structure-edges' }; mesh.add(edges);
      }
      entity.add(mesh);
    }
    group.add(entity);
  }
  group.userData = { kind: 'structural-white-model', entityCount: group.children.length, coordinatePolicy: 'Input X/Z preserved; no inferred joins or rotations' };
  return group;
}
