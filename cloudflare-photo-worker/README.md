# 丛台老校区 · 校园照片接收服务（Cloudflare Worker + R2）

本目录提供与 3D 校园页面「欢迎上传校园照片」弹窗直连的无服务器接收端。照片与填写的年份、建筑区域、校友回忆说明会直接存入你的 **Cloudflare R2 私有存储桶**（每月 10 GB 免费存储、零出站流量费），还内置了一个带口令保护的**网页看图审阅后台**和可选的**飞书群机器人实时提醒**。

## 3 分钟部署步骤

1. **登录 Cloudflare 并创建 R2 存储桶**（首次使用 R2 需在 Cloudflare 控制台点开 R2 启用免费计划）：
   ```bash
   cd cloudflare-photo-worker
   npx wrangler login
   npx wrangler r2 bucket create congtai-campus-photos
   ```

2. **设置你的看图后台访问口令（强烈建议）与可选的飞书通知机器人**：
   ```bash
   # 设置你查看照片后台的密码（例如设一段随机密码）
   npx wrangler secret put ADMIN_TOKEN

   # （可选）如果你希望每次有人上传照片，飞书立刻收到通知，可填入飞书自定义机器人 Webhook：
   npx wrangler secret put FEISHU_WEBHOOK_URL
   ```

3. **一键部署 Worker**：
   ```bash
   npx wrangler deploy
   ```
   终端会输出你的 Worker 地址，形如：
   `https://congtai-campus-photos.<你的子域名>.workers.dev`

4. **把接口地址填入前端配置文件并推送**：
   编辑仓库根目录下的 [`public/upload-config.json`](../public/upload-config.json)，将 `endpoint` 改为：
   ```json
   {
     "endpoint": "https://congtai-campus-photos.<你的子域名>.workers.dev/api/upload",
     "maxFiles": 10,
     "maxFileSizeMB": 25,
     "githubRepo": "pmz-enterprise/congtai-campus",
     "fallbackEmail": "2059982477@qq.com"
   }
   ```
   `git commit` 并 `git push` 后，GitHub Pages 会自动重新部署，访客在 3D 页面弹窗内选图点「立即上传照片」即可直接传进你的 R2！

## 如何查看和下载大家上传的照片？

- **方式一（最方便，内置网页照片箱）**：直接浏览器打开：
  `https://congtai-campus-photos.<你的子域名>.workers.dev/admin?token=你设置的ADMIN_TOKEN`
  即可按时间倒序浏览每次投稿的建筑区域、年份、文字说明与高清原图缩略图，点击图片即可查看/下载原图。
- **方式二（Cloudflare R2 控制台）**：进入 Cloudflare Dashboard → **R2 Object Storage** → `congtai-campus-photos` → `submissions/`，每次投稿按日期与区域独立建夹，内含原图和 `manifest.json` 说明文件。
