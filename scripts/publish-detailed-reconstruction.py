#!/usr/bin/env python3
"""Publish actual local reconstructions and their reviewed coordinate scopes."""
from pathlib import Path
import json
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'public/reconstruction/detailed'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    boxue = json.loads((OUT / 'boxue/manifest.json').read_text())
    datasets = [dict(id='boxue', title='博学楼 · 对齐后的实际表面', coordinateFrame='campus',
        mesh=boxue['preview']['meshUrl'], points=boxue['points']['url'],
        bounds=dict(min=[10, -1, -33], max=[57, 22, 29]), up=[0, 1, 0], viewDirection=[.8, .9, 1],
        summary='从局部实景网格裁切并简化，保留小片观测与开放缺口。',
        evidenceNotes=['39帧局部SfM与全校共享的真实52秒原帧轨迹对齐；按不同3D轨迹和50/54秒独立帧检查。',
            '169条留出轨迹三维误差中位约0.094米、95分位约0.386米。仅表示现有坐标内部一致性。',
            '局部实际点支持南翼内屋面与外墙修正；旧均匀体块不作为扫描真值。'],
        links=[dict(title='原局部表面 PLY', url=boxue['preview']['meshPlyUrl']),
            dict(title='对齐与简化范围', url='/reconstruction/detailed/boxue/manifest.json'),
            dict(title='博学楼原全景', url='/panorama.html?scene=9461803bf8443b52')],
        limitations=['颜色来自航拍拍摄季节；真实缺面、叶冠和立面遮挡保留。',
            '表面预览经过保小连通片的简化；不封闭未观测墙面。',
            '整体米制尺度仍约±15%，不是测绘精度。'])]
    garden_dir = OUT / 'garden-b'
    if (garden_dir / 'observed-surfaces.glb').exists():
        entry = dict(id='garden-b', title='博学—超越庭园 · 地面局部实景', coordinateFrame='local',
            mesh='/reconstruction/detailed/garden-b/observed-surfaces.glb', points='/reconstruction/detailed/garden-b/dense-consistent.ply',
            summary='原标定相机多视图深度，仅显示通过一致性检查的实际片段。',
            evidenceNotes=['使用正确的immersive-017/models/1组件，71个已注册相机。',
                '在原标定相机中进行逆深度平面扫掠；多视图NCC和独立深度一致性共同筛选。'],
            links=[dict(title='庭园原全景', url='/panorama.html?scene=4712c49ee900a84f'),
                   dict(title='深度检查与表面范围', url='/reconstruction/detailed/garden-b/review.json')],
            limitations=['尚未取得全校尺度与位置，不与校园模型强行重合。',
                '平滑白柱、棚盖及遮挡区域可能缺面；不将碎片称为完整棚架。'])
        cameras = json.loads((garden_dir / 'cameras.json').read_text())
        if isinstance(cameras, dict): cameras = cameras.get('cameras', cameras.get('views', []))
        if cameras:
            selected = cameras[len(cameras) // 2]
            entry['referenceCamera'] = selected
            if selected.get('up'): entry['up'] = selected['up']
            elif selected.get('R'): entry['up'] = [-v for v in selected['R'][1]]
            elif selected.get('worldToCamera'): entry['up'] = [-v for v in selected['worldToCamera'][1][:3]]
        review = json.loads((garden_dir / 'review.json').read_text())
        if review.get('referenceCamera'):
            entry['referenceCamera'] = review['referenceCamera']
        if review.get('viewUp'):
            entry['up'] = review['viewUp']
        if review.get('robustFramingBounds'):
            box = review['robustFramingBounds']
            if isinstance(box, list): entry['bounds'] = dict(min=box[0], max=box[1])
            elif 'minimum' in box: entry['bounds'] = dict(min=box['minimum'], max=box['maximum'])
            elif 'min' in box: entry['bounds'] = box
        if (garden_dir / 'canopy-candidate.glb').exists():
            entry['candidateMesh'] = '/reconstruction/detailed/garden-b/canopy-candidate.glb'
            entry['candidateSource'] = '/reconstruction/detailed/garden-b/canopy-candidate.json'
            entry['links'].append(dict(title='圆棚候选的原帧轮廓与误差', url=entry['candidateSource']))
            entry['evidenceNotes'].append('单个圆棚候选由两实际视频相机的轮廓拟合，第三帧留出检查；原全景核对物件和支柱关系。它不是扫描表面，默认不叠加。')
            entry['limitations'].append('圆棚候选不代表整棚已复原；未复制其他两棚，未补支柱或假厚度。')
        pose_path = ROOT / 'artifacts/detailed-reconstruction/garden-panorama/accepted-pose.json'
        if pose_path.exists():
            pose = json.loads(pose_path.read_text())
            if pose.get('accepted'):
                entry['panoramaPose'] = pose
                entry['evidenceNotes'].append('全景外参由局部真实物件控制求解，并以不同物件独立检查。')
        datasets.append(entry)
    (OUT / 'index.json').write_text(json.dumps(dict(schemaVersion=1, datasets=datasets), ensure_ascii=False, indent=2) + '\n')
    evidence = dict(image='/reconstruction/detailed/boxue/measurement-rois.jpg', title='博学楼局部实点与实际表面',
        url='/detail.html?dataset=boxue', note='真实局部多视图表面已对齐；南翼屋面与外墙修正的来源。')
    shutil.copy2(ROOT / 'artifacts/detailed-reconstruction/boxue/measurement-rois-52.jpg', OUT / 'boxue/measurement-rois.jpg')
    (OUT / 'evidence-frames.json').write_text(json.dumps({'local-detail:boxue': evidence}, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(dict(datasets=[entry['id'] for entry in datasets]), ensure_ascii=False))


if __name__ == '__main__': main()
