# 侧翼教室与主楼走廊连接修正

**后续修正：** 最靠主横楼的教室门窗已按完整房间跨度展开，替代下文按外露墙段压缩布置的旧方案。局部连接改为止于教室端墙（北约3.98米、南约2.79米），主路侧外墙保持完整。当前结果见[最内侧教室说明](inner-classroom-layout.md)；本页保留上一轮分析与对照记录。

本次按用户确认的关系修正博学、励志两栋楼：南、北侧翼每三扇外窗对应一间教室，内院走廊在连接处穿入主横翼。网页和结构 GLB 使用同一套教室边界与连接数据。

## 外三窗与内门窗的物理对应

四条侧翼外墙每层九个外窗的位置、数量及几何保持原样。沿各自外墙参数方向，第 1—3、4—6、7—9 窗分别属于一间教室；分界取第 3/4、第 6/7 窗中心之间的中点，再延伸至现有侧翼端墙。因此外墙分界为 `t=0.325/0.649`，方向相反的内墙分界为 `t=0.351/0.675`。

每间教室内侧仍为“门—宽窗—门”。开口按该教室实际露出的内墙安排：靠主横翼的房间有一部分与主横翼平面重叠，北翼对应外窗第 7—9 窗，南翼对应第 1—3 窗，不能把整段内墙重新均分为三个相同开间。当前逐层门窗记录与这些物理教室一一对应，各侧翼每层保留三扇宽窗、六扇带上亮窗的单门；相邻教室的单门各自保留。

先查看当前教室与入口平面图（[SVG](../artifacts/classroom-junction-review/current-classroom-plan.svg)／[PNG](../artifacts/classroom-junction-review/current-classroom-plan.png)）：图中直接采用当前教室边界、内外窗位及约 3.2 米内延入口；虚线标出建模边界，后方连接待定。

教室多边形、各房间可见内墙区间和开口落点见[教室与连接数据](../src/data/classroom-junctions.json)及[独立几何分析](../artifacts/classroom-junction-review/analysis/physical-rooms-and-junction-ports.json)。保留的[初步分析图](../artifacts/classroom-junction-review/analysis/physical-rooms-topplan.svg)红色内延为早期 1.65 米示意，当前结果以新图及现有数据为准。

## 走廊进入主横翼

两栋楼各有南、北两个连接处，每处一至四楼独立开口，共 **16 个分层入口**。连接处在原转角楼板后方的主横翼内院墙上实际挖出空间，并补入与原走廊楼板表面齐平的内延楼板；从侧翼可以沿走廊穿过墙线进入主楼。它们与楼内折返梯入口独立，北侧楼梯口和新走廊入口之间约 0.40 米的墙墩保留。

入口名义宽约 1.65 米、净高约 2.7 米。边缘廊柱占用部分名义宽度，通行核查采用避开柱面的约 1.41 米净带；入口处裙砖已按实际开口裁去。当前约 **3.2 米内延深度属于模型推定，不是现场实测**；外景没有确定更深处的走廊转向和完整室内平面。本次只建立必要的入口空间与楼板，未据此虚构完整教室隔墙或主路外墙的新出口。

当前局部空间在约 3.2 米处结束，末端由剩余楼体实体封闭。这个端面是尚未继续重建室内的模型边界，不是已确认的现场封堵墙；现有实现可以核对穿过原内墙线的入口，尚不能据此宣称已接通完整的主楼内部走廊网络。

结构开口与内延楼板实现见 [classroom-junctions.js](../src/classroom-junctions.js)。楼内梯、内院圆头梯及外挂钢梯继续使用原有位置与楼层连接。

## 前后对照与核查

以下截图使用相同相机，展示原来止于墙面的连接处及修正后的穿墙入口。

| 楼栋 | 修改前 | 修改后 |
| --- | --- | --- |
| 博学北连接处 | [前图](../artifacts/classroom-junction-review/browser/before-boxue-north-junction.png) | [后图](../artifacts/classroom-junction-review/browser/after-boxue-north-junction.png) |
| 励志北连接处 | [前图](../artifacts/classroom-junction-review/browser/before-lizhi-north-junction.png) | [后图](../artifacts/classroom-junction-review/browser/after-lizhi-north-junction.png) |

沿走廊直视入口：[博学楼](../artifacts/classroom-junction-review/browser/after-boxue-north-corridor-axis.png) · [励志楼](../artifacts/classroom-junction-review/browser/after-lizhi-north-corridor-axis.png)。绿色楼板延伸进主横楼，末端是当前建模范围的边界。

核查覆盖四个侧翼、四层、三间教室的外窗与内门窗对应，以及 16 个入口的空间净空、向内约 3 米的通行路径、约 2.95 米内的楼板连续与高度、保留墙墩。逐项结果以[浏览器几何报告](../artifacts/classroom-junction-review/browser/validation.json)为准；脚本和基线说明见[复核目录](../artifacts/classroom-junction-review/README.md)。外窗数据、外窗生成代码和原始楼体平面与修改前记录的 SHA-256 一致。

最终检查通过：48 组教室对应、240 个楼板采样点、320 条净带通行射线。名义宽度两端的额外探针只命中保留廊柱，未命中裙砖、栏杆或封口墙；完整室内交通仍需另行核实。

## 最新澄清（2026-10-31）

用户明确确认实际建筑不应打穿，主路侧完整外墙必须保留。此前“直通主路侧”的表述不能作为打穿楼体的依据，贯穿提案已撤回。现有约 3.2 米空间仅为局部连接示意，真实后续走向未定；本次只记录该约束，不修改模型或扩大楼体开口。
