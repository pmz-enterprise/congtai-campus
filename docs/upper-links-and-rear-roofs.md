# 二楼跨楼连廊与科学馆背侧低屋面

本轮继续只维护网页与网页GLB，Blender保留上次导出版本。

## 二楼连通

用户确认：现有两层连廊保留，约二楼高度的步行层继续向南，励志接师本、博学接超越，不下到地面一楼。航拍54/64/72秒可辨外侧桥板、蓝栏与桥下柱；桥沿庭园外侧走，避开园内V形棚、木廊和三圆棚。原相机射线在给定约3.5米平面的结果与当前规整楼位的适配分别保存。

按用户最新纠正，两条主跨延续原低跨中轴直伸，取消此前向北墙角斜接的方案。桥宽估计2米、板厚18厘米，柱脚避开已建地面通路。师本在西端、超越在东端以独立楼外接台对应中走廊端部，主跨和接台组成连续桥板；栏杆沿联合外缘，转接处不横封。

| 连接 | 原低跨中层板心 | 接平后的实际步行板顶 |
| --- | ---: | ---: |
| 励志—师本 | 3.542m | 3.632m |
| 博学—超越 | 3.574m | 3.664m |

原中间层`level`表示板心，新桥单层`height`表示板顶。首轮实际网格检查发现9厘米台阶，修正新桥、栏杆和外接台到原板顶，原两层连廊层位不改。此前加在北长立面的两处入口凹槽已经撤销，师本/超越主楼part数据与挖孔前原件完全一致，渲染器不再生成这些孔。

楼外接台对准端面Z中点：师本约36.404、超越约36.593。2米平台纵深为解释估计。航拍112秒可见师本西端中部红色双门，超越端门受树影遮挡；门面以完整端墙外的平面构件表达，不扣除楼体、不推造整栋室内。

数据：[reconstructed-elevated-links.json](../src/data/reconstructed-elevated-links.json)；生成：[reconstruct-straight-exterior-links.py](../scripts/reconstruct-straight-exterior-links.py)（原生成命令继续作为兼容入口）；旧孔清理：[apply-elevated-link-entries.py](../scripts/apply-elevated-link-entries.py)。端面证据见 `reference/spatial-layout/upper-gallery-route-review/endpoint-review.md`，最新验证见 `reference/spatial-layout/straight-exterior-links-review/`。

网页可直达 `/structure.html?area=lizhi-shiben-elevated-link`、`/structure.html?area=boxue-chaoyue-elevated-link`，默认俯视便于查看整条桥。

## 科学馆背侧

北门方向为正面。最高段与三层退台的后半部各补一小片较低屋面，完整楼脚、共同进深17.622米、正面窗列和门厅保持。高低区域先作互斥平面分区，再分别挤出，低面上不残留旧高实顶。

最高段低面采用名义12.50米。真实点11233有三视图、约13.7°视差；两视图重三角化Y12.409/12.493/12.528，第三视图留出误差约0.55–1.24像素，支持相对高屋面低约一层。源点位置与当前窗跨规整的显示位置分别记录，不将解释范围说成精确实测边界。

三层段低面的存在由原图与用户描述共同支持，底高未获可靠三维点；暂取相邻低段屋面7.981米作名义解释。曾找到的两视图点15743高度高过邻近围墙，已拒作底面。后方独立红墙民居没有并入科学馆。

屋面建议、原片及轨迹复核见 `reference/spatial-layout/science-rear-roof-review/`。代码在 [apply-science-continuity.py](../scripts/apply-science-continuity.py)，几何渲染支持保留一个语义楼体内的屋面分区。

## 验证

最新34项实际网页检查通过：原轴共线、桥板与外台接平、转接栏口开放、旧北墙与端墙实体完整、桥下横穿、端门外观语义及科学馆低顶/60窗/共同进深。原始点云、相机、两份Blender的9项冻结哈希保持。此前9厘米高差的首失败报告仍保留为历史记录。

完整刷新、空间、地面路网、重复生成及模型导出回读通过；最终下载与构建核对见 `artifacts/straight-exterior-links-review/delivery-validation.json`，同机位前后截图与外接台近景在其 `browser/` 目录。科学馆原低屋面保持。
