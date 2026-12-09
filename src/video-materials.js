import * as THREE from 'three';

// Reproducible surface detail, sized in metres. Colours and wear follow the
// supplied videos; these are procedural materials rather than photographs.
let cached;
export function seededRandom(seed = 3187) {
  return () => { seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0; return seed / 4294967296; };
}

function surface(kind) {
  const canvas = document.createElement('canvas'); canvas.width = canvas.height = 512;
  const ctx = canvas.getContext('2d'), random = seededRandom(kind.length * 331);
  const colors = { tile: '#d9d7cb', roof: '#959a95', brick: '#a88a7b', asphalt: '#777976', concrete: '#b9b6a9', grass: '#477444', bark: '#81776a' };
  ctx.fillStyle = colors[kind]; ctx.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 15000; i++) {
    const light = random() > .5;
    ctx.fillStyle = light ? `rgba(255,255,240,${random() * .09})` : `rgba(25,31,23,${random() * .11})`;
    const size = kind === 'bark' ? 1 + random() * 3 : 1 + random() * 2;
    ctx.fillRect(random() * 512, random() * 512, size, kind === 'bark' ? 6 + random() * 30 : size);
  }
  if (kind === 'tile' || kind === 'brick') {
    const cellW = kind === 'tile' ? 64 : 128, cellH = kind === 'tile' ? 32 : 64;
    ctx.lineWidth = kind === 'tile' ? 1.8 : 3;
    ctx.strokeStyle = kind === 'tile' ? '#a5a79e' : '#c2b6a4';
    for (let y = 0; y <= 512; y += cellH) {
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(512, y); ctx.stroke();
      for (let x = -cellW; x <= 512; x += cellW) {
        const px = x + (kind === 'brick' && y / cellH % 2 ? cellW / 2 : 0);
        ctx.beginPath(); ctx.moveTo(px, y); ctx.lineTo(px, y + cellH); ctx.stroke();
        ctx.fillStyle = `rgba(70,58,44,${random() * .09})`; ctx.fillRect(px + 3, y + 3, cellW - 6, cellH - 6);
      }
    }
  }
  if (kind === 'roof') {
    ctx.strokeStyle = '#717b77'; ctx.lineWidth = 2;
    for (let x = 0; x < 512; x += 128) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, 512); ctx.stroke(); }
    ctx.strokeStyle = '#adb3ab'; ctx.lineWidth = 3;
    for (let y = 0; y <= 512; y += 256) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(512, y); ctx.stroke(); }
  }
  if (kind === 'asphalt') {
    ctx.strokeStyle = 'rgba(35,39,36,.16)'; ctx.lineWidth = .6;
    for (let j = 0; j < 8; j++) {
      let x = random() * 512, y = random() * 512; ctx.beginPath(); ctx.moveTo(x, y);
      for (let i = 0; i < 6; i++) { x += random() * 20 - 10; y += random() * 20; ctx.lineTo(x, y); } ctx.stroke();
    }
  }
  const map = new THREE.CanvasTexture(canvas); map.colorSpace = THREE.SRGBColorSpace;
  map.wrapS = map.wrapT = THREE.RepeatWrapping; map.anisotropy = 8;
  const repeat = { tile: 1, brick: 1, roof: .25, asphalt: .25, concrete: .5, grass: .3, bark: .8 }[kind]; map.repeat.setScalar(repeat);
  return map;
}

function normalTexture(map, strength = 3.2) {
  const source = map.image, width = source.width, height = source.height;
  const pixels = source.getContext('2d').getImageData(0, 0, width, height).data;
  const canvas = document.createElement('canvas'); canvas.width = width; canvas.height = height;
  const ctx = canvas.getContext('2d'), output = ctx.createImageData(width, height);
  const value = (x, y) => { const i = (((y + height) % height) * width + ((x + width) % width)) * 4; return (pixels[i] + pixels[i + 1] + pixels[i + 2]) / 765; };
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    const dx = (value(x - 1, y) - value(x + 1, y)) * strength, dy = (value(x, y - 1) - value(x, y + 1)) * strength;
    const length = Math.hypot(dx, dy, 1), i = (y * width + x) * 4;
    output.data[i] = Math.round((dx / length * .5 + .5) * 255); output.data[i + 1] = Math.round((dy / length * .5 + .5) * 255);
    output.data[i + 2] = Math.round((1 / length * .5 + .5) * 255); output.data[i + 3] = 255;
  }
  ctx.putImageData(output, 0, 0);
  const texture = new THREE.CanvasTexture(canvas); texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.repeat.copy(map.repeat); texture.anisotropy = 8; return texture;
}

function textured(kind, color = '#ffffff', options = {}) {
  const map = surface(kind);
  // glTF carries standard normal maps, so exported surfaces keep their detail.
  const material = new THREE.MeshStandardMaterial({ color, map, roughness: .92, normalMap: normalTexture(map), normalScale: new THREE.Vector2(.35, .35), ...options });
  material.userData.worldTexture = true; return material;
}

export function videoMaterials() {
  if (cached) return cached;
  cached = {
    tile: textured('tile'), roof: textured('roof'), brick: textured('brick'),
    asphalt: textured('asphalt'), concrete: textured('concrete'), grass: textured('grass'), bark: textured('bark'),
    white: new THREE.MeshStandardMaterial({ color: '#dddcd4', roughness: .85 }),
    trim: new THREE.MeshStandardMaterial({ color: '#babbb1', roughness: .9 }),
    dark: new THREE.MeshStandardMaterial({ color: '#26342e', roughness: .82 }),
    green: new THREE.MeshStandardMaterial({ color: '#359785', roughness: .72, metalness: .1 }),
    glass: new THREE.MeshStandardMaterial({ color: '#34505b', roughness: .23, metalness: .36 }),
    glassAlt: new THREE.MeshStandardMaterial({ color: '#486971', roughness: .31, metalness: .3 }),
    frame: new THREE.MeshStandardMaterial({ color: '#a5b4b0', roughness: .52, metalness: .4 }),
    red: new THREE.MeshStandardMaterial({ color: '#a13632', roughness: .85 }),
  };
  return cached;
}

// Box/extrude geometry carries metre-scale UVs, so tile and paving joints do
// not expand when the same material is used on a long school facade.
export function metreUvs(geometry) {
  const p = geometry.attributes.position, n = geometry.attributes.normal;
  const uv = geometry.attributes.uv;
  if (!p || !n || !uv) return geometry;
  for (let i = 0; i < p.count; i++) {
    const ax = Math.abs(n.getX(i)), ay = Math.abs(n.getY(i)), az = Math.abs(n.getZ(i));
    if (ay > ax && ay > az) uv.setXY(i, p.getX(i), p.getZ(i));
    else if (ax > az) uv.setXY(i, p.getZ(i), p.getY(i));
    else uv.setXY(i, p.getX(i), p.getY(i));
  }
  uv.needsUpdate = true; return geometry;
}
