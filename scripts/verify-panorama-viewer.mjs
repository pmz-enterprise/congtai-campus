import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { chromium } from '@playwright/test';

const base = process.argv[2] ?? 'http://127.0.0.1:5173';
const root = fileURLToPath(new URL('../', import.meta.url));
const output = new URL('../artifacts/panorama-review/', import.meta.url);
await mkdir(output, { recursive: true });
const report = { errors: [] };
const browser = await chromium.launch({
  executablePath: '/opt/microsoft/msedge/msedge', headless: true,
  args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
});
const watch = page => {
  page.on('pageerror', error => report.errors.push(error.message));
  page.on('console', message => { if (message.type() === 'error') report.errors.push(message.text()); });
};
const ready = async page => {
  await page.waitForFunction(() => window.__PANORAMA_VIEWER__?.getState().loadedFaceCount === 6 && !window.__PANORAMA_VIEWER__.getState().loading);
  await page.locator('#panorama-loading').waitFor({ state: 'hidden' });
};
try {
  const manifest = JSON.parse(await readFile(new URL('../public/reconstruction/panorama/manifest.json', import.meta.url), 'utf8'));
  assert.equal(manifest.scenes.length, 28);
  report.assets = { scenes: manifest.scenes.length, faces: 0, bytes: 0, sourceHashesRetained: true };
  for (const scene of manifest.scenes) for (const face of ['f', 'r', 'b', 'l', 'u', 'd']) {
    const image = scene.faces[face];
    const bytes = await readFile(new URL(`../public${image.url}`, import.meta.url));
    assert.equal(createHash('sha256').update(bytes).digest('hex'), image.sha256);
    assert(image.sourceSha256?.length === 64 && image.sourceUrl);
    assert.equal(image.width, 1024); assert.equal(image.height, 1024);
    assert(image.resizing.includes('no rotation, reflection, crop, or watermark removal'));
    report.assets.faces++; report.assets.bytes += bytes.length;
  }
  const page = await browser.newPage({ viewport: { width: 1280, height: 1000 }, deviceScaleFactor: 1 });
  watch(page);
  const sourceScene = '46d527f0fd082167';
  await page.goto(`${base}/panorama.html?scene=${sourceScene}`, { waitUntil: 'networkidle' });
  await ready(page);
  assert(await page.locator('#panorama-viewport canvas').isVisible());
  assert.equal(await page.locator('#panorama-scenes option').count(), 28);
  assert.equal(await page.locator('#panorama-title').textContent(), '法桐大道');
  assert((await page.locator('.panorama-context').textContent()).includes('目录顺序不代表相邻或道路连通'));
  assert((await page.locator('#panorama-source').getAttribute('href')).includes('cm720.com/tour/201998c0555be124'));
  assert.equal(await page.locator('.panorama-links a[href="/structure.html"]').count(), 1);
  await page.screenshot({ path: new URL('desktop.png', output).pathname });
  const front = await page.evaluate(() => {
    const v = window.__PANORAMA_VIEWER__;
    v.setView(0, 0, 90);
    return { data: v.renderer.domElement.toDataURL('image/png'), width: v.renderer.domElement.width, height: v.renderer.domElement.height };
  });
  assert.equal(front.width, 1000); assert.equal(front.height, 1000);
  await writeFile(new URL('source-f-render.png', output), Buffer.from(front.data.split(',')[1], 'base64'));
  for (const [face, yaw, pitch] of [['r', 90, 0], ['b', 180, 0], ['l', -90, 0], ['u', 0, -89.95], ['d', 0, 89.95]]) {
    const data = await page.evaluate(({ yaw, pitch }) => {
      const v = window.__PANORAMA_VIEWER__;
      v.setView(yaw, pitch, 90);
      return v.renderer.domElement.toDataURL('image/png');
    }, { yaw, pitch });
    await writeFile(new URL(`source-${face}-render.png`, output), Buffer.from(data.split(',')[1], 'base64'));
  }
  await page.evaluate(() => window.__PANORAMA_VIEWER__.setView(0, 0, 90));
  const canvas = page.locator('#panorama-viewport canvas');
  await canvas.hover();
  const box = await canvas.boundingBox();
  await page.mouse.move(box.x + box.width * .6, box.y + box.height * .5);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * .3, box.y + box.height * .6, { steps: 10 });
  await page.mouse.up();
  report.drag = await page.evaluate(() => window.__PANORAMA_VIEWER__.getState());
  assert(Math.abs(report.drag.yaw) > 15 && Math.abs(report.drag.pitch) > 3);
  await page.mouse.wheel(0, -200);
  await page.waitForFunction(() => window.__PANORAMA_VIEWER__.getState().fov < 90);
  report.zoomFov = await page.evaluate(() => window.__PANORAMA_VIEWER__.getState().fov);
  await canvas.focus();
  const beforeKeyboard = await page.evaluate(() => window.__PANORAMA_VIEWER__.getState().yaw);
  await page.keyboard.press('ArrowRight');
  assert(Math.abs((await page.evaluate(() => window.__PANORAMA_VIEWER__.getState().yaw)) - beforeKeyboard) > 5);
  await page.locator('#panorama-reset').click();
  assert.equal(await page.evaluate(() => window.__PANORAMA_VIEWER__.getState().yaw), 0);
  await page.locator('#panorama-next').click(); await ready(page);
  assert.equal(await page.evaluate(() => window.__PANORAMA_VIEWER__.getState().sceneId), 'f236a54471ba06e5');
  await page.locator('#panorama-previous').click(); await ready(page);
  assert.equal(await page.evaluate(() => window.__PANORAMA_VIEWER__.getState().sceneId), sourceScene);
  await page.locator('#panorama-scenes').selectOption('f9e5567f855fab44'); await ready(page);
  assert.equal(await page.locator('#panorama-title').textContent(), '科学馆');
  await page.screenshot({ path: new URL('science-interior.png', output).pathname });
  report.sceneLoads = [];
  for (const entry of manifest.scenes) {
    const loaded = await page.evaluate(async id => {
      const v = window.__PANORAMA_VIEWER__;
      await v.loadScene(id);
      const group = v.scene.getObjectByName(`panorama-${id}`);
      return { id: v.getState().sceneId, faces: group.children.map(o => ({ face: o.userData.face, width: o.material.map.image.width, height: o.material.map.image.height, sourceHash: o.userData.sourceSha256 })), textures: v.renderer.info.memory.textures };
    }, entry.id);
    assert.equal(loaded.id, entry.id); assert.equal(loaded.faces.length, 6);
    assert(loaded.faces.every(f => f.width === 1024 && f.height === 1024 && f.sourceHash.length === 64));
    assert(loaded.textures <= 6, 'Scene changes must release previous GPU textures');
    report.sceneLoads.push({ id: entry.id, title: entry.title, loadedFaces: 6, liveTextures: loaded.textures });
  }
  await page.evaluate(async () => {
    const v = window.__PANORAMA_VIEWER__;
    await Promise.all([v.loadScene('cf53901951b7d8a4'), v.loadScene('46d527f0fd082167')]);
  });
  assert.equal(await page.evaluate(() => window.__PANORAMA_VIEWER__.getState().sceneId), sourceScene);
  report.staleSceneLoadCancelled = true;
  await page.goto(`${base}/panorama.html?scene=4712c49ee900a84f&yaw=45&pitch=-12&fov=75`, { waitUntil: 'networkidle' });
  await ready(page);
  report.urlView = await page.evaluate(() => window.__PANORAMA_VIEWER__.getState());
  assert.equal(report.urlView.sceneId, '4712c49ee900a84f'); assert.equal(report.urlView.yaw, 45); assert.equal(report.urlView.pitch, -12); assert.equal(report.urlView.fov, 75);
  const mobile = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 1 });
  watch(mobile);
  await mobile.goto(`${base}/panorama.html?scene=${sourceScene}`, { waitUntil: 'networkidle' }); await ready(mobile);
  const client = await mobile.context().newCDPSession(mobile);
  const mobileBox = await mobile.locator('canvas').boundingBox();
  const touch = (x, y) => ({ x, y, radiusX: 2, radiusY: 2, force: 1, id: 1 });
  await client.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [touch(270, mobileBox.y + 150)] });
  await client.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [touch(100, mobileBox.y + 200)] });
  await client.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  report.mobile = await mobile.evaluate(() => ({ width: innerWidth, scrollWidth: document.documentElement.scrollWidth, canvasHeight: document.querySelector('canvas').getBoundingClientRect().height, ...window.__PANORAMA_VIEWER__.getState() }));
  assert(report.mobile.scrollWidth <= report.mobile.width && report.mobile.canvasHeight > 400);
  assert(Math.abs(report.mobile.yaw) > 10, 'Touch dragging must rotate the actual panorama');
  await mobile.screenshot({ path: new URL('mobile.png', output).pathname });
  const python = `from PIL import Image,ImageDraw,ImageFont\nimport numpy as np,json\nfrom pathlib import Path\nr=Path(${JSON.stringify(root)})\no=r/'artifacts/panorama-review'\ns=r/'public/reconstruction/panorama/scenes/46d527f0fd082167'\na=Image.open(s/'f.jpg').convert('RGB').resize((1000,1000),Image.Resampling.BILINEAR)\nb=Image.open(o/'source-f-render.png').convert('RGB')\nx=np.asarray(a).astype(float);y=np.asarray(b).astype(float)\nnormal=float(abs(x-y).mean());mirrored=float(abs(x[:,::-1]-y).mean())\nedges={f:np.asarray(Image.open(s/(f+'.jpg')).convert('RGB')).astype(float) for f in 'frblud'}\na2=edges\npairs=[('fR-rL',a2['f'][:,-1],a2['r'][:,0]),('rR-bL',a2['r'][:,-1],a2['b'][:,0]),('bR-lL',a2['b'][:,-1],a2['l'][:,0]),('lR-fL',a2['l'][:,-1],a2['f'][:,0]),('fT-uB',a2['f'][0],a2['u'][-1]),('rT-uR',a2['r'][0],a2['u'][::-1,-1]),('bT-uT',a2['b'][0],a2['u'][0,::-1]),('lT-uL',a2['l'][0],a2['u'][:,0]),('fB-dT',a2['f'][-1],a2['d'][0]),('rB-dR',a2['r'][-1],a2['d'][:,-1]),('bB-dB',a2['b'][-1],a2['d'][-1,::-1]),('lB-dL',a2['l'][-1],a2['d'][::-1,0])]\nseams={n:float(abs(x-y).mean()) for n,x,y in pairs}\ncontact=Image.new('RGB',(1600,850),'#f8f6ef');d=ImageDraw.Draw(contact);f=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',21)\nd.text((15,10),'原网页面图 f（左）与浏览器真实渲染（右） · 原朝向/文字核对',font=f,fill='#263d33')\ncontact.paste(a.resize((800,800)),(0,50));contact.paste(b.resize((800,800)),(800,50));contact.save(o/'source-f-comparison.jpg',quality=94)\nprint(json.dumps({'frontMeanAbsoluteError':normal,'mirroredFrontMeanAbsoluteError':mirrored,'cubeEdgeMeanAbsoluteErrors':seams}))`;
  const { stdout } = await promisify(execFile)('/data/miniconda3/envs/da3/bin/python', ['-c', python]);
  report.orientation = JSON.parse(stdout);
  const sideComparisons = await promisify(execFile)('/data/miniconda3/envs/da3/bin/python', ['-c', `from PIL import Image\nimport numpy as np,json\nfrom pathlib import Path\nr=Path(${JSON.stringify(root)})\ns=r/'public/reconstruction/panorama/scenes/46d527f0fd082167'\no=r/'artifacts/panorama-review'\nresult={}\nfor face in 'frblud':\n a=np.asarray(Image.open(s/(face+'.jpg')).convert('RGB').resize((1000,1000),Image.Resampling.BILINEAR)).astype(float)\n b=np.asarray(Image.open(o/('source-'+face+'-render.png')).convert('RGB')).astype(float)\n result[face]=float(abs(a-b).mean())\nprint(json.dumps(result))`]);
  report.orientation.sixRenderedFaceMeanAbsoluteErrors = JSON.parse(sideComparisons.stdout);
  assert(Object.values(report.orientation.sixRenderedFaceMeanAbsoluteErrors).every(error => error < 12), 'Every actual rendered cube face, including up/down, must agree with its original image orientation');
  assert(report.orientation.frontMeanAbsoluteError < 12, 'Front source pixels must agree with the actual square 90-degree render');
  assert(report.orientation.frontMeanAbsoluteError < report.orientation.mirroredFrontMeanAbsoluteError * .35, 'Front rendering must retain original text direction, never mirror the source');
  assert(Object.values(report.orientation.cubeEdgeMeanAbsoluteErrors).every(error => error < 25), 'Original top/bottom and lateral face edges must agree in the implemented cube orientation');
  assert.deepEqual(report.errors, []);
  report.status = 'passed';
} catch (error) {
  report.status = 'failed'; report.failure = error.stack;
  throw error;
} finally {
  report.checkedAt = new Date().toISOString();
  await writeFile(new URL('browser-report.json', output), JSON.stringify(report, null, 2));
  await browser.close();
}
console.log(JSON.stringify({ status: report.status, assets: report.assets, loadedScenes: report.sceneLoads.length, mobile: report.mobile, orientation: report.orientation, errors: report.errors }, null, 2));
