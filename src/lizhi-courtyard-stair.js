import data from './data/lizhi-courtyard-stair.json';
import {buildCourtyardStairGeometry,prepareCourtyardStairDisplay} from './boxue-courtyard-stair.js';

export function prepareLizhiStairDisplay(objects) {
  return prepareCourtyardStairDisplay(objects,data);
}

export function createLizhiCourtyardStair(objects) {
  if(!data.enabled)return null;
  const entry=objects.find(object=>object.id===data.entityId);if(!entry)return null;
  const axis=data.symmetry.axisX,reflect=x=>2*axis-x;
  const range=xs=>xs.map(reflect).sort((a,b)=>a-b);
  // The reusable builder works in the corresponding eastern plan. Only
  // these architectural primitives are reflected; observed scans are not.
  const context={...data,lower:{...data.lower,mouthXZ:[reflect(data.lower.mouthXZ[0]),data.lower.mouthXZ[1]]},
    upper:{...data.upper,westFlightX:range(data.upper.eastFlightX),eastFlightX:range(data.upper.westFlightX),
      wallX:reflect(data.upper.wallX),balconyContactX:reflect(data.upper.balconyContactX),
      lowSpanOuterX:reflect(data.upper.lowSpanOuterX),
      outerSupportXZ:[reflect(data.upper.outerSupportXZ[0]),data.upper.outerSupportXZ[1]]}};
  const group=buildCourtyardStairGeometry(context);
  group.scale.x=-1;group.position.x=2*axis;
  group.userData.symmetry=data.symmetry;
  group.userData.planCoordinates='Architectural template before the explicit group reflection; use matrixWorld for world geometry';
  entry.object3D.add(group);return group;
}

export const lizhiStairEvidence=data;
