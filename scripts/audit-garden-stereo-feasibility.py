#!/usr/bin/env python3
"""Inspect the real selected ground SfM components before garden stereo."""
import json
import math
import os
from pathlib import Path
os.environ.setdefault('OMP_NUM_THREADS', '4')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '2')
import numpy as np
import pycolmap
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/detailed-reconstruction/garden-b-stereo'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    records = []
    font = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 18)
    for sid in ['immersive-016', 'immersive-017', 'immersive-018']:
        folder = ROOT / 'artifacts/local-sfm-v1' / sid
        metric = json.loads((folder/'metrics.json').read_text())
        rec = pycolmap.Reconstruction(folder/'models'/str(metric['selectedModel']))
        times = {k['image']: k['seconds'] for k in json.loads((folder/'keyframes.json').read_text())}
        images = sorted(rec.images.values(), key=lambda i: times[i.name])
        models = []
        for model in sorted((folder/'models').glob('*')):
            if not (model/'cameras.bin').exists(): continue
            r = pycolmap.Reconstruction(model)
            models.append({'modelId': int(model.name), 'registeredImages': len(r.images), 'points3D': len(r.points3D)})
        poses = {i.image_id: i.cam_from_world().matrix() for i in images}
        tracks = {i.image_id: {int(p.point3D_id) for p in i.points2D if p.has_point3D()} for i in images}
        candidates = []
        for n, left in enumerate(images):
            for right in images[n+2:min(n+21,len(images))]:
                common = sorted(tracks[left.image_id]&tracks[right.image_id])
                if len(common)<180: continue
                xyz=np.array([rec.points3D[p].xyz for p in common])
                a=left.projection_center()-xyz;b=right.projection_center()-xyz
                angle=np.degrees(np.arccos(np.clip(np.sum(a*b,axis=1)/(np.linalg.norm(a,axis=1)*np.linalg.norm(b,axis=1)),-1,1)))
                relative=poses[right.image_id][:,:3]@poses[left.image_id][:,:3].T
                rotation=math.degrees(math.acos(float(np.clip((np.trace(relative)-1)/2,-1,1))))
                median_angle=float(np.median(angle))
                depth=np.median(np.linalg.norm(xyz-left.projection_center(),axis=1))
                baseline=float(np.linalg.norm(right.projection_center()-left.projection_center()))
                candidates.append({'left':left.name,'right':right.name,'leftSeconds':times[left.name],'rightSeconds':times[right.name],
                                   'sharedSparsePoints':len(common),'baselineLocalUnits':baseline,
                                   'baselineOverMedianRange':float(baseline/depth),'medianRayAngleDegrees':median_angle,
                                   'rayAngleP10Degrees':float(np.percentile(angle,10)),
                                   'rotationDegrees':rotation,'eligible':2.5<=median_angle<=12 and rotation<=22})
        eligible=[p for p in candidates if p['eligible']]
        record={'segmentId':sid,'selectedModel':metric['selectedModel'],'models':models,
                'registeredImages':len(images),'keyframes':metric['keyframes'],'registrationFraction':metric['registrationFraction'],
                'points3D':len(rec.points3D),'registeredSeconds':[times[images[0].name],times[images[-1].name]],
                'sourceQuality':metric['quality'],'coordinateSystem':metric['coordinateSystem'],'absoluteScaleKnown':False,
                'candidatePairs':len(candidates),'eligibleStereoPairs':len(eligible),
                'medianRayAngleRangeEligible': [min(p['medianRayAngleDegrees'] for p in eligible),max(p['medianRayAngleDegrees'] for p in eligible)] if eligible else None,
                'baselineOverRangeEligible':[min(p['baselineOverMedianRange'] for p in eligible),max(p['baselineOverMedianRange'] for p in eligible)] if eligible else None,
                'pairs':candidates}
        records.append(record)
        samples=[images[round(i)] for i in np.linspace(0,len(images)-1,6)]
        sheet=Image.new('RGB',(1440,900),'#f8f6ef');draw=ImageDraw.Draw(sheet)
        for index,image in enumerate(samples):
            im=Image.open(folder/'images'/image.name).convert('RGB');im.thumbnail((480,270));x=(index%3)*480;y=(index//3)*450
            draw.text((x+9,y+9),f'{sid} model{metric["selectedModel"]} · {times[image.name]:.2f}s',font=font,fill='#263d33');sheet.paste(im,(x,y+40))
        sheet.save(OUT/f'{sid}-registered-contact.jpg',quality=94)
    report={'purpose':'Actual selected-model stereo feasibility; no synthetic building controls',
            'limits':['All baseline/range values are in arbitrary local model coordinates, not meters.',
                      'Camera registration fraction alone is not dense surface coverage.',
                      'Earlier immersive017 LightGlue attempt used model0 with only two frames; it does not establish failure of actual selected model1.'],
            'components':records}
    (OUT/'feasibility.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps([{k:v for k,v in row.items() if k!='pairs'} for row in records],ensure_ascii=False,indent=2))


if __name__=='__main__': main()
