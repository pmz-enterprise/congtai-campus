# 重返一中 · 丛台老校区

- **在线 3D 预览（GitHub Pages）**：<https://pmz-enterprise.github.io/congtai-campus/>
  - [全校结构与路网核对](https://pmz-enterprise.github.io/congtai-campus/structure.html?area=road-network) · [28 处校园全景](https://pmz-enterprise.github.io/congtai-campus/panorama.html) · [局部实景网格与点云](https://pmz-enterprise.github.io/congtai-campus/detail.html?dataset=boxue) · [视频逐段核查](https://pmz-enterprise.github.io/congtai-campus/reconstruction.html)
- **校友照片征集与接收服务**：首页与结构页内置「上传校园老照片」直传窗口，服务端基于 Cloudflare Worker + R2 的部署与看图后台说明见 [`cloudflare-photo-worker/README.md`](cloudflare-photo-worker/README.md)。

依据校园视频、照片、历史地图与校友记忆重建邯郸市第一中学丛台老校区。**不再限定单一年份**；季节、植被与日光以用户提供的《沉浸式带你回到邯郸一中丛台校区.mp4》为主要参考，其余视频用于核对建筑、道路与相对位置。

**当前优先网页：** 主干路与沿路楼群已转正，继续按用户确认修正科学馆前厅、博学—励志的对称平面和同尺寸宿舍。入口为 `/structure.html?area=road-network`。[道路说明](docs/arterial-layout.md) · [本轮形体修正](docs/bilateral-layout.md)。Blender工程暂保留上次“大门与操场北楼”版本，后续网页改动不自动更新工程。

**走廊和平台绿色：** 两栋教学楼各层走廊、转角接板、低跨可走露台以及往师本、超越的直桥和楼外接台统一绿色步行顶面，原混凝土楼梯和内廊绿色保持。只调整材质分组，板高、顶点、门窗与栏杆接点不动。见[涂装范围](docs/teaching-green-surfaces.md)。

**外挂钢梯蓝色纠正：** 三至四楼的两套外挂钢梯（踏步、钢制转台和顶部钢接台）已按用户确认改为蓝色；楼体原有走廊和平台、混凝土楼梯仍绿。见[修正范围](docs/external-stair-blue.md)。

**教室已分隔：** 博学、励志四条侧翼按“三扇外窗一间教室”划分48间真实空腔房间，加入32段分层共享隔墙及独立楼板；最内间重叠楼体同步扣空。结构页新增“教室剖视”，可选楼栋与楼层。直达 `/structure.html?area=boxue&classrooms=1&floor=1` 或对应 `area=lizhi`。主路侧外墙、现有门窗、走廊与楼梯保留，主横楼其余房间分界仍待核实。见[教室隔墙与剖视](docs/classroom-partitions.md)。

**最内侧教室修正：** 保留博学、励志两侧楼翼的九扇外窗，每三扇对应一间教室；靠主横楼那间的内门窗按完整房间跨度重排，藏在连接处的门不再挤到外露半段墙上。局部走廊接到该教室端墙（北约3.98米、南约2.79米），主路侧外墙、正面门窗与格栅保持完整。见[最新平面与对照](docs/inner-classroom-layout.md)；[上一轮连接记录](docs/classroom-junctions.md)保留历史说明。

**教学楼外侧立面：** 博学、励志四条外侧长墙补四层九窗、窗框与分层防盗栏，空调和局部管线分别按本楼原片布置；博学北墙及北翼东端补爬藤，山墙不套普通窗格。北墙九窗含对称推断。见[外立面来源与范围](docs/u-teaching-exterior.md)。

**门窗与楼内梯重新核对：** 内院侧翼改为每层三组“门—宽窗—门”；主横翼按楼层区分宽窗、窄窗、门、穿堂和梯口。黑色占位已替换成一至四楼连续的凹入楼梯间，各层梯口均敞开，三四楼遮挡墙已撤掉。见[逐层原片核对与范围](docs/teaching-room-layout.md)。

**教学楼地面层细化：** 博学、励志内院加入灰色颗粒方格铺地、绿色台基与矮踏步，低连廊外缘加入菱形网、中央门框、侧收门叶及两旁长凳。门洞和廊内通路保持，原楼梯及阳台接点不抬高。见 [范围与原片依据](docs/teaching-court-ground.md)。

**博学、励志立面细化：** 主路入口分别对照有楼名的全景，补竖向格栅、红牌带、顶部教室窗及入口细节；内院分别补门窗及门上亮窗，保留中央穿楼通道。博学楼梯按用户纠正分为两套：低连廊南端的一至三楼混凝土圆头梯，转台朝西凸入内院；三至四楼使用贴东山墙的独立外挂焊接钢梯及高罩。撤回原四层连续弧梯。按用户确认的两楼对称关系，励志楼现已补齐对应楼梯、阳台接合和分层栏口，采用本楼楼板高度；踏步数和具体尺寸仍为估计。入口 `/structure.html?area=boxue`、`/structure.html?area=lizhi`，见 [立面依据](docs/u-teaching-facades.md)与[博学楼梯范围](docs/boxue-courtyard-stair.md)及[励志对称楼梯](docs/lizhi-courtyard-stair.md)。

**师本、超越立面：** 长墙按四层补窗，窄端面按各自来源单独校正，撤销四端统一五列的过密类比。主路端各保留中轴三窗；外端保留师本实见窗与超越稀疏解释，门/二楼连廊接点留位。入口 `/structure.html?area=shiben`、`/structure.html?area=chaoyue`。见 [窄端面前后对照](artifacts/teaching-end-window-review/README.md)与[范围说明](docs/south-teaching-facades.md)。

**最新二楼连通与屋面：** 励志—师本、博学—超越的主连廊已按原轴线直延，在南楼外侧接台对应中走廊端部；旧北墙凹槽已撤销，楼体恢复完整，桥下通路保留。科学馆背侧两处低屋面与原窗列保持。可用 `/structure.html?area=lizhi-shiben-elevated-link`、`/structure.html?area=boxue-chaoyue-elevated-link` 直看，见 [本轮说明](docs/upper-links-and-rear-roofs.md)与[新前后对照](artifacts/straight-exterior-links-review/README.md)。

**科学馆最新复核：** 根据航拍约02:04与前后多角，主楼东侧改为同进深、仅逐级降层，取消旧L形错位与低段缩窄；按窗跨补三层段4列和低段可见2列普通窗。中央玻璃与原12列窗共同对齐，接图书馆的L形连接体保留外角缺口。入口 `/structure.html?area=library-science`，见 [恒宽与窗列说明](docs/science-width.md)。

**新增大门与操场北侧建筑：** `/structure.html?area=north-entrance` 查看四重校门和门房；`/structure.html?area=north-sports` 查看学生餐厅、圆弧楼梯筒及用户确认归校的三层白楼。实际局部重建、全景及原视频共同约束，详见 [本轮构件与来源](docs/entrance-north-buildings.md)。

2026-10-28：博学楼与一层边界小楼之间的巷道保持平行直边，保留北转角并重接南端。随博学楼新平面，路面改为约3.4米宽，两侧保留肩带；宽度仍为估计。初次拉直记录见 [原对照](artifacts/boxue-lane-straightening/README.md)，当前形体见 [本轮修正](docs/bilateral-layout.md)。

**最新连廊修正：** `/structure.html?area=boxue` 与 `/structure.html?area=lizhi` 可直接聚焦博学、励志楼。结合地面视频、全景与航拍，补齐四处内院转角、励志北端接板与博学南端转台；恢复励志低廊二层的开敞柱廊，并补外侧蓝栏杆及接入口。网页、GLB与两份Blender工程已同步，见 [连廊复核与前后对照](docs/gallery-refinements.md)。

**当前入口：`/structure.html?area=road-network`。** 主轴、两侧宿舍横巷、博学外巷、操场入口、庭园及两馆侧巷已接成连续路网；场边长楼按墙点收回并开出看台南侧通道。建筑分件和主要道路按用户要求规整，图书馆弧面与原始观察数据保留。可俯视、点选原片、叠加12,414个真实定位点，下载GLB或 [Blender工程](public/models/handan-no1-congtai.blend)。范围、补全依据和验证见 [规整路网更新](docs/road-network-update.md)。

图书馆—科学馆的本轮复核可打开 `/structure.html?area=library-science`。退台与后返翼分段建模，保留两入口间的露天前场。科学馆主横楼复核为四层，东端降低；C右侧候选连接楼约三层来自校友记忆，后侧接墙细节与室内联通仍待确认。原帧、窗行核对、旧轮廓错误及复投影见 [两馆复核](reference/spatial-layout/library-science-review/connection-review.md)。

新增 `/panorama.html`：用户提供的28处全景已可本地环视，并与结构模型中的来源卡相连。全景与航拍共同定位已核实足球场一个拍摄点；科学馆玻璃桁架门厅、两馆部分立面及教学楼蓝栏杆已结合原视频补入模型。其余站点仍区分身份对应和实际坐标，见 [全景与视频共同重建](docs/panorama-reconstruction.md)。

继续补入操场两端的可见硬地、7片球场与场线，以及励志—师本庭园的局部铺地/绿化边。当前结果也已接入 Blender，可从结构页下载 [可编辑工程](public/models/handan-no1-congtai.blend)，见 [Blender流程与本轮地面范围](docs/blender-workflow.md)。

最新主路核对入口为 `/structure.html?area=main-axis`：北入口至科学馆的主通行带、两侧砖带/路缘和四处门前行人接近带已接入；博学—超越庭园也加入已注册侧视支持的局部铺地和红边。树遮段连接及接近带尺寸仍含估算，见 [道路与庭园B范围](docs/campus-circulation.md)。

**最新实际表面入口：`/detail.html?dataset=boxue`。** 博学楼39帧局部重建的真实网格已通过轨迹对齐放进全校坐标，并据实点修改南翼屋面、外墙及一段可见女儿墙；可以直接切换实际网格/点云和结构对比。庭园也重新使用正确的71相机组件生成实际深度表面，仍保留缺面与独立局部坐标。组件选择错误的更正、几何修正与验证见 [局部实景重建](docs/actual-detailed-reconstruction.md)。

[局部实景 Blender 工程](public/models/handan-no1-congtai-detailed.blend)保留博学楼与庭园B两个独立场景的实际表面及顶点色，已在本机Blender保存重开核对；完整全校结构仍使用上面的结构工程。

**首页的原彩色场景仍是早期草图。** 不能把其旧楼位、道路、绿化或旧 GLB 当作本轮结果。首页新增“全校结构核对”入口；`/reconstruction.html` 继续保留逐段原片、失败范围、独立点云和开放观察网格。

主参考视频可见繁茂的绿色树冠、常绿松柏、黄绿绿篱和爬山虎，呈现晚春至夏季的绿叶景象；没有足够依据确定具体月份或拍摄年份。画面光照采用清晰的日光与树荫，不将视频文件名或历史地图年份当作全部建筑的统一年代。

校门的早期照片可见三重方框，用户提供的视频中可辨认四个递进红色连接块；当前模型按视频呈现多重方框，并补充最内侧一重。早期照片的来源说明仍保留当时可见的三重外观。

历史卫星图与示意图目前只作为位置先验。两座 U 形教学楼的高楼翼与低连廊、公寓和邻楼之间的分离关系、庭园步道和绿篱边界，正在重新核对；像素误差小或帧全部注册都不能证明全校布局正确。

## 本轮逐段重建

五部视频共保留 185 条审阅片段；110 条实拍片段进入普通 CPU SfM 队列，其余为仍图、片头或转场。处理结果及进度以 [逐段审计](docs/local-reconstruction-audit.md) 和 `public/reconstruction/index.json` 为准，不把仍图叠化当成相机运动。

- [工作记录](docs/reconstruction-worklog.md)、[用户确认](reference/reconstruction/user-anchors.json)、[楼翼和道路约束](reference/reconstruction/topology-constraints.json)分别保存工作顺序、已知身份和不能补造的关系。
- 原始镜头/切段、时码联系图在 `artifacts/segment-audit/<videoId>/`。正常局部重建在 `artifacts/local-sfm-v1/<segmentId>/`，包含数据库、匹配、相机、点云、统计和失败日志。
- [男生宿舍定位证据](reference/male-dorm-location/README.md)：竖屏 00:32 的“为历史开篇”楼端是男生宿舍；竖屏开头连续实拍、航拍和示意图交叉核对其定性位置。主视频 09:20 为隔围网看操场，已撤回两张旧来源卡的“内院”说明。
- 励志楼两航拍视角的联合结果在 `artifacts/group-sfm/aerial-lizhi/`；博学楼局部结果在 `artifacts/local-sfm-v1/aerial-009/`。稠密表面来自标定立体匹配及多深度图检查，开放缺口保留，未放置到全校坐标。
- 联合重建与相似变换对齐分别保留；未通过共享轨迹、独立相机或视差检查的连接会明确拒绝。独立组件的帧数并集不算一座完整建筑。

本机科学计算解释器为 `/data/miniconda3/envs/da3/bin/python`。例如：

```bash
/data/miniconda3/envs/da3/bin/python scripts/reconstruct-segments.py --jobs 4 --threads 4 --attempt-weak
/data/miniconda3/envs/da3/bin/python scripts/publish-reconstruction-audit.py
```

已完成的段会保留；遇到被中断的 `started` 记录时应先检查是否仍在运行，再使用 `--resume-interrupted` 续算。旧日志和统计会另存，数据库与已算匹配保留。网页局部结果均为任意尺度，不代表米制测量或校园绝对位置。

## 直接查看

```bash
npm install
npm run dev
```

打开终端显示的网址，通常为 `http://localhost:5173`。需要 Node.js 18.18+（推荐 20+）与支持 WebGL 2 的现代浏览器。

- 左键/单指拖动旋转，滚轮/双指缩放，右键拖动平移。
- 五个视角：校园全景、北侧校门、走进校园、沿林荫道的视频漫游、北向上俯视。
- 点选楼体或标注查看来源与可信范围。标注会避让，未显示标注的楼体仍可点选。
- 查看视频关键帧、实景照片、地图与校友文字记录；视频帧保留原片名称和时间码。可切换环绕、标注和线框。
- 下载可在 Blender 等软件中打开的 GLB，或导出附有参考说明的 PNG。
- Tab/Enter 操作按钮，Esc 关闭资料与建筑说明，聚焦画布后方向键平移。

也可以下载 [早期草图 GLB](public/models/handan-no1-congtai.glb)，在 Blender 的“文件 → 导入 → glTF 2.0”中打开。本轮真实局部点云与表面网格通过 `/reconstruction.html` 的各段下载入口获取，两者坐标没有混合。

预览：[桌面全景](artifacts/overview.png) · [手机](artifacts/mobile.png) · [模型图片](artifacts/campus-view.png)。

## 地图依据与年代

| 资料 | 年代 | 用途 |
| --- | --- | --- |
| 用户提供的《沉浸式带你回到邯郸一中丛台校区.mp4》 | 原始拍摄时间未确认 | 主要参照季节、树木、绿篱、路面与日光，关键帧保留时间码 |
| `reference/video/` 中其余校园视频 | 不同来源与时期；文件名不等于拍摄日期 | 核对建筑立面、入口、道路及相对关系 |
| [Esri World Imagery Wayback](https://www.arcgis.com/home/item.html?id=142407ec40104d678072fc4347aeacd2) | 2017-10-25 归档，实际拍摄 **2016-01-26** | 沿屋顶目视描绘楼群、田径场、校门与道路 |
| [邯郸招生考试考点材料转载](https://www.sohu.com/a/745572898_121106842) | 2023-12-20 | 校门、科学馆、实验楼、四栋教学楼及男女公寓的名称和相对位置交叉核对 |
| [OSM 校界 way 1466153441](https://www.openstreetmap.org/way/1466153441) | 2026-01-11 录入 | 与历史影像对照的不规则外边界及公园邻接关系 |
| [《怀念，邯郸市一中！》](https://www.sohu.com/a/400929488_100275353) | 2020-06-10 发布，照片拍摄日期未知 | 三重方框校门、科学馆、图书馆、旧楼、林荫路与活动场的外观 |
| [用户在校记忆](public/references/corrections.json) | 2026-10-26 提供，回忆 2017 年校区 | 将原图书馆位置纠正为实验楼附属体量；图书馆移到从北门入校看左侧，即校园东侧的对应一排 |

2023 平面示意图的方向为**南在上、东在左**，已旋转核对北向上的卫星图。旧彩色草图使用 WGS84 局部投影，原点为经度 114.4823、纬度 36.6170；新结构白模采用视频多视图地面坐标，x向东、y向上、z向南，仍为估算米制。两套坐标不能直接混用。

保存的[历史卫星图](public/references/osm-wayback-2017-overview.jpg)、[校区示意图](public/references/map-exam-2023-b.jpeg)、[边界叠加图](public/references/osm-wayback-2017-boundary-overlay.jpg)均可直接打开。地图取证见 [map-research.md](docs/map-research.md)、[osm-notes.md](docs/osm-notes.md)，航拍时码、楼层、定位修正与SfM记录见 [video-aerial-research.md](docs/video-aerial-research.md)。视频关键帧目录见 [video-sources.json](public/references/video-sources.json)，逐项图片来源见 [map-sources.json](public/references/map-sources.json) 和 [sources.json](public/references/sources.json)；校友文字证据另存于 [corrections.json](public/references/corrections.json)，不计入图片数量。原片保留在 `reference/video/`，网页仅分发用于对照的关键帧。

## 仍有不确定性的部分

- 复原不限定单一年份。2017 是历史卫星影像的归档年份，**不是实际拍摄年份**；地图、视频和照片之间的历年变化仍需逐项核对。
- 轮廓来自影像目视描绘，受屋顶透视、树冠和阴影影响。Esri 元数据记载原始分辨率 0.5 米、标称水平精度 10.16 米，不代表模型达到该精度。
- 主要建筑层数及高低体量已按视频核对；层高、楼间距离、精确窗列、未见背面、树木单株位置和遮挡处道路仍为估算。楼名参照 2023 示意图，不声称历年名称均相同。
- 图书馆早期草图使用的约55×30米放置包络是人工比例估算，新结构页以视频分翼反投影替代。弧面玻璃朝向继续保留用户澄清，整栋不旋转；白模尚未细化玻璃立面。
- 科学馆旧草图的圆顶点 `[495,387]` 误认了低门亭，已撤回。新结构页圆顶由82条实际轨迹拟合，主横楼由窗行复核为四层；地面、屋缘和圆顶分别处理，不把屋顶投影当作墙脚。
- 八条跑道、直道加半圆端形状及中心足球场/端部球场已有视频依据；圈长、道宽和场地尺寸仍为估算，不声称400米已实测。
- 当前 OSM 校界用作范围约束，不代表历史确权或测绘边界。未建模室内。

## 修改模型

- [src/data/map-layout.json](src/data/map-layout.json)：第3版18项布局要素，融合历史影像描图、校友记忆与视频核对，保留完整图书馆包络、楼层、道路、修正后的圆顶点及各自依据。来源副本存于 `public/references/map-layout.json`。
- [src/data/campus-boundary.json](src/data/campus-boundary.json)：OSM 校界与公园轮廓。
- [src/geography.js](src/geography.js)：XYZ 影像像素 → WGS84 → 校园局部米坐标，包含归档和拍摄日期。
- [src/mapped-campus.js](src/mapped-campus.js)：将地图布局、视频建筑、景观、运动场和地标组合成校园。
- [src/campus.js](src/campus.js)：视频参照的多重方框校门、门房、伸缩门与静态网格合并。
- [src/landmarks.js](src/landmarks.js)：照片及地面/航拍视频参照的科学馆、低门厅和完整图书馆长翼。
- [src/video-buildings.js](src/video-buildings.js)：四层教学楼、公寓、敞开走廊、连桥及场边两层长楼。
- [src/video-landscape.js](src/video-landscape.js)：主视频参照的树冠、树篱、爬山虎与庭园。
- [src/video-sports.js](src/video-sports.js)：八道跑道、足球场和端部球场设施。
- [src/video-materials.js](src/video-materials.js)：视频参照的墙面、道路和场地材质。
- [src/campus-data.js](src/campus-data.js)：预设相机和模型说明。
- [src/main.js](src/main.js)：浏览器渲染、交互及导出。

建筑分组及 `userData` 会作为 glTF `extras` 保留在 GLB 中，含参考影像、来源 ID 与限制说明。校正轮廓或高度后，网页会重新生成几何，点击下载即可导出新版本。

## 视频关键帧与稀疏重建

从仓库内五段原片重新提取网页所引用的关键帧（需要本机 `ffmpeg` 与 `ffprobe`）：

```bash
python3 scripts/extract-video-references.py
```

鸟瞰视频145.0—154.9秒另做了CPU SIFT稀疏SfM：100帧全部注册、7076个点，960宽图像上的平均重投影误差0.420像素。原始[点云](artifacts/video-aerial/sfm/sparse.ply)、[相机](artifacts/video-aerial/sfm/cameras.json)、[统计](artifacts/video-aerial/sfm/metrics.json)与日志保存在 `artifacts/video-aerial/sfm/`。点云只覆盖该镜头可见部分，坐标与尺度任意，未与卫星图配准；它没有为校园模型提供米制扫描或完整建筑尺寸。

本机可用的重建环境是 `/data/miniconda3/envs/da3/bin/python`（pycolmap 4.1.1）。复现脚本默认输出到独立的 `sfm-replay` 目录，保留原结果：

```bash
OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 timeout 300 /data/miniconda3/envs/da3/bin/python scripts/reconstruct-video-sfm.py > /tmp/campus-sfm-replay.log 2>&1
```

参数、时码、手工遮罩及配准限制详见 [video-aerial-research.md](docs/video-aerial-research.md)；结构化观察见 [video-aerial-observations.json](public/references/video-aerial-observations.json)。

## 构建与验证

```bash
npm run build
npm run preview
```

`dist/` 为静态站点。运行不依赖外部 CDN、地图接口或模型服务，请通过 HTTP 访问。

```bash
npm run verify
```

Playwright 真实浏览器验证场景几何、相机、点选、显示开关、本地照片与地图、GLB/PNG 导出，并用标准 GLTFLoader 重新加载 GLB，更新模型和截图。默认使用本机 `/opt/microsoft/msedge/msedge`；其他环境可设置 `PLAYWRIGHT_CHROMIUM_EXECUTABLE`。摘要见 `artifacts/verification.json`。

地图数据 © OpenStreetMap contributors，遵循 [ODbL](https://www.openstreetmap.org/copyright)。影像来源 Esri / DigitalGlobe，参考照片归原权利人所有；保存供本次建模研究与对照使用，发布时请核实相应授权。
