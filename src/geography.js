// 小尺度局部投影：WGS84经纬度 → 以校园为原点的估算米。
// x向东，z向南，y向上。高度仍根据照片估算。
export const GEO_ORIGIN = [114.4823, 36.6170];
export const MAP_REFERENCE = {
  zoom: 17,
  tileOrigin: [107216, 51190],
  archiveDate: '2017-10-25',
  captureDate: '2016-01-26',
  source: 'Esri World Imagery Wayback / DigitalGlobe WV02',
  sourceUrl: 'https://www.arcgis.com/home/item.html?id=142407ec40104d678072fc4347aeacd2',
  resolutionMeters: 0.5,
  statedAccuracyMeters: 10.16,
};
const RADIUS = 6378137;
const RAD = Math.PI / 180;

export function lonLatToLocal([longitude, latitude]) {
  return [
    (longitude - GEO_ORIGIN[0]) * RAD * RADIUS * Math.cos(GEO_ORIGIN[1] * RAD),
    (GEO_ORIGIN[1] - latitude) * RAD * RADIUS,
  ];
}

export function mapPixelToLonLat([x, y]) {
  const scale = 256 * 2 ** MAP_REFERENCE.zoom;
  const globalX = MAP_REFERENCE.tileOrigin[0] * 256 + x;
  const globalY = MAP_REFERENCE.tileOrigin[1] * 256 + y;
  const longitude = globalX / scale * 360 - 180;
  const mercatorY = Math.PI * (1 - 2 * globalY / scale);
  const latitude = Math.atan(Math.sinh(mercatorY)) / RAD;
  return [longitude, latitude];
}

export const mapPixelToLocal = point => lonLatToLocal(mapPixelToLonLat(point));

export function footprintTransform(pixels) {
  const corners = pixels.map(mapPixelToLocal);
  const center = corners.reduce((sum, point) => [sum[0] + point[0] / corners.length, sum[1] + point[1] / corners.length], [0, 0]);
  const dx = corners[1][0] - corners[0][0], dz = corners[1][1] - corners[0][1];
  return {
    position: [center[0], 0, center[1]],
    width: Math.hypot(dx, dz),
    depth: Math.hypot(corners[2][0] - corners[1][0], corners[2][1] - corners[1][1]),
    rotation: -Math.atan2(dz, dx),
  };
}
