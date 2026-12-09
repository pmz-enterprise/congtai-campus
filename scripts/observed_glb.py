"""Package Open3D's observed surfaces as portable GLB, preserving buffer bytes.

Some Open3D versions emit a JSON-only GLB with a data-URI buffer, incorrect
index accessor extrema, and no material. Repack the same binary geometry into
the standard BIN chunk and declare a matte, two-sided vertex-colour material.
No vertex, triangle, normal, or observed colour is added, removed, or moved.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import struct

import numpy as np


def normalize_glb(path):
    path = Path(path)
    original = path.read_bytes()
    magic, version, length = struct.unpack_from('<III', original)
    if magic != 0x46546C67 or version != 2 or length != len(original):
        raise ValueError('Invalid GLB header')
    chunks, offset = {}, 12
    while offset < length:
        size, kind = struct.unpack_from('<II', original, offset)
        start = offset + 8
        if start + size > length:
            raise ValueError('GLB chunk exceeds file size')
        chunks[kind] = original[start:start + size]
        offset = start + size
    document = json.loads(chunks[0x4E4F534A])
    buffers = document.get('buffers', [])
    if len(buffers) != 1:
        raise ValueError('Expected one self-contained observed geometry buffer')
    uri = buffers[0].get('uri')
    if uri:
        if not uri.startswith('data:') or ';base64,' not in uri:
            raise ValueError('External buffers are not accepted')
        binary = base64.b64decode(uri.split(',', 1)[1], validate=True)
    else:
        binary = chunks[0x004E4942][:buffers[0]['byteLength']]
    if len(binary) != buffers[0]['byteLength']:
        raise ValueError('Declared buffer size differs from actual bytes')
    for view in document['bufferViews']:
        if view.get('buffer', 0) != 0 or view.get('byteOffset', 0) + view['byteLength'] > len(binary):
            raise ValueError('Buffer view exceeds actual geometry buffer')
    if not document.get('materials'):
        document['materials'] = [{'name': 'Observed surface colours', 'doubleSided': True,
            'pbrMetallicRoughness': {'baseColorFactor': [1, 1, 1, 1], 'metallicFactor': 0,
                                   'roughnessFactor': .95}}]
    primitives = []
    for mesh in document['meshes']:
        for primitive in mesh['primitives']:
            primitive.setdefault('material', 0)
            positions = document['accessors'][primitive['attributes']['POSITION']]
            indices = document['accessors'][primitive['indices']]
            view = document['bufferViews'][indices['bufferView']]
            dtype = {5121: 'u1', 5123: '<u2', 5125: '<u4'}[indices['componentType']]
            start = view.get('byteOffset', 0) + indices.get('byteOffset', 0)
            if view.get('byteStride'):
                raise ValueError('Expected packed index array')
            values = np.frombuffer(binary, dtype=dtype, count=indices['count'], offset=start)
            if not len(values) or int(values.max()) >= positions['count']:
                raise ValueError('Triangle references a nonexistent vertex')
            indices['min'], indices['max'] = [int(values.min())], [int(values.max())]
            primitives.append({'vertices': positions['count'], 'triangles': indices['count'] // 3,
                               'maximumVertexIndex': int(values.max())})
    document['buffers'] = [{'byteLength': len(binary)}]
    encoded = json.dumps(document, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    encoded += b' ' * (-len(encoded) % 4)
    padded = binary + b'\0' * (-len(binary) % 4)
    result = (struct.pack('<III', magic, 2, 12 + 8 + len(encoded) + 8 + len(padded)) +
              struct.pack('<II', len(encoded), 0x4E4F534A) + encoded +
              struct.pack('<II', len(padded), 0x004E4942) + padded)
    backup = path.with_name(path.stem + '-open3d-original.glb')
    if not backup.exists() and uri:
        backup.write_bytes(original)
    temporary = path.with_suffix('.normalized.tmp')
    temporary.write_bytes(result)
    temporary.replace(path)
    report = {'source': str(path), 'geometryBufferSha256': hashlib.sha256(binary).hexdigest(),
              'geometryBufferBytesUnchanged': True, 'verticesMoved': 0, 'trianglesRemoved': 0,
              'primitives': primitives, 'originalFileBytes': len(original), 'normalizedFileBytes': len(result),
              'changes': ['Embedded base64 buffer repackaged as BIN chunk', 'Index extrema checked against actual indices',
                          'Matte two-sided vertex-colour material declared when absent']}
    path.with_suffix('.packaging.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', type=Path, nargs='+')
    for path in parser.parse_args().paths:
        print(json.dumps(normalize_glb(path), ensure_ascii=False), flush=True)
