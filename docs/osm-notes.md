# 老一中校园地图取证与描图

2026-10-26更新：当前模型已由历史底图、用户视频和校友记忆共同约束，取消单一年份限制。本文保留地图取证过程；航拍楼层、完整图书馆与科学馆锚点修正见 [video-aerial-research.md](video-aerial-research.md)，季节以用户指定的沉浸式视频为主。

## 已取得的数据

- `public/references/osm-local-map.osm`：OpenStreetMap API 原始 XML。
- `public/references/osm-campus-boundary.geojson`：从原始 XML 提取的学校与丛台公园多边形。
- `public/references/osm-wayback-2017-overview.jpg`：Esri Wayback 2017-10-25 归档中的校园影像拼图，768 × 768 像素，北上。
- `public/references/osm-wayback-2017-overview-georef.json`：完整瓦片来源、缩放级别和地理范围。
- `public/references/osm-wayback-2017-meta-6.json`：校园点位的影像日期、分辨率与精度元数据。
- `public/references/map-layout.json`：第3版18项布局要素，底图像素描图加视频/校友修正，包含完整图书馆放置包络、视频核对楼层与新的科学馆圆顶点；建筑米制高度仍为估算。应用数据位于 `src/data/map-layout.json`。
- `public/references/osm-wayback-2017-campus-grid.jpg`：校园局部放大与原图像素坐标网格，仅便于核对，没有增加原始影像细节。
- `public/references/osm-wayback-2017-boundary-overlay.jpg`：OSM 现状校界叠加历史卫星图，仅用于交叉核对。
- `public/references/video-sources.json`：五段用户原片的网页关键帧、时间码及用途。
- `public/references/video-aerial-observations.json`：两段航拍的可见特征、楼层/材质profile、定位建议和实际SfM统计；人工估算与直接观察分别标记。

## 校区定位

公开 POI 列表给出丛台路 46 号老一中坐标 `114.488113, 36.617283`，其页面说明该数据采用腾讯地图 GCJ-02 坐标。不可直接把这一坐标叠加到 WGS84 影像；本次未据此生成几何。

OSM 提供学校多边形 [way 1466153441](https://www.openstreetmap.org/way/1466153441)，标签为 `amenity=school`、`education=school`，没有学校名称。它位于丛台公园西侧，与老一中 POI 所指地块及历史影像中的校园相符。多边形外接范围为 WGS84 经度 `114.4808735—114.4837169`，纬度 `36.6158586—36.6181124`。

该 way 是 2026-01-11 创建的第 1 版，因此只能视为现状 OSM 几何，不能称作 2017 年测绘校界。北侧屋顶存在卫星视角偏移，部分轮廓也可能跨越现状边界。丛台公园取自 [way 300220342](https://www.openstreetmap.org/way/300220342)。

原始公开 API：`https://www.openstreetmap.org/api/0.6/map?bbox=114.478,36.613,114.486,36.620`。

## 2017 归档与实际拍摄时间

官方归档索引：`https://s3-us-west-2.amazonaws.com/config.maptiles.arcgis.com/waybackconfig.json`。

本次使用 [World Imagery (Wayback 2017-10-25)](https://www.arcgis.com/home/item.html?id=142407ec40104d678072fc4347aeacd2)，归档编号 `23264`。瓦片模板为：

```text
https://wayback.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/23264/{level}/{row}/{col}
```

校园点 `114.4822, 36.6169` 对应元数据服务的第 6 层查询结果为：

| 字段 | 值 |
| --- | --- |
| SRC_DATE | **20160126，即 2016-01-26** |
| SRC_RES | 0.5 米 |
| SRC_ACC | 10.16 米 |
| SRC_DESC | WV02 |
| NICE_NAME | Vivid - China |
| NICE_DESC | DigitalGlobe |
| MinMapLevel / MaxMapLevel | 14 / 17 |

元数据地址：`https://metadata.maptiles.arcgis.com/arcgis/rest/services/World_Imagery_Metadata_2017_r18/MapServer/6/query?f=pjson&geometry=114.4822%2C36.6169&geometryType=esriGeometryPoint&inSR=4326&spatialRel=esriSpatialRelIntersects&outFields=*&returnGeometry=false`。

准确表述是“**2017 年地图归档，影像拍摄于 2016-01-26**”，不能称作“2017 年拍摄的卫星图”。该图为本次视频约束建模提供历史布局基底，不能独立证明后续视频与2016年间没有改建，也不将当前模型统一定年为2017年。

## 像素与地理坐标

拼图采用 17 级 XYZ 瓦片，左上瓦片坐标 `(107216, 51190)`，共 3 × 3 个 256 像素瓦片。原图左上地理坐标为 `(114.4775390625, 36.6199366256)`，右下为 `(114.4857788086, 36.6133230397)`。X 向东增大，Y 向南增大；校园附近每原图像素约对应地面 **0.9586 米**。

给定原图像素 `(px, py)`，令 `tx = 107216 + px / 256`、`ty = 51190 + py / 256`，则：

```text
longitude = tx / 2^17 × 360 − 180
latitude  = atan(sinh(π × (1 − 2 × ty / 2^17))) × 180 / π
```

若进入 Three.js 世界坐标，可先换算 Web Mercator 米制坐标，再以校园中心为原点并乘 `cos(latitude)` 近似地面尺度。也可以直接采用原图像素差乘 `0.9586`，以 X 向东、Z 向南的约定建立局部场景。

## 楼群命名与不确定项

校园平面示意图 `map-exam-2023-b.jpeg` 的指北针注明**南在上、北在下、东在左、西在右**，必须旋转 180° 才能与北向卫星图比较。对应关系为：北门两侧西男公寓、东女公寓；西北励志楼、东北博学楼；西中师本楼、东中超越楼；西南纵向实验楼；东南横向科学馆。

这些名称来自 2023 年的示意图，可以辅助辨认同一楼群，不能证明 2017 年每栋楼的名称均相同。卫星屋顶轮廓由目视描绘取得，受树冠、阴影、拍摄视角和原图分辨率影响；建筑高度没有地图测量依据。

西侧田径场在历史图中清楚可见，可约束位置与比例。视频进一步确认两条直道连接半圆端，而非纯数学椭圆；跑操03:00终点线道次1—8可读，八道已有直接依据。中央足球场及两端球场、篮球架也可见。当前模型已据此更新，但跑道总长、道宽、球场尺寸仍是比例估算，不声称已证明标准400米。

视频已交叉核对公寓、励志/博学、师本/超越为四层；图书馆及科学馆后横楼为三层；操场东侧长楼主体两层且中间有高开口。楼层观察不等于米制高度量测；局部端部/附属体高度和遮挡处仍需估算。场边长楼西沿向东调整约4像素，以协调跑道间隔，保留其人工估算性质。

科学馆北侧、西侧实验楼邻近的蓝色屋顶体量，曾被推测为图书馆候选。**2026-10-26用户根据2017年在校记忆指出原位置也是实验楼，图书馆应在从北门入校向南看左侧，即校园东侧的对应一排。** 该修正已记录为 [corrections.json](../public/references/corrections.json) 中的 `alumni-memory-2017`；模型将西侧蓝顶体量恢复为实验楼附属体量，图书馆改放东侧。

最初的身份及相对方位校正来自校友文字证据；之后航拍02:00、02:25—02:35又直接确认中轴东侧的图书馆、向西的弧形正面与向东的三层长翼。当前模型已补完整长翼，使用底图包络 `[525,357]`、`[582,364]`、`[578,395]`、`[521,388]` 放置，约55×30米。这个包络是视频/底图比例估算，不能当作填满的矩形足迹或精确测绘。2023示意图仍未标图书馆，视频的新证据不能倒写成该图的文字。校友文字不计入原11张照片和地图，视频关键帧另列。

用户同日进一步澄清图书馆玻璃应在弧形正面的另一侧；当时仅交换玻璃、白墙与门厅，撤回整楼转180度的误解。后续航拍补长翼时仍保持西向弧端、东向长翼（`-PI/2`），玻璃侧及入口细部另由地面视频复核，馆名不镜像。米制尺寸及未见细部继续保留估算限定。

科学馆旧圆顶点 `[495,387]` 实际落在低弧形门亭，已撤回。航拍明确圆顶属于南端三层横楼；底图屋顶投影约 `[502,406]`，保留约±5像素误差，北端门亭弧檐约 `[499,385]`。完整科学馆据南横楼安放，避免跟随旧门亭锚点北移。这些是屋顶投影，不是高精度地面坐标。

## 航拍稀疏重建

`artifacts/video-aerial/sfm/` 保存鸟瞰145.0—154.9秒的CPU SIFT/SfM结果：100帧全部注册，7076点，平均重投影误差0.420像素。`sparse.ply` 和相机轨迹保留任意尺度、任意世界坐标，仅覆盖该短镜头可见部分；因缺乏四个以上可靠的跨视频/卫星同名屋顶角点，没有地理配准。这个独立研究产物不能冒充校园米制扫描，低重投影误差也不能证明建筑尺寸准确。复现脚本为 `scripts/reconstruct-video-sfm.py`，实际参数、日志与局限见 [video-aerial-research.md](video-aerial-research.md)。

## 失败或排除的数据

Overpass 主站返回 406，镜像请求超时，因此改用 OSM 主 API 成功取得原始数据。Nominatim 对中文学校查询返回了武汉异地结果，已排除，不能用于定位。

该历史图源最高有效层级为 17；18、19 级请求均返回 403/404。失败记录保存在 `osm-wayback-2017-unsupported-detail-log.json`，未把黑色空图列为可用影像。放大图是对 17 级图的插值放大。

OSM 数据应保留 OpenStreetMap contributors / ODbL 署名；卫星影像应保留 Esri、DigitalGlobe 等图源署名。可浏览的公开影像不等同于公有领域素材。
