// 以历史影像描图坐标放置；x东、z南，单位为估算米。取证见docs/map-research.md。
export const CAMPUS_SPEC = {
  targetYear: null,
  name: '邯郸市第一中学 · 丛台老校区',
  reconstruction: '未核准的校园草图；逐段视频重建另行审查',
  referencePeriod: '多时期参考，不限定单一年份',
  season: '主参考视频中的繁茂绿叶期',
  mainVideo: '沉浸式带你回到邯郸一中丛台校区.mp4',
  coordinates: 'WGS84局部坐标，x向东、z向南',
  dataFile: 'src/data/map-layout.json',
  landmarkIds: ['gate', 'science', 'library', 'field', 'teaching', 'activity', 'shiben', 'chaoyue', 'laboratory', 'boys', 'girls', 'trackside', 'northwest'],
  site: { width: 255, depth: 251 },
};

export const VIEW_PRESETS = {
  overview: { position: [295, 255, -360], target: [10, 0, -10] },
  gate: { position: [68, 12, -135], target: [70, 4, -89] },
  courtyard: { position: [65, 15, -33], target: [50, 8, 64] },
  roam: { position: [69.26, 2.2, -74.79], target: [59.67, .05, 8.61] },
  top: { position: [10, 520, -9.9], target: [10, 0, -10] },
};

export const RECONSTRUCTION_NOTE = '当前为未核准的早期校园草图，楼位、楼翼连接、道路和绿化仍需按逐段视频重建重新核实。以用户提供的校园视频、照片与在校记忆共同复原，不限定单一年份。季节、植被与日光主要参照《沉浸式带你回到邯郸一中丛台校区》。布局另参考Esri 2017归档、2016-01-26拍摄的卫星影像，楼名交叉参考2023考点示意图，校界参考2026 OSM；这些年份是资料年代。图书馆方位和弧面玻璃侧按校友记忆修正，原西侧位置恢复实验楼。未见部分、高度及细部仍有估算。';
