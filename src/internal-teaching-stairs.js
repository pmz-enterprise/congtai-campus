import * as THREE from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import data from './data/internal-teaching-stairs.json';
import {paintStairWalkingSurfaces} from './stair-walking-surface.js';

export function prepareInternalTeachingStairs(objects) {
  return objects.map(object=>{
    const spec=data.entities.find(s=>s.entityId===object.id);if(!spec)return object;
    return {...object,parts:object.parts.map(part=>part.id!==spec.partId?part:{...part,
      interiorRecesses:[{id:`${spec.entityId}-internal-stair-recess`,edgeIndex:3,fractionRange:spec.fractionRange,
        depth:spec.depth,bottomY:0,topY:spec.floorTopY.at(-1)+spec.clearOpeningHeight,
        sourceData:data.sourceData,evidence:spec.sourceIds}]})};
  });
}

const materials={
  concrete:new THREE.MeshStandardMaterial({color:'#c3c6ba',roughness:.96}),
  tread:new THREE.MeshStandardMaterial({color:'#4b755f',roughness:.95}),
  tile:new THREE.MeshStandardMaterial({color:'#bfc8bb',roughness:.85}),
  blue:new THREE.MeshStandardMaterial({color:'#347eaf',roughness:.67,metalness:.10}),
};
function builder(spec) {
  const group=new THREE.Group(),buckets=new Map();group.name=`${spec.entityId}-internal-teaching-stair`;
  group.userData={entityId:spec.entityId,kind:'recessed-internal-stair',sourceData:data.sourceData,
    evidence:spec.sourceIds,limitationsZh:data.limitationsZh,floorContactLevels:spec.floorTopY,
    recordCoordinates:'Local stair coordinates; use matrixWorld',openingFloors:spec.openingFloors};
  function add(geometry,material,detail){const g=geometry.index?geometry.toNonIndexed():geometry;if(g!==geometry)geometry.dispose();
    if(!buckets.has(material))buckets.set(material,{geometries:[],components:[],count:0});const b=buckets.get(material);b.geometries.push(g);
    b.components.push({...detail,vertexStart:b.count,vertexCount:g.attributes.position.count});b.count+=g.attributes.position.count;}
  function box(center,size,material,role,fields={},angle=0){const g=new THREE.BoxGeometry(...size);g.rotateX(angle);g.translate(...center);add(g,material,{role,center,size,rotationX:angle,...fields});}
  function member(a,b,width,role,fields={}){const start=new THREE.Vector3(...a),end=new THREE.Vector3(...b),d=end.clone().sub(start);
    const g=new THREE.BoxGeometry(width,d.length(),width);g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,1,0),d.normalize()));g.translate(...start.add(end).multiplyScalar(.5).toArray());add(g,'blue',{role,from:a,to:b,...fields});}
  function rail(a,b,fields){for(const dy of [.12,.56,1])member([a[0],a[1]+dy,a[2]],[b[0],b[1]+dy,b[2]],.04,'internal-stair-handrail',fields);
    const count=Math.max(1,Math.ceil(Math.hypot(b[0]-a[0],b[2]-a[2])/.17));for(let i=0;i<=count;i++){const t=i/count,p=a.map((v,k)=>v+(b[k]-v)*t);member([p[0],p[1]+.12,p[2]],[p[0],p[1]+1,p[2]],.022,'internal-stair-baluster',fields);}}
  function finish(){for(const [key,b]of buckets){const geometry=mergeGeometries(b.geometries,false);b.geometries.forEach(g=>g.dispose());geometry.computeBoundingBox();geometry.computeBoundingSphere();
    const mesh=new THREE.Mesh(geometry,materials[key]);mesh.name=`${group.name}-${key}`;mesh.castShadow=mesh.receiveShadow=true;mesh.userData={...group.userData,partId:mesh.name,detailMaterial:key,components:b.components};group.add(mesh);}return paintStairWalkingSurfaces(group);}
  return{group,box,rail,finish};
}

export function createInternalTeachingStairs(input) {
  const objects=Array.isArray(input)?input:input.objects,entityGroups=new Map();
  for(const spec of data.entities){const entry=objects.find(o=>o.id===spec.entityId);if(!entry)continue;
    const part=entry.parts.find(p=>p.id===spec.partId),a=part.polygon[3],b=part.polygon[0],F=builder(spec);
    const x0=-spec.width/2+.10,x1=spec.width/2-.10,w=spec.flightWidth,z0=spec.entranceLandingDepth,z1=z0+spec.runMetres;
    const records=[];
    F.box([0,spec.floorTopY[0]-.09,spec.depth/2],[spec.width,.18,spec.depth],'tread','internal-stair-ground-floor');
    for(let storey=0;storey<spec.floorTopY.length-1;storey++){
      const bottom=spec.floorTopY[storey],top=spec.floorTopY[storey+1],half=(bottom+top)/2;
      for(const [flight,xa,xb,za,zb,ya,yb]of [[0,x1-w,x1,z0,z1,bottom,half],[1,x0,x0+w,z1,z0,half,top]]){
        const n=spec.risersPerFlight,rise=(yb-ya)/n,going=spec.runMetres/n;
        for(let i=0;i<n;i++){const y=ya+(i+1)*rise,z=za+(zb-za)*(i+.5)/n;
          F.box([(xa+xb)/2,y-(rise+.06)/2,z],[w,rise+.06,going+.002],'tread','internal-stair-tread',{storey,flight,stepIndex:i,topY:y,riser:rise,going});}
        F.box([(xa+xb)/2,(ya+yb)/2-.15,(za+zb)/2],[w,.17,Math.hypot(zb-za,yb-ya)],'concrete','internal-stair-soffit',{storey,flight},-Math.atan2(yb-ya,zb-za));
        for(const x of [xa,xb])F.rail([x,ya,za],[x,yb,zb],{storey,flight});
        records.push({storey,flight,start:[(xa+xb)/2,ya,za],end:[(xa+xb)/2,yb,zb],stepCount:n});
      }
      F.box([0,half-.09,z1+spec.halfLandingDepth/2],[spec.width,.18,spec.halfLandingDepth],'concrete','internal-half-landing',{storey,topY:half});
      F.box([0,top-.09,z0/2],[spec.width,.18,z0],'tread','internal-gallery-landing',{storey,topY:top});
      F.rail([x0+w,half,z1],[x1-w,half,z1],{storey,kind:'central-void'});
    }
    // The portal is genuinely recessed. White tiled reveals catch daylight;
    // no dark face survives across the entry or stairs.
    for(const x of [-spec.width/2+.015,spec.width/2-.015])F.box([x,.55,spec.depth/2],[.024,.72,spec.depth],'tile','internal-stair-tiled-dado');
    const group=F.finish(),z=a[1]+(b[1]-a[1])*spec.fraction,x=a[0]+(b[0]-a[0])*spec.fraction;
    group.position.set(x,0,z);group.rotation.y=spec.entityId==='boxue'?-Math.PI/2:Math.PI/2;
    if(spec.entityId==='lizhi')group.scale.x=-1;
    group.userData.flightRecords=records;group.userData.recessSpec=spec;entry.object3D.add(group);entityGroups.set(spec.entityId,group);
  }
  return{entityGroups,userData:{sourceData:data.sourceData,limitationsZh:data.limitationsZh}};
}

export const internalTeachingStairEvidence=data;
