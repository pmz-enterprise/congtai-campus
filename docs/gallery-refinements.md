# 博学、励志蓝栏杆连廊复核

2026-10-27，用户确认偏短的是博学与励志楼两处蓝栏杆连廊。本轮对照原航拍、地面漫游、CM720全景和已配准的局部SfM，分别修正楼板接合、栏杆与开敞楼层。网页直接入口为 `/structure.html?area=boxue`、`/structure.html?area=lizhi`，可在斜视与北向上俯视之间切换。

## 已修改的构件

| 部位 | 原模型问题 | 当前修改 |
| --- | --- | --- |
| 博学内院西侧两角 | 横向连廊与纵向连廊仅角点相碰，缺少能转弯的楼板 | 每角增加约1.65×1.65米的接墙楼板，逐层连接；横廊含接板的总长约22.26→23.91米 |
| 励志内院东侧两角 | 同样缺少转角楼板 | 两角逐层补齐，保留开放内院 |
| 励志北廊西端 | 到低前廊仍有约0.61米断口 | 在低廊对应高度补短接板，上部不生成悬空高桥 |
| 两楼低前廊 | 仅有内院侧长栏杆，外侧蓝栏杆漏建 | 两个长边分别生成栏杆；与高廊相接处留出通行口 |
| 励志低前廊二层 | 生成器把约3.54–7.08米这一层封成了实体墙 | 改为通透柱廊与楼板 |
| 博学低廊南端 | 缺少照片中可见的端部转台 | 补入约2.4米宽的弧端平台及随弧栏杆，半径和板厚按照片估算 |

励志北廊低处包含两端接板后约21.87→24.13米，南廊约22.48→24.13米。以上数字来自当前模型坐标，包含解释性补全，不是现场测量。博学、励志低前直跨的原轮廓分别约26.89米、24.71米，本轮保持原长；楼位、尺度变换、真实扫描和原始相机均保留。

转角补板不会自动沿所有外边生成栏杆。低廊内侧在横廊接入处切出栏杆开口，外侧栏杆连续保留，避免出现“有地板但栏杆把路横挡住”的连接。

## 影像和局部重建依据

- 博学：航拍50/52/54秒、博学两处全景及主片院内镜头；[逐项复核](../reference/spatial-layout/gallery-length-review/boxue-review.md)、[原片对照](../reference/spatial-layout/gallery-length-review/boxue-before-after-52.jpg)。
- 励志：航拍62/64/66/72秒，全景48f、639与主片09:27之后已获用户确认的内院；[逐项数据](../reference/spatial-layout/gallery-length-review/lizhi-review.json)、[原片对照](../reference/spatial-layout/gallery-length-review/lizhi-length-comparison-64.jpg)。
- 博学楼梯蓝罩使用局部 `aerial-009` 的29个去重真实轨迹点，经既有相似变换放入校园坐标。约9–13米高的点属于罩体，不能当踏步高程。证据见 [原始点与高度解释](../reference/spatial-layout/gallery-length-review/boxue-stair-source-points.json)。
- 两楼完整弧梯、踏步与玻璃/蓝罩仍待继续细化；本轮只补采用证据支持的博学端平台，未把候选楼梯方案当成完整成品。

## 查看结果

实际Blender渲染使用同一相机、焦距、分辨率和光照，左为冻结旧工程，右为当前工程：

- [励志修改前后](../artifacts/gallery-length-review/blender/before-after-lizhi.png)：可看到原二层实墙恢复为开廊。
- [博学修改前后](../artifacts/gallery-length-review/blender/before-after-boxue.png)。
- [博学转角修改前后](../artifacts/gallery-length-review/blender/before-after-boxue-corner.png)：可看到原楼板断口被补齐。

[校园Blender工程](../public/models/handan-no1-congtai.blend)、[实景Blender工程](../public/models/handan-no1-congtai-detailed.blend)与[结构GLB](../public/models/handan-no1-congtai-structure.glb)均已更新。实景工程仍保留两个独立场景，真实网格不变；隐藏结构对照与网页一致。

## 复现与验证

`scripts/apply-gallery-refinements.py` 根据两楼的复核数据更新结构清单；重复运行不会重复加构件。变更清单为 `src/data/gallery-refinements.json`，已接入结构装配及路网刷新流程。

`npm run verify:galleries` 实际打开浏览器，验证逐层转角楼板、行人高度转弯、栏杆开口、低廊内外栏杆以及励志二层开敞；36项检查通过。另有20项直达链接与相机切换检查通过。全校空间一致性、既有路网连通和标准GLTF导出回读也通过。

校园及隐藏对照各260个结构网格已用Blender保存重开，并与新鲜导入GLB逐项比对。两处真实扫描的坐标、索引与顶点色保持一致。报告及构建、下载文件验证汇总见 [交付验证](../artifacts/gallery-length-review/delivery-validation.json)。
