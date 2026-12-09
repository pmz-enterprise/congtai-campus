# Blender 工程与网页模型

按用户2026-10-28最新要求，当前先维护网页。后续主干道与楼群轴线规整没有写入Blender；以下工程同步记录截至“大门与操场北侧建筑”版本，当前网页布局见 [主干路与楼群轴线](arterial-layout.md)。

最新增加 [四重校门、门房及操场北侧餐厅/三层白楼](entrance-north-buildings.md)，同机位对照保存在 `artifacts/entrance-north-review/blender/`。两份工程的隐藏结构对照继续与当前结构GLB同步，真实扫描仍独立保留。

2026-10-28：博学楼与一层边界小楼之间的巷道已调直，南端短接口随新路端接合。[本轮同机位渲染与验证](../artifacts/boxue-lane-straightening/README.md)保留修改前后的工程和机位，材质、灯光没有调整。

最新工程包含 [博学、励志连廊修正](gallery-refinements.md)。四处转角楼板、励志北端接板、博学端部转台、低廊外侧栏杆及励志开敞二层均已同步；实景工程中隐藏的全校结构对照也更新为同一版本。相同相机的修改前后实际渲染、260个网格的保存重开核验见 [连廊Blender交付](../artifacts/gallery-length-review/blender/README.md)。

当前校园工程已同步 [连续路网与规整建筑](road-network-update.md)：三处底层通道、场边楼墙脚修正、宿舍横巷、庭园及两馆侧巷均包含在内。最终实际渲染和重开校验见 [本轮Blender交付](../artifacts/road-network-review/blender/README.md)。

当前可编辑工程是 [handan-no1-congtai.blend](../public/models/handan-no1-congtai.blend)。网页 `/structure.html` 的“下载 Blender 工程”也指向这个文件。打开后，按建筑和地面对象分集合，可继续修改网格、材质和构件。

2026-10-27新增 [局部实景工程](../public/models/handan-no1-congtai-detailed.blend)，网页 `/detail.html` 可直接下载。两个独立场景分别保存已对齐全校的博学楼实际网格、尚未全校定位的庭园B实际网格；两者没有强行合并坐标。博学场景另有默认隐藏的结构对照集合。原始顶点色、索引和坐标在Blender保存重开后逐项核对，详见 [局部实景与误差范围](actual-detailed-reconstruction.md) 和 [实际渲染及回读检查](../artifacts/detailed-blender-review/README.md)。原结构工程也已更新博学南翼的局部几何修正。

本轮实际使用本机 Blender 5.2.2 LTS 导入已验证的 [结构 GLB](../public/models/handan-no1-congtai-structure.glb)，保留分段身份、影像依据和估算说明。Python/COLMAP 负责原图相机、轨迹和统一坐标，Three.js 提供网页核对和导出；Blender 负责可编辑场景与独立渲染检查。

导入只作 glTF Y 向上到 Blender Z 向上的坐标转换：网页 `(x,y,z)` 对应 Blender `(x,-z,y)`。不为调整取景而移动楼体，也不把灯光、材质或渲染效果当作位置证据。球场、庭园和两馆使用同一份坐标。

新球场数据来自已注册的76、100、104秒航拍：两端可见硬地、7片球场色块、可见中线和实景中圈。中圈在校准地面正投影中选取145个亮线样本拟合，尺寸由原图得出，没有套用标准足球场半径。反投影到其他航拍和足球场全景的检查图保存在 `reference/spatial-layout/sports-review/`。全景近地场线仍有可见偏差，作为独立检查保留，未据此重新拟合拍摄点或宣称绝对精度。

励志—师本庭园本轮加入两片可见铺地/台缘和两条局部绿化边。重复的旧68秒粗描步道已被替换，原数据继续留档。局部SfM配准轨迹视差不足，棚架高度和柱脚未可靠定位，因此默认工程不包含V形棚架；博学—超越庭园后来已用已注册侧视补入局部铺地/红边；三圆棚和雕塑表面仍未生成，见 [主路与庭园B](campus-circulation.md)。细节见 [庭园复核](../reference/spatial-layout/gardens/README.md)。

Blender独立渲染发现部分高翼/连廊和格架交叠处产生纯黑片。已确认顶面法线和日光方向，采用可关闭的背面二次光线路径兼容节点消除伪影；相机可见表面、顶点、面和坐标都保留，原材质也保留在节点中。该展示设置不修改网页GLB或重建几何。

使用 `scripts/build-campus-blend.py` 可重新从当前 GLB 创建工程，命令参数见脚本说明。渲染、导入报告和保存后重开校验位于 `artifacts/blender-review/`。这个工程仍包含尚未核实的边界和估算尺寸，后续编辑应结合原片继续核对。
