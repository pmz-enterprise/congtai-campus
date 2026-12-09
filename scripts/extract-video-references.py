#!/usr/bin/env python3
"""Extract the model's cited keyframes from the five user-supplied videos.

Uses only Python's standard library plus local ffmpeg/ffprobe. Run from any
directory; timestamps and filenames are deliberately explicit and reviewable.
"""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VIDEOS = {
    'immersive': '沉浸式带你回到邯郸一中丛台校区.mp4',
    'aerial': '鸟瞰邯郸市第一中学（2023年）航拍.mp4',
    'running': '【航拍】邯郸一中丛台校区（致远中学）某次跑操实拍   看简介.mp4',
    'visit': '回老家探望母校 邯郸市第一中学（2023年） 回顾严重内卷前我的一些高中时的老视频资料.mp4',
    'portrait': '#邯郸一中#邯郸一中丛台校区.mp4',
}
# id, video, seconds, title, observed facts, use in model
FRAMES = [
    ('video-immersive-season', 'immersive', 32, '主参考 · 浓绿林荫路', '浓绿乔木、深绿树篱、晴天斑驳树荫、白刷树干上窄红环。', '确定繁茂绿叶期的植被、色调和光照；不能据画面确定具体月份。'),
    ('video-immersive-garden', 'immersive', 120, '主参考 · 庭园与廊架', '修剪绿篱、窄铺砖步道、木廊架、白色柱和低花栏，邻近爬山虎老楼。', '庭园层次、步道、廊架与低矮护栏细部；准确落点仍按路线关系估算。'),
    ('video-science-front', 'immersive', 164, '科学馆 · 地面正面', '三层白色后横楼、褐色弧形门厅、双柱、格窗与天文圆顶。', '科学馆层数、门厅比例、窗框、圆顶和前场台阶。'),
    ('video-immersive', 'immersive', 208, '图书馆 · 玻璃入口', '蓝玻璃分格、弧形多级深灰台阶、银色竖栅门和内侧透明软帘。', '图书馆弧面入口细部；与航拍及校友左右记忆共同使用。'),
    ('video-ivy', 'immersive', 272, '主参考 · 爬山虎老楼', '暖季爬山虎覆盖砖墙，白框窗及外挂机从枝叶中露出。', '师本、超越一类旧楼的爬山虎和窗墙细部；单株藤蔓不逐根定位。'),
    ('video-field-fence', 'immersive', 560, '操场 · 隔围网视角', '隔着近处金属围网，可见砖红跑道、浅绿篮球场、篮球架、足球场与灯杆。', '核对操场边界、球场与场边设施；该帧不提供教学楼内院证据。'),
    ('video-lizhi-courtyard', 'immersive', 580, '励志楼 · 蓝栏杆内院', '用户看原片时码截图后确认属于励志楼；可见蓝栏杆敞开走廊、白柱、门窗与绿色地坪边带，近处有金属防护网。', '核对励志楼内院立面；与415—425秒博学楼院门分开，567秒硬切不能证明穿行路线。'),
    ('video-aerial-layout', 'aerial', 120, '航拍 · 南端楼群与中轴', '图书馆位于中轴东侧、科学馆在南端；可见蓝顶大厅、三角玻璃天窗与相邻长楼。', '校验楼群相对位置、完整楼翼和高低体量；不采用该视频落叶季节。'),
    ('video-aerial-2023', 'aerial', 145, '航拍 · 图书馆长翼与弧端', '三层长条楼连接弧形大厅，竖排馆名、蓝玻璃、楼梯间和屋顶灯可见。', '重建完整图书馆体量；145—154.9秒连续100帧另做CPU稀疏SfM。'),
    ('video-aerial-courtyard', 'aerial', 50, '航拍 · 四层教学楼', '四层U形教室翼、绿色外廊及较窄的桥连边，屋面管线与空调可辨。', '校验教学楼层数、走廊、屋顶和空调布置。'),
    ('video-running-aerial', 'running', 270, '跑操航拍 · 操场与楼群', '连续运动视角可交叉观察跑道直线段、球场铺面和沿场地长楼。', '复核运动场空间关系；季节以主参考为准。'),
    ('video-visit', 'visit', 240, '探校视频 · 老楼与道路', '冬季地面视角可见四层老楼、常绿树、白刷红环树干与道路转折。', '仅用于建筑和路线交叉核对；视频中插入的2005片段不作为同一时期几何证据。'),
    ('video-gate', 'visit', 40, '探校视频 · 入校门框', '多重灰白方框、中央红色连接块、两侧低门房与折叠推拉门。', '校门饰面、门房和可见金属门细节，不采用冬季树冠。'),
    ('video-portrait', 'portrait', 32, '竖屏视频 · 男生宿舍', '主体由用户确认为男生宿舍；可见写有“为历史开篇”的楼端外立面、竖向窗列、入口台阶与路边树木，画面有上下模糊补边。', '核对男生宿舍的楼端立面与入口细部；模糊补边不用于建筑尺寸。'),
    ('video-pitch', 'immersive', 8, '主参考 · 操场与篮球架', '砖红跑道、浅绿端部球场、绿色足球场、绿色篮球架和灯杆。', '运动场色彩、端部篮球场与设施细部。'),
]
FRAME_ENTITIES = {'video-field-fence': 'athletics', 'video-portrait': 'dorm-male', 'video-lizhi-courtyard': 'lizhi'}
FRAME_CORRECTIONS = {
    'video-field-fence': '用户指出并经原图复核：09:20拍摄的是操场；撤销原“教学楼内院走廊”标题及内院证据说明。',
    'video-portrait': '用户确认00:32主体为男生宿舍；撤销原“内院复核”说明及校门引用。',
    'video-lizhi-courtyard': '用户明确确认09:27—09:40蓝栏杆院落为励志楼；撤回早期可能与博学楼同院的假设。',
}


def main():
    output = ROOT / 'public/references/video'
    output.mkdir(parents=True, exist_ok=True)
    metadata = {}
    for key, filename in VIDEOS.items():
        path = ROOT / 'reference/video' / filename
        probe = json.loads(subprocess.check_output(['ffprobe', '-v', 'quiet', '-show_format', '-show_streams', '-of', 'json', str(path)]))
        video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
        metadata[key] = {'sourceFile': str(path.relative_to(ROOT)), 'durationSeconds': float(probe['format']['duration']), 'size': [video['width'], video['height']], 'frameRate': video['r_frame_rate']}
    sources = []
    for source_id, key, seconds, title, note, usage in FRAMES:
        filename = f'{source_id}-{seconds:03}.jpg'
        subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-threads', '2', '-ss', str(seconds), '-i', str(ROOT / metadata[key]['sourceFile']), '-frames:v', '1', '-vf', 'scale=1280:-2', '-q:v', '3', '-y', str(output / filename)], check=True)
        source = {'id': source_id, 'title': title, 'sourceType': 'video-frame', 'isPrimary': key == 'immersive', 'videoTitle': VIDEOS[key], 'timestamp': f'{seconds // 60:02}:{seconds % 60:02}', 'seconds': seconds, 'sourceFile': metadata[key]['sourceFile'], 'image': f'/references/video/{filename}', 'publishedAt': None, 'capturedAt': None, 'note': note, 'usage': usage}
        if source_id in FRAME_ENTITIES:
            source.update(entityId=FRAME_ENTITIES[source_id], identitySource='user-confirmation-and-frame-review', reviewedAt='2026-10-26', correction=FRAME_CORRECTIONS[source_id])
        sources.append(source)
    (ROOT / 'public/references/video-sources.json').write_text(json.dumps(sources, ensure_ascii=False, indent=2) + '\n')
    (ROOT / 'public/references/video-metadata.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n')
    print(f'Extracted {len(sources)} cited frames from {len(metadata)} local videos.')


if __name__ == '__main__':
    main()
