#!/usr/bin/env python3
"""Complete long-wall grids and independently reviewed sparse corridor ends."""
from pathlib import Path
import copy
import hashlib
import json
import argparse

ROOT=Path(__file__).resolve().parents[1]
TARGET=ROOT/'src/data/south-teaching-facade-details.json'
REVIEW=ROOT/'reference/spatial-layout/complete-teaching-windows-review'
BASELINE=REVIEW/'before-facade-details.json'


def digest(data):return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    text=json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
    if not path.exists()or path.read_text()!=text:path.write_text(text)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review-main-axis-ends',action='store_true',help='Apply the reviewed correction from the frozen previous five-column ends')
    parser.add_argument('--review-outer-ends',action='store_true',help='Remove unsupported outer-end grid completion using the separately frozen review')
    args=parser.parse_args()
    current=json.loads(TARGET.read_text())
    if not BASELINE.exists():save(BASELINE,current)
    source=json.loads(BASELINE.read_text());data=copy.deepcopy(source)
    # Preserve independent raw source records and add a separate interpretation
    # for hidden windows. Re-running never compounds an earlier completion.
    facades={f['id']:f for f in data['facades']}
    original_rows={f['id']:copy.deepcopy(f['display']['windowRows'])for f in source['facades']}
    end_fractions=[.12,.31,.5,.69,.88]
    for facade in data['facades']:
        display=facade['display'];is_end=facade['edgeIndex']in[1,3]
        old_fractions=display['bayFractions'][:]
        display['beforeCompletionWindowGrid']=dict(bayFractions=old_fractions,windowRows=original_rows[facade['id']])
        if display.get('entry'):
            # An avenue-facing corridor end is different from the opposite
            # classroom end: the source panorama shows three central upper
            # windows. Do not transplant five columns from the other wall.
            display['bayFractions']=old_fractions
            display['windowRows']=copy.deepcopy(original_rows[facade['id']])
            for row in display['windowRows']:
                row.update(observedBays=row['bays'][:],inferredBays=[],visibility='source-visible-central-corridor-window')
            display['completionPolicyZh']='主路端按本面的全景保留入口上方中轴三窗，撤销从另一端类比补入的四列侧窗；完整长墙规则不套用到走廊端面。'
            continue
        if display.get('reservedEntry'):
            display['windowRows']=copy.deepcopy(original_rows[facade['id']])
            for row in display['windowRows']:
                row.update(observedBays=row['bays'][:],inferredBays=[],visibility='source-visible-outer-end-window')
            display['completionPolicyZh']='师本外端保留112秒原片可见5/5/4窗；地面层被挡，不再类比补五个底窗。'
            continue
        if is_end:
            display['bayFractions']=end_fractions[:];display['windowWidth']=1.8
            ys=[2.35,5.98,9.27,12.68]
        else:
            display['bayFractions']=[(i+.5)/12 for i in range(12)]
            if facade['edgeIndex']==2:
                ys=[1.95,5.45,8.95,12.45]if facade['entityId']=='shiben'else[2.,5.5,9.,12.5]
            else:
                ys=[2.35,5.85,9.25,12.65]if facade['entityId']=='shiben'else[2.35,5.85,9.28,12.75]
        rows=[]
        for ri,y in enumerate(ys):
            bays=list(range(5 if is_end else 12));visible=[]
            if display.get('entry')and ri==0:bays.remove(2)
            if display.get('reservedEntry')and ri==1:bays.remove(2)
            if facade['id']=='shiben-north-local-patch'and ri==0:bays.remove(2)
            for bay in bays:
                t=display['bayFractions'][bay]
                old_rows=[r for r in original_rows[facade['id']]if abs(r['centerY']-y)<.45]
                # Only unchanged bay locations remain individually observed.
                # The unposed north panorama provides shape evidence, not a
                # measured bay-to-campus mapping for the new twelve-column grid.
                if facade['edgeIndex']!=2 and any(any(abs(old_fractions[b]-t)<1e-7 for b in r['bays'])for r in old_rows):visible.append(bay)
            row=dict(centerY=y,bays=bays,visibility='observed-and-pattern-completed',
                observedBays=visible,inferredBays=[b for b in bays if b not in visible],
                securityBars=(ri<2 or bool(display.get('entry'))),
                inferenceBasis='用户确认整栋有窗；延续同楼窗距/四层及门位，遮挡窗格为解释补全。')
            if is_end:row['securityBars']=bool(display.get('entry'))
            rows.append(row)
        display['windowRows']=rows
        display['completionPolicyZh']='补齐本面四层重复窗格；原观察另存，新增隐藏窗格标推断，门/桥接点留位，北墙列数按同栋长墙节奏估计。'
    # The missing Chaoyue outer end has the same corridor-end topology, with
    # an independently labelled inferred grid rather than a fabricated photo.
    bridge=copy.deepcopy(facades['shiben-west-bridge-end-visible'])
    bridge.update(id='chaoyue-east-bridge-end-completed',entityId='chaoyue',partId='chaoyue-main',edgeIndex=3,
        sourceIds=['aerial:114','user:straight-exterior-gallery-connections','user:complete-teaching-window-rhythm'],
        confidence='pattern-completed-occluded-end',
        sourceObservations=dict(observedFullWindowGrid=False,rawPixels=None,
            basisZh='用户确认中走廊端部外平台；五列四层为同类型端墙与本楼重复节奏的解释，非已见窗数。'))
    bridge['display'].pop('beforeCompletionWindowGrid',None)
    bridge['display']['reservedEntry']=dict(t=.5,bottomY=3.664,topY=6.15,width=1.8,generatedElsewhere=True)
    bridge['display']['airConditioners']=[]
    bridge['display']['ivy']=dict(strips=[],density=0,continuousClusters=False)
    bridge['display']['bayFractions']=[.5]
    bridge['display']['windowRows']=[dict(centerY=y,bays=[0],observedBays=[],inferredBays=[0],
        visibility='sparse-corridor-end-interpretation',securityBars=False)for y in [9.27,12.68]]
    bridge['display']['completionPolicyZh']='超越外端侧窗未拍清；按用户侧面偏稀的纠正暂保留桥门上方两中轴窗，不再借用师本五列。'
    bridge['sourceObservations']['basisZh']='用户确认侧面不应密排；保留二楼中走廊端门及稀疏上窗解释，尚无该面精确窗数。'
    data['facades'].append(bridge)
    # A ground-level double door is visible in the Shiben garden panorama.
    # Its unposed location is a coarse western bay assignment, not a survey.
    facades['shiben-north-local-patch']['display']['groundDoorCandidates']=[dict(
        t=2.5/12,width=1.9,height=2.45,bottomY=.16,canopyWidth=2.4,canopyDepth=.5,
        sourceIds=['panorama:15f56832827668b7:r'],positionEstimated=True,
        policyZh='北墙地面双门有实景；无已解全景外参，暂留西侧第三窗跨作门位，后续可按校友定位调整。')]
    data['limitationsZh']=[
        '两长墙依完整节奏补窗，主路窄端面单独按本面来源保留中轴三窗，不统一套满五列。',
        '两南长墙顶排各12列、师本西端5/5/4、主路端中轴三窗保留独立源观察。',
        '两北长墙12列为同栋节奏续排；局部全景只支持窗型/防盗网/外机，未提供精确全楼列序。',
        '师本外端保留原片5/5/4，超越外端暂用桥门上方两中轴窗的稀疏解释；师本北地门落点仍为估计。',
        '主路地门/二楼桥门留位，原门/平台/桥轴、主体、道路与科学馆不动。']
    data['windowCompletion']=dict(schemaVersion=3,authorizationZh='用户确认主路端和外连廊端都不应统一密排；各面独立按原片与用户纠正处理。',
        sourceBaseline=str(BASELINE.relative_to(ROOT)),baselineDigest=digest(source),
        script='scripts/complete-south-teaching-windows.py',
        facadeCounts={f['id']:sum(len(r['bays'])for r in f['display']['windowRows'])for f in data['facades']})
    marker=current.get('windowCompletion')
    if marker and current!=data:
        reviewed=ROOT/'reference/spatial-layout/teaching-end-window-review/before-full-grid.json'
        outer_reviewed=ROOT/'reference/spatial-layout/teaching-end-window-review/before-outer-end-review.json'
        accepted_main=args.review_main_axis_ends and reviewed.exists()and current==json.loads(reviewed.read_text())and marker.get('schemaVersion')==1
        accepted_outer=args.review_outer_ends and outer_reviewed.exists()and current==json.loads(outer_reviewed.read_text())and marker.get('schemaVersion')==2
        if not(accepted_main or accepted_outer):
            raise ValueError('Completed facade data differs from deterministic result; inspect independent edits before replacing')
    if not marker and current!=source:raise ValueError('Facade baseline changed independently')
    save(TARGET,data)
    counts=data['windowCompletion']['facadeCounts'];total=sum(counts.values())
    save(REVIEW/'completion.json',dict(status='applied',totalWindows=total,facades=counts,
        rawSourceObservationsUnchanged=all(facades[f['id']]['sourceObservations']==f['sourceObservations']for f in source['facades'])))
    print(json.dumps(dict(status='applied',completeFacades=len(counts),windows=total),ensure_ascii=False))


if __name__=='__main__':main()
