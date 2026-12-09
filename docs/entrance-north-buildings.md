# 大门与操场北侧建筑

2026-10-28，按用户要求补入原结构中缺席的校门、学生餐厅与餐厅西侧白楼。直接查看 `/structure.html?area=north-entrance`、`/structure.html?area=north-sports`，切换俯视后仍保持对应局部。

| 对象 | 当前构件 | 依据及范围 |
| --- | --- | --- |
| 四重方框校门 | 四组递进方框、石座、红色中块、两侧平顶门房、门窗、竖校牌、收拢伸缩门 | 28秒注册航拍定位入口，门前全景及回校视频40秒核外观；门体没有合格多视图点，构件尺寸与门房深度为照片参照估计 |
| 学生餐厅 | 两段不同屋面高程的两层大厅、突出竖壁柱、两排大窗、圆弧楼梯筒及拱顶竖窗、低附体、灰檐服务窗与“学生餐厅”竖字 | 76/80/82秒航拍、46帧实际局部SfM及bc4全景相互核对；竖窗分格不当作四层楼 |
| 操场北侧白楼 | 三层独立楼体、三排窗、底层五组窗与一处门、绿檐及台阶 | 原片核三层；用户明确确认归校，具体用途不知道，名称保持描述性，不擅定功能 |

原来博学楼外巷的直化结果保持。大门车道没有新增横封构件；砖步道在石座实际足迹处扣出孔洞，周围步行铺地继续连通。

## 多线索定位

餐厅外墙全景可直接读出“学生餐厅”，食堂一、二层全景作身份及楼层旁证，不拿全景跳转次序推算位置。校门使用当前校园多视图坐标，未搬旧彩色草图的门位。新楼与校外住宅高层分开，餐厅和白楼也分栋保存。

已有 `aerial-014/models/1` 的46个真实相机、25,158个稀疏点，通过76/80秒完全相同原图中的实际像点对应，求得局部至校园的正相似变换。1,725对候选中1,530对通过预设轨迹质量门槛；1,020对拟合中900对在0.5米内，另510对留出轨迹的中位差约0.14米、P95约0.80米，离群与长尾完整保留。相机未参加拟合，转换后朝向差约0.18/0.22度。此结果增加局部结构约束，校园绝对尺度仍约±15%。

餐厅西段内屋面约9.57米、东段约10.93米、圆筒顶约13.18米，前侧高女儿墙与突出壁柱另外表达；不把所有屋顶点混成同一楼高。白楼使用实际立面点拟合近竖直墙面，再按方正先验解释楼体。窗列、门檐截面、台阶与未见背部仍有估计。

圆筒竖窗以82秒原相机射线与已解释圆筒相交，约束其位置与上下端；拱顶和宽度再据原片补入。这不是新增三角化点。红檐双门属于另一个建筑端面，没有移到餐厅；餐厅此处补的是bc4/f可见的灰檐服务窗。

## 地面控制的更正

补白楼时查出旧北操场硬地的两个76秒控制点落在白楼窗墙、抬高边界附近，被当成零高地面，造成铺地伸进白楼。已回看原帧放大网格，重读实际红色硬地边缘，保留旧像点及撤回原因。没有移动白楼去迎合错误铺地；球场线、草坪和其余道路保留。

## 文件与查看

- [入口构件与原片证据](../reference/spatial-layout/entrance-detail-review/review-zh.md)、[多源对照图](../reference/spatial-layout/entrance-detail-review/entrance-cross-source-evidence.jpg)。
- [北操场楼群与实际点复核](../reference/spatial-layout/north-sports-review/review.md)、[局部对齐记录](../reference/spatial-layout/north-sports-review/local-alignment/alignment.json)。
- 建筑数据：[入口](../src/data/entrance-detail-observations.json)、[北侧两楼](../src/data/reconstructed-north-sports.json)、[立面细节](../src/data/north-sports-detail-observations.json)。
- 网页及同机位Blender渲染：[本轮交付目录](../artifacts/entrance-north-review/)。
- [结构GLB](../public/models/handan-no1-congtai-structure.glb)、[校园Blender工程](../public/models/handan-no1-congtai.blend)、[真实扫描Blender工程](../public/models/handan-no1-congtai-detailed.blend)。

原相机、真实扫描和已确认校园坐标变换保持独立。平面图及结构发布中的新增建筑保存在 `public/reconstruction/structure/supplementary-buildings.json`，验证工具与网页读取同一批构件。
