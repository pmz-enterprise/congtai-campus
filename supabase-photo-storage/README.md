# 免绑卡方案：使用 Supabase 免费接收校园照片（无需任何信用卡）

Supabase 提供永久免费额度（**1 GB 原图存储 + 500 MB 数据库，完全免绑信用卡**，直接用你的 GitHub 账号一键登录即可创建）。前端弹窗已原生支持直传 Supabase，访客在 3D 页面内无需登录、无需跳转即可直接选图上传。

## 2 分钟配置步骤

1. **用 GitHub 一键登录创建免费项目**：
   - 打开 <https://supabase.com/dashboard> → 点击 **Continue with GitHub**（无需绑卡）。
   - 点击 **New project**，项目名填 `congtai-campus`，设置一个数据库密码，Region 选离国内较近的 **Northeast Asia (Tokyo)** 或 **Southeast Asia (Singapore)**，点击 **Create new project**（等待约 30 秒初始化完成）。

2. **一键初始化照片桶与投稿表**：
   - 在项目左侧菜单点击 **SQL Editor** → **New query**。
   - 将本目录下的 [`setup.sql`](./setup.sql) 全文复制粘贴进去，点击右下角 **Run**（显示 `Success` 即可）。

3. **复制两个公开连接参数填回配置**：
   - 在左侧菜单点击 **Project Settings（齿轮图标）** → **Data API**（或 **API Keys**）：
     - 复制 **Project URL**（形如 `https://xxxxxxxxxxxx.supabase.co`）
     - 复制 **Project API Keys** 下的 **`anon` `public`**（或 `publishable` key）
   - 填入仓库的 [`public/upload-config.json`](../public/upload-config.json)（或直接发给 AI 助手自动填写并推送）：
     ```json
     {
       "provider": "supabase",
       "supabaseUrl": "https://xxxxxxxxxxxx.supabase.co",
       "supabaseAnonKey": "eyJhbGciOi...",
       "supabaseBucket": "campus-photos",
       ...
     }
     ```
   - `git commit` 并 `git push` 后，线上 3D 页面即刻开启免登录原图直传！

## 如何查看和下载大家上传的照片？

登录 <https://supabase.com/dashboard> 进入 `congtai-campus` 项目：
- **看校友留言、年份与建筑分类**：点左侧 **Table Editor** → `photo_submissions`，所有投稿按时间清晰排列。
- **看缩略图与一键下载原图**：点左侧 **Storage** → `campus-photos` → `submissions/`，按日期与档案编号分文件夹存放，点击即可预览或下载高清原图。
