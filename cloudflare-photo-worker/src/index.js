const MAX_FILES = 10;
const MAX_FILE_BYTES = 25 * 1024 * 1024; // 25 MB per photo
const ALLOWED_MIME_PREFIX = 'image/';
const ALLOWED_EXT_RE = /\.(jpe?g|png|webp|heic|heif|avif|bmp|gif)$/i;

function corsHeaders(request, env) {
  const origin = request.headers.get('Origin') || '*';
  const allowedList = (env.ALLOWED_ORIGINS || '*')
    .split(',')
    .map(s => s.trim())
    .filter(Boolean);
  const allowOrigin =
    allowedList.includes('*') || allowedList.includes(origin)
      ? origin
      : allowedList[0] || '*';

  return {
    'Access-Control-Allow-Origin': allowOrigin,
    'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type, Authorization',
    'Access-Control-Max-Age': '86400',
  };
}

function jsonResponse(data, status = 200, headers = {}) {
  return new Response(JSON.stringify(data, null, 2), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      ...headers,
    },
  });
}

function sanitizeSegment(input, maxLen = 40) {
  return String(input || 'unknown')
    .replace(/[^\p{L}\p{N}_-]+/gu, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, maxLen) || 'item';
}

function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

async function notifyFeishuIfConfigured(env, manifest) {
  if (!env.FEISHU_WEBHOOK_URL) return;
  try {
    const text = [
      `📸 收到丛台老校区新照片投稿（${manifest.files.length} 张）`,
      `• 档案编号：${manifest.submissionId}`,
      `• 对应区域：${manifest.area || '未注明'}`,
      `• 拍摄年份：${manifest.year || '未注明'}`,
      `• 投稿署名：${manifest.contributor || '匿名校友'}`,
      `• 说明线索：${manifest.description || '无'}`,
    ].join('\n');
    await fetch(env.FEISHU_WEBHOOK_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ msg_type: 'text', content: { text } }),
    });
  } catch (err) {
    console.warn('Feishu webhook notification failed:', err);
  }
}

async function handleUpload(request, env, cors) {
  if (!env.PHOTO_BUCKET) {
    return jsonResponse({ ok: false, error: '服务端未绑定 R2 存储桶 PHOTO_BUCKET' }, 500, cors);
  }

  let formData;
  try {
    formData = await request.formData();
  } catch {
    return jsonResponse({ ok: false, error: '请求格式错误，需要 multipart/form-data' }, 400, cors);
  }

  const rawFiles = formData.getAll('photos').filter(item => item && typeof item === 'object' && 'arrayBuffer' in item);
  if (!rawFiles.length) {
    return jsonResponse({ ok: false, error: '未检测到上传的照片文件' }, 400, cors);
  }
  if (rawFiles.length > MAX_FILES) {
    return jsonResponse({ ok: false, error: `单次最多上传 ${MAX_FILES} 张照片` }, 400, cors);
  }

  for (const file of rawFiles) {
    const validType = (file.type && file.type.startsWith(ALLOWED_MIME_PREFIX)) || ALLOWED_EXT_RE.test(file.name || '');
    if (!validType) {
      return jsonResponse({ ok: false, error: `不支持的文件类型：${file.name}` }, 400, cors);
    }
    if (file.size > MAX_FILE_BYTES) {
      return jsonResponse({ ok: false, error: `文件超过 25 MB 上限：${file.name}` }, 400, cors);
    }
  }

  const now = new Date();
  const dateFolder = now.toISOString().slice(0, 10);
  const shortId = crypto.randomUUID().slice(0, 8);
  const area = String(formData.get('area') || '未分类区域').slice(0, 80);
  const year = String(formData.get('year') || '').slice(0, 60);
  const description = String(formData.get('description') || '').slice(0, 1200);
  const contributor = String(formData.get('contributor') || '').slice(0, 100);
  const page = String(formData.get('page') || '').slice(0, 40);

  const submissionId = `${dateFolder.replace(/-/g, '')}-${shortId}`;
  const prefix = `submissions/${dateFolder}/${submissionId}_${sanitizeSegment(area, 24)}`;

  const savedFiles = [];
  for (let i = 0; i < rawFiles.length; i++) {
    const file = rawFiles[i];
    const extMatch = (file.name || '').match(/\.[a-zA-Z0-9]{2,5}$/);
    const ext = extMatch ? extMatch[0].toLowerCase() : '.jpg';
    const baseName = sanitizeSegment((file.name || 'photo').replace(/\.[a-zA-Z0-9]{2,5}$/, ''), 40);
    const key = `${prefix}/${String(i + 1).padStart(2, '0')}_${baseName}${ext}`;

    await env.PHOTO_BUCKET.put(key, file.stream(), {
      httpMetadata: {
        contentType: file.type || 'image/jpeg',
      },
      customMetadata: {
        submissionId,
        originalName: (file.name || '').slice(0, 120),
        area,
        year,
      },
    });

    savedFiles.push({
      key,
      originalName: file.name,
      size: file.size,
      contentType: file.type || 'image/jpeg',
    });
  }

  const manifest = {
    submissionId,
    submittedAt: now.toISOString(),
    area,
    year,
    description,
    contributor,
    page,
    uploadedCount: savedFiles.length,
    files: savedFiles,
  };

  await env.PHOTO_BUCKET.put(`${prefix}/manifest.json`, JSON.stringify(manifest, null, 2), {
    httpMetadata: { contentType: 'application/json; charset=utf-8' },
  });

  await notifyFeishuIfConfigured(env, manifest);

  return jsonResponse(
    {
      ok: true,
      submissionId,
      uploadedCount: savedFiles.length,
    },
    200,
    cors
  );
}

function verifyAdminToken(url, request, env) {
  if (!env.ADMIN_TOKEN) return false;
  const queryToken = url.searchParams.get('token');
  const authHeader = request.headers.get('Authorization') || '';
  const bearerToken = authHeader.startsWith('Bearer ') ? authHeader.slice(7).trim() : '';
  return queryToken === env.ADMIN_TOKEN || bearerToken === env.ADMIN_TOKEN;
}

async function handleAdminGallery(url, request, env) {
  if (!env.ADMIN_TOKEN) {
    return new Response('尚未设置 ADMIN_TOKEN 环境变量（请运行 wrangler secret put ADMIN_TOKEN）', { status: 403 });
  }
  if (!verifyAdminToken(url, request, env)) {
    return new Response('Unauthorized: 请在 URL 附带 ?token=你的ADMIN_TOKEN', { status: 401 });
  }

  const tokenParam = encodeURIComponent(url.searchParams.get('token') || '');
  const listed = await env.PHOTO_BUCKET.list({ prefix: 'submissions/', limit: 500 });
  const manifestKeys = listed.objects
    .filter(obj => obj.key.endsWith('/manifest.json'))
    .sort((a, b) => b.uploaded.getTime() - a.uploaded.getTime())
    .slice(0, 60);

  const manifests = [];
  for (const item of manifestKeys) {
    const obj = await env.PHOTO_BUCKET.get(item.key);
    if (obj) {
      try { manifests.push(await obj.json()); } catch {}
    }
  }

  const cardsHtml = manifests.length
    ? manifests
        .map(m => {
          const imgs = (m.files || [])
            .map(f => {
              const fileUrl = `/admin/file?key=${encodeURIComponent(f.key)}&token=${tokenParam}`;
              return `<a href="${fileUrl}" target="_blank" rel="noopener"><img src="${fileUrl}" alt="${escapeHtml(f.originalName)}" loading="lazy" /><span>${escapeHtml(f.originalName)}</span></a>`;
            })
            .join('');
          return `
            <article class="card">
              <header>
                <strong>${escapeHtml(m.area)}</strong>
                <span>${escapeHtml(m.year || '年份未填')} · 编号 ${escapeHtml(m.submissionId)} · ${escapeHtml(m.submittedAt)}</span>
              </header>
              <p>${escapeHtml(m.description || '（无文字说明）')}</p>
              <footer>投稿人：${escapeHtml(m.contributor || '匿名校友')}</footer>
              <div class="photos">${imgs}</div>
            </article>
          `;
        })
        .join('')
    : '<p>目前还没有收到照片投稿。</p>';

  const html = `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>丛台老校区 · 校友投稿照片后台</title>
  <style>
    body{font-family:"Noto Sans SC",sans-serif;background:#f5f4ec;color:#263f37;max-width:1040px;margin:0 auto;padding:28px 20px}
    h1{font-weight:600;margin:0 0 6px}
    .sub{color:#6e786d;font-size:13px;margin-bottom:24px}
    .card{background:#fff;border:1px solid #dcded2;border-radius:6px;padding:18px 20px;margin-bottom:18px}
    .card header{display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;border-bottom:1px solid #eceee4;padding-bottom:10px}
    .card header span{font-size:12px;color:#7a8378}
    .card p{font-size:14px;line-height:1.75;margin:12px 0}
    .card footer{font-size:12px;color:#8c6444;margin-bottom:12px}
    .photos{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:12px}
    .photos a{display:block;text-decoration:none;color:#263f37;border:1px solid #e2e4d8;border-radius:4px;overflow:hidden;background:#f7f7f2}
    .photos img{width:100%;height:135px;object-fit:cover;display:block}
    .photos span{display:block;padding:6px 8px;font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  </style>
</head>
<body>
  <h1>重返一中 · 丛台老校区照片投稿箱</h1>
  <p class="sub">共展示最近 ${manifests.length} 次投稿（点击缩略图可查看或下载原图）</p>
  ${cardsHtml}
</body>
</html>`;

  return new Response(html, { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
}

async function handleAdminFile(url, request, env) {
  if (!verifyAdminToken(url, request, env)) {
    return new Response('Unauthorized', { status: 401 });
  }
  const key = url.searchParams.get('key') || '';
  if (!key.startsWith('submissions/')) {
    return new Response('Invalid key', { status: 400 });
  }
  const obj = await env.PHOTO_BUCKET.get(key);
  if (!obj) return new Response('Not found', { status: 404 });

  const headers = new Headers();
  obj.writeHttpMetadata(headers);
  headers.set('etag', obj.httpEtag);
  headers.set('Cache-Control', 'private, max-age=3600');
  return new Response(obj.body, { headers });
}

export default {
  async fetch(request, env) {
    const cors = corsHeaders(request, env);
    if (request.method === 'OPTIONS') {
      return new Response(null, { status: 204, headers: cors });
    }

    const url = new URL(request.url);
    if (url.pathname === '/api/health') {
      return jsonResponse({ ok: true, service: 'congtai-campus-photo-collector' }, 200, cors);
    }
    if (url.pathname === '/api/upload' && request.method === 'POST') {
      return handleUpload(request, env, cors);
    }
    if (url.pathname === '/admin' && request.method === 'GET') {
      return handleAdminGallery(url, request, env);
    }
    if (url.pathname === '/admin/file' && request.method === 'GET') {
      return handleAdminFile(url, request, env);
    }

    return jsonResponse({ ok: false, error: 'Not Found' }, 404, cors);
  },
};
