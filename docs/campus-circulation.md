# 校园道路与庭园通行

**当前版本请看 [规整建筑与连续校园路网](road-network-update.md)**，入口为 `/structure.html?area=road-network`。已补宿舍横巷、博学外巷、操场通道、师本南横路、两馆侧巷和庭园入口，并按用户说明规整主要道路。以下保留早期主轴阶段的原始依据，不能将其中“支路尚未连接”视为当前状态。

本轮入口是 `/structure.html?area=main-axis`，工具栏新增“主路核对”。点选车道、步道、路缘或庭园可查看来源与估算范围；下载的GLB与Blender工程使用同一份坐标。

## 已加入的通行关系

北侧入口、未来之星附近的绕行路口、教学楼段和科学馆门前已形成连续的主通行带。两侧红灰砖人行带与车道分开，绿篱没有横封楼门或庭园出口。宿舍附近仅放置可支持的短支路出口，没有铺成横穿两座长楼的整条道路。

教学楼到科学馆段使用34秒与114秒已注册航拍的路缘控制。全景f236、12e6、46d与连续地面视频支持道路连续和材料分区；枝干遮挡处的边线属于解释性连接。约6.36–8.70米宽是当前近似坐标内的结果，不是测绘尺寸。原像点、控制分级、相机快照、图像SHA、±像素/地面高程扰动和独立帧回投都保留在 [主轴记录](../reference/spatial-layout/avenue-review/main-axis-observations.json) 及 `src/data/reconstructed-main-axis.json`。

北轴使用24–36秒已注册视角，南接两点为西侧 `[-7.040,-22]`、东侧 `[-0.682,-22]`。曾把包含砖带的约13米外包络读作车道，现已撤回；车道、砖带和路缘分别建模。30秒控制与32秒独立候选仍有约11–15像素偏差，完整保留，不为通过检查而挪原点。北路口与圆台脚缘受树挡，只作为近似解释；未来之星圆台与雕塑尚未生成确定实体。见 [北轴复核](../reference/spatial-layout/north-axis/README.md)。

师本、超越、励志、博学各补一条约3米宽的行人接近带。全景明确显示沿路砖带连续接到楼门前，但本轮接近带中心取当前端面中线，宽度也为保守估计，不能当成门洞实测位置；通路止于台阶附近，没有生成穿楼车道。

## 博学—超越庭园

50秒已注册侧视可直接定位像台前方的局部铺地及红框三侧，避免把没有可靠相机的57.5秒顶视图直接当地图。像台地脚与顶部包络由54秒估算，52秒留出检查约0.70/0.73像素；这些检查仍受原相机和整体尺度误差影响。模型只加入约18平方米可见铺地和红边，没有补完整广场、雕塑表面或三圆棚。源图、误差与扰动范围见 [庭园B复核](../reference/spatial-layout/gardens-b-review/README.md)。

## 数据与验证

- `src/data/reconstructed-main-axis.json`：10个主路、侧步道、路缘、局部前场和行人接近带要素。
- `src/data/reconstructed-north-axis.json`：17个北入口、路口、步道和路缘要素；圆台单列为候选。
- `src/data/reconstructed-garden-b.json`：庭园B局部铺地、红边和未生成的构造依据。

旧34秒两片路面内区已从正常模型中撤下，原数据留档，避免与连续道路重叠。地面材料采用参照影像的程序纹理，砖缝间距、颜色和路缘石截面是展示估计，不是新的定位控制。

```bash
/data/miniconda3/envs/da3/bin/python scripts/reconstruct-north-axis.py
/data/miniconda3/envs/da3/bin/python scripts/reconstruct-main-avenue.py
/data/miniconda3/envs/da3/bin/python scripts/verify-campus-structure.py
/data/miniconda3/envs/da3/bin/python scripts/publish-structure-model.py
node scripts/verify-structure-viewer.mjs
```

空间检查确认10块主车道组成连通网络、接合点一致、新增地面未侵入现有楼体。浏览器另用190个实际向下射线检查中段路面没有缺面，核对四条门前通路、庭园红边正法线、来源链接和GLB重新载入。这些程序检查不代表整条路缘均已从影像精确测出；树下种植边界、完整支路和构造高度继续保留未知。
