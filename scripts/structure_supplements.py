"""Shared publication/checking access to independently sourced new buildings."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ['entrance-detail-observations.json', 'reconstructed-north-sports.json', 'reconstructed-elevated-links.json']


def load_supplements(frame):
    objects, features, sources = [], [], []
    for filename in SOURCES:
        path = ROOT / 'src/data' / filename
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        if data.get('sourceTransform') != frame['transform']['rawToCampus']:
            raise ValueError(f'{filename}: supplementary buildings use a different campus frame')
        objects.extend(o for o in data.get('objects', []) if o.get('renderByDefault') is not False)
        features.extend(f for f in data.get('features', []) if f.get('renderByDefault') is not False)
        sources.append(dict(path=str(path.relative_to(ROOT)),
                            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                            limitationsZh=data.get('limitationsZh', []),
                            unrenderedCandidateIds=[o['id']for o in data.get('objects', [])if o.get('renderByDefault') is False]))
    ids = [o['id'] for o in frame['objects'] + objects]
    if len(ids) != len(set(ids)):
        raise ValueError('Supplementary buildings must not duplicate existing entity IDs')
    return objects, features, sources
