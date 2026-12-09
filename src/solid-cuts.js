// Convex plan subtraction. Each retained fragment remains convex, so several
// overlapping local voids can be removed without a CSG or voxel dependency.
const EPS=1e-8;
export const planArea=polygon=>polygon.reduce((sum,a,i)=>{
  const b=polygon[(i+1)%polygon.length];return sum+a[0]*b[1]-b[0]*a[1];
},0)/2;

function halfPlane(polygon,a,b,keepInside,orientation) {
  const side=p=>orientation*((b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]));
  const result=[];
  for(let i=0;i<polygon.length;i++){
    const p=polygon[i],q=polygon[(i+1)%polygon.length],sp=side(p),sq=side(q);
    const ip=keepInside?sp>=-EPS:sp<=EPS,iq=keepInside?sq>=-EPS:sq<=EPS;
    if(ip)result.push(p);
    if(ip!==iq){const t=sp/(sp-sq);result.push(p.map((v,k)=>v+(q[k]-v)*t));}
  }
  const clean=result.filter((p,i)=>!i||Math.hypot(p[0]-result[i-1][0],p[1]-result[i-1][1])>EPS);
  if(clean.length>2&&Math.hypot(clean[0][0]-clean.at(-1)[0],clean[0][1]-clean.at(-1)[1])<EPS)clean.pop();
  return clean.length>=3&&Math.abs(planArea(clean))>EPS?clean:[];
}

export function subtractConvexPlan(subject,voidPolygon){
  const orientation=Math.sign(planArea(voidPolygon)),outside=[];
  let inside=subject;
  for(let i=0;i<voidPolygon.length&&inside.length;i++){
    const a=voidPolygon[i],b=voidPolygon[(i+1)%voidPolygon.length];
    const retained=halfPlane(inside,a,b,false,orientation);
    if(retained.length)outside.push(retained);
    inside=halfPlane(inside,a,b,true,orientation);
  }
  return outside;
}

export function insetConvexPlan(polygon,distances){
  const orientation=Math.sign(planArea(polygon));
  const lines=polygon.map((a,i)=>{
    const b=polygon[(i+1)%polygon.length],dx=b[0]-a[0],dz=b[1]-a[1],length=Math.hypot(dx,dz),d=distances[i];
    const normal=[-dz/length*orientation,dx/length*orientation];
    return[a.map((v,k)=>v+normal[k]*d),b.map((v,k)=>v+normal[k]*d)];
  });
  return lines.map(([p,q],i)=>{
    const [a,b]=lines[(i+lines.length-1)%lines.length],r=q.map((v,k)=>v-p[k]),s=b.map((v,k)=>v-a[k]);
    const cross=(u,v)=>u[0]*v[1]-u[1]*v[0],t=cross(a.map((v,k)=>v-p[k]),s)/cross(r,s);
    return p.map((v,k)=>v+r[k]*t);
  });
}
