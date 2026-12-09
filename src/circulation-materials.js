import * as THREE from 'three';

// Procedural material patterns follow the visible grey road and red/grey paving.
// Pattern spacing and colour are presentation estimates, never placement controls.
function texture(kind) {
  if (typeof document === 'undefined') return null;
  const canvas = document.createElement('canvas');
  canvas.width = kind === 'hexPaving' ? 384 : kind === 'paving' ? 512 : 256;
  canvas.height = kind === 'hexPaving' ? 443 : canvas.width;
  const context = canvas.getContext('2d');
  if (kind === 'hexPaving') {
    // Both garden panoramas show small pink/grey hexagonal pavers. Repeat
    // four flat-top columns and four rows, keeping their physical aspect.
    const radius = 64, rowHeight = Math.sqrt(3) * radius;
    context.fillStyle = '#898b80'; context.fillRect(0, 0, canvas.width, canvas.height);
    for (let column = -1; column <= 4; column++) for (let row = -1; row <= 4; row++) {
      const x = 1.5 * radius * column, y = rowHeight * (row + ((column % 2 + 2) % 2) / 2);
      const key = ((column % 4 + 4) % 4) * 3 + ((row % 4 + 4) % 4);
      context.beginPath();
      for (let i = 0; i < 6; i++) {
        const px = x + (radius - 1.4) * Math.cos(i * Math.PI / 3);
        const py = y + (radius - 1.4) * Math.sin(i * Math.PI / 3);
        if (i === 0) context.moveTo(px, py); else context.lineTo(px, py);
      }
      context.closePath();
      context.fillStyle = key % 5 < 2 ? '#b4a49d' : ['#b8b9ae', '#c1c0b3', '#b2b5a9'][key % 3];
      context.fill(); context.strokeStyle = '#989c90'; context.lineWidth = 1.2; context.stroke();
    }
  } else if (kind === 'paving') {
    const cell = 128;
    for (let y = 0; y < 4; y++) for (let x = 0; x < 4; x++) {
      const red = y === 0;
      context.fillStyle = red ? '#a78c86' : '#c6c3b7';
      context.fillRect(x * cell, y * cell, cell, cell);
      context.strokeStyle = red ? '#95807c' : '#aaa99e';
      context.lineWidth = 1.7;
      context.strokeRect(x * cell + 1, y * cell + 1, cell - 2, cell - 2);
      context.save();
      context.beginPath(); context.rect(x * cell + 3, y * cell + 3, cell - 6, cell - 6); context.clip();
      // The walkthrough shows fan/arc scored square pavers.
      for (let radius = 18; radius < 190; radius += 17) {
        context.beginPath(); context.arc(x * cell, y * cell, radius, 0, Math.PI / 2); context.stroke();
      }
      context.restore();
    }
  } else {
    let seed = 713;
    const pixels = context.createImageData(256, 256);
    for (let i = 0; i < pixels.data.length; i += 4) {
      seed = (Math.imul(seed, 1664525) + 1013904223) | 0;
      const value = (kind === 'concrete' ? 182 : 130) + ((seed >>> 24) % (kind === 'concrete' ? 7 : 15));
      pixels.data.set([value, value + 1, value - 2, 255], i);
    }
    context.putImageData(pixels, 0, 0);
  }
  const result = new THREE.CanvasTexture(canvas);
  result.name = `reference-informed-procedural-${kind}`;
  result.colorSpace = THREE.SRGBColorSpace;
  result.wrapS = result.wrapT = THREE.RepeatWrapping;
  result.anisotropy = 4;
  result.userData = { presentationOnly: true, dimensionsEstimated: true, source: 'main video and campus panorama surface appearance' };
  if (kind === 'hexPaving') {
    result.repeat.set(1.8 / 1.2, 1.8 / (.8 * Math.sqrt(3)));
    result.userData = { ...result.userData, tileMeters: [1.2, .8 * Math.sqrt(3)],
      source: 'pano:15f56832827668b7:d and pano:4712c49ee900a84f:d',
      scope: 'Existing garden-side walkway appearance; no change to paving boundaries.' };
  }
  return result;
}

export function createCirculationMaterials() {
  return {
    carriageway: new THREE.MeshStandardMaterial({ color: '#c0c0b8', map: texture('carriageway'), roughness: 1, side: THREE.DoubleSide }),
    paving: new THREE.MeshStandardMaterial({ color: '#f0eadd', map: texture('paving'), roughness: .97, side: THREE.DoubleSide }),
    hexPaving: new THREE.MeshStandardMaterial({ color: '#ece9df', map: texture('hexPaving'), roughness: 1, side: THREE.DoubleSide }),
    concrete: new THREE.MeshStandardMaterial({ color: '#e8e7df', map: texture('concrete'), roughness: 1, side: THREE.DoubleSide }),
    curb: new THREE.MeshStandardMaterial({ color: '#c4c4b7', roughness: .9 }),
  };
}

export function applyGroundMaterialUVs(geometry, repeatMeters = 1.8) {
  const position = geometry.getAttribute('position');
  const uv = new Float32Array(position.count * 2);
  for (let i = 0; i < position.count; i++) {
    uv[i * 2] = position.getX(i) / repeatMeters;
    uv[i * 2 + 1] = -position.getY(i) / repeatMeters;
  }
  geometry.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
}
