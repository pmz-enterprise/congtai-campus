import { resolveAppUrl } from './base-url.js';

const DISMISS_STORAGE_KEY = 'congtai_photo_welcome_dismissed_v1';

const AREA_OPTIONS = [
  { value: '科学馆及后侧连接体', label: '科学馆 · 前厅 / 背侧 / 连接楼' },
  { value: '图书馆与前场', label: '图书馆 · 弧面立面 / 露天前场' },
  { value: '博学楼（教学楼）', label: '博学楼 · 立面 / 内院连廊 / 教室' },
  { value: '励志楼（教学楼）', label: '励志楼 · 立面 / 内院连廊 / 教室' },
  { value: '师本楼与超越楼', label: '师本楼 / 超越楼 · 南教学楼与连桥' },
  { value: '男女生宿舍与横巷', label: '男生 / 女生宿舍及两侧横巷' },
  { value: '北校门与主林荫路', label: '四重北校门 / 门房 / 主林荫大道' },
  { value: '操场看台与北侧餐厅白楼', label: '田径场 / 看台 / 学生餐厅与北侧建筑' },
  { value: '实验楼及周边院落', label: '实验楼 / 庭园步道 / 巷道细节' },
  { value: '校园全景与生活记忆', label: '校园航拍 / 全景 / 多区域综合老照片' },
];

const WANTED_TAGS = [
  { label: '科学馆背侧与连接体', area: '科学馆及后侧连接体' },
  { label: '男女宿舍与横巷', area: '男女生宿舍与横巷' },
  { label: '博学/励志教室与内廊', area: '博学楼（教学楼）' },
  { label: '师本/超越端面与二楼桥', area: '师本楼与超越楼' },
  { label: '餐厅与操场北侧白楼', area: '操场看台与北侧餐厅白楼' },
  { label: '老校门与林荫路', area: '北校门与主林荫路' },
];

function matchAreaOption(hint) {
  if (!hint) return '';
  const text = String(hint);
  if (text.includes('科学')) return '科学馆及后侧连接体';
  if (text.includes('图书')) return '图书馆与前场';
  if (text.includes('博学')) return '博学楼（教学楼）';
  if (text.includes('励志')) return '励志楼（教学楼）';
  if (text.includes('师本') || text.includes('超越')) return '师本楼与超越楼';
  if (text.includes('宿') || text.includes('公寓')) return '男女生宿舍与横巷';
  if (text.includes('门') || text.includes('林荫') || text.includes('主路')) return '北校门与主林荫路';
  if (text.includes('操场') || text.includes('球') || text.includes('看台') || text.includes('餐厅') || text.includes('食堂')) return '操场看台与北侧餐厅白楼';
  if (text.includes('实验') || text.includes('庭园')) return '实验楼及周边院落';
  return '校园全景与生活记忆';
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function buildGithubIssueUrl(repo, { area, year, description, contributor, fileCount }) {
  const cleanRepo = repo || 'pmz-enterprise/congtai-campus';
  const title = `[校园照片投稿] ${area || '丛台老校区'}${year ? `（${year}）` : ''}`;
  const body = [
    '### 拍摄区域 / 对应建筑',
    area || '待补充',
    '',
    '### 大致拍摄年份或届别',
    year || '待补充',
    '',
    '### 照片说明与记忆线索',
    description || '（请在此补充拍摄位置、朝向或背后的故事）',
    '',
    '### 投稿人署名（选填）',
    contributor || '热心校友',
    '',
    '### 照片附件（请将照片直接拖拽或粘贴到下方框内）',
    fileCount ? `> 已在网页端选择 ${fileCount} 张照片，请直接把照片文件拖入此编辑框即可完成上传：` : '> 请将你的校园照片直接拖入此编辑框上传：',
    '',
  ].join('\n');
  const params = new URLSearchParams({ title, body, labels: 'photo-contribution' });
  return `https://github.com/${cleanRepo}/issues/new?${params.toString()}`;
}

export function initPhotoUploadModal({ pageName = 'index', autoOpen = true } = {}) {
  let config = {
    provider: 'supabase',
    supabaseUrl: import.meta.env.VITE_SUPABASE_URL || '',
    supabaseAnonKey: import.meta.env.VITE_SUPABASE_ANON_KEY || '',
    supabaseBucket: 'campus-photos',
    endpoint: import.meta.env.VITE_PHOTO_UPLOAD_ENDPOINT || '',
    maxFiles: 10,
    maxFileSizeMB: 25,
    githubRepo: 'pmz-enterprise/congtai-campus',
    fallbackEmail: '2059982477@qq.com',
  };
  let selectedFiles = [];
  let previewUrls = new Map();
  let uploading = false;

  const dialog = document.createElement('dialog');
  dialog.className = 'photo-upload-dialog';
  dialog.id = 'photo-upload-dialog';
  dialog.setAttribute('aria-labelledby', 'pud-dialog-title');

  dialog.innerHTML = `
    <div class="pud-shell">
      <header class="pud-header">
        <div>
          <p class="pud-eyebrow"><span class="pud-eyebrow-dot"></span>CAMPUS MEMORY ARCHIVE · 校友共建征集</p>
          <h2 class="pud-title" id="pud-dialog-title">欢迎重返丛台老校区 · 上传校园照片</h2>
        </div>
        <button type="button" class="pud-close" id="pud-close-btn" aria-label="关闭上传窗口">×</button>
      </header>
      <form class="pud-body" id="pud-form" novalidate>
        <p class="pud-intro">
          这座三维校园依据公开影像、历史卫星图与校友记忆逐步还原。目前部分背街立面、连廊转角、宿舍巷道与不同年代的校园细节仍有留白——欢迎直接上传你珍藏的校园照片，一起拼齐记忆里的邯郸一中。
        </p>
        <div class="pud-wanted-box">
          <p class="pud-wanted-label">当前最需要照片核对的角落（点击可快速选定区域）：</p>
          <div class="pud-wanted-tags" id="pud-wanted-tags"></div>
        </div>

        <div class="pud-dropzone" id="pud-dropzone">
          <input type="file" id="pud-file-input" accept="image/*" multiple aria-label="选择要上传的校园照片" />
          <div class="pud-dropzone-icon" aria-hidden="true">
            <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
              <path d="M12 16V4m0 0-4 4m4-4 4 4" />
              <path d="M20 16.5A4.5 4.5 0 0 0 17.5 8h-1.1A7 7 0 1 0 4 14.9" />
              <path d="M4 19h16" />
            </svg>
          </div>
          <p class="pud-dropzone-title">点击选择照片，或直接将照片拖拽到这里</p>
          <p class="pud-dropzone-hint" id="pud-dropzone-hint">支持 JPG / PNG / WebP / HEIC 原图直传，单次最多 10 张（单张 ≤ 25 MB）</p>
        </div>
        <div class="pud-preview-grid" id="pud-preview-grid" hidden></div>

        <div class="pud-fields">
          <div class="pud-field">
            <label for="pud-area">拍摄区域 / 对应建筑</label>
            <select id="pud-area" name="area" required>
              ${AREA_OPTIONS.map(opt => `<option value="${opt.value}">${opt.label}</option>`).join('')}
            </select>
          </div>
          <div class="pud-field">
            <label for="pud-year">大致年份或届别<small>（选填）</small></label>
            <input type="text" id="pud-year" name="year" placeholder="例：2014年夏 / 2015届高三" maxlength="60" />
          </div>
          <div class="pud-field is-full">
            <label for="pud-description">位置说明与校园记忆<small>（选填，有助于对准三维建筑角度）</small></label>
            <textarea id="pud-description" name="description" placeholder="例：从博学楼三楼东侧外挂钢梯往南拍，能看到连桥和庭园绿篱……" maxlength="1000"></textarea>
          </div>
          <div class="pud-field is-full">
            <label for="pud-contributor">署名或联系方式<small>（选填，方便在档案致谢或请教细节）</small></label>
            <input type="text" id="pud-contributor" name="contributor" placeholder="昵称 / 届别 / 邮箱或微信号" maxlength="100" />
          </div>
        </div>

        <div class="pud-progress-wrap" id="pud-progress-wrap" hidden>
          <div class="pud-progress-bar"><div class="pud-progress-fill" id="pud-progress-fill"></div></div>
          <p class="pud-progress-text" id="pud-progress-text">正在上传照片…</p>
        </div>

        <div class="pud-feedback" id="pud-feedback" role="status" hidden></div>
      </form>
      <footer class="pud-footer">
        <label class="pud-dont-show">
          <input type="checkbox" id="pud-dont-show-again" checked />
          <span>下次进入不再自动弹出（仍可随时从侧栏打开）</span>
        </label>
        <div class="pud-actions">
          <button type="button" class="pud-btn-secondary" id="pud-later-btn">先逛逛三维校园</button>
          <button type="button" class="pud-btn-primary" id="pud-submit-btn">立即上传照片</button>
        </div>
      </footer>
    </div>
  `;

  document.body.append(dialog);

  const form = dialog.querySelector('#pud-form');
  const fileInput = dialog.querySelector('#pud-file-input');
  const dropzone = dialog.querySelector('#pud-dropzone');
  const previewGrid = dialog.querySelector('#pud-preview-grid');
  const areaSelect = dialog.querySelector('#pud-area');
  const yearInput = dialog.querySelector('#pud-year');
  const descInput = dialog.querySelector('#pud-description');
  const contributorInput = dialog.querySelector('#pud-contributor');
  const progressWrap = dialog.querySelector('#pud-progress-wrap');
  const progressFill = dialog.querySelector('#pud-progress-fill');
  const progressText = dialog.querySelector('#pud-progress-text');
  const feedbackBox = dialog.querySelector('#pud-feedback');
  const submitBtn = dialog.querySelector('#pud-submit-btn');
  const closeBtn = dialog.querySelector('#pud-close-btn');
  const laterBtn = dialog.querySelector('#pud-later-btn');
  const dontShowCheck = dialog.querySelector('#pud-dont-show-again');
  const tagsWrap = dialog.querySelector('#pud-wanted-tags');

  for (const tag of WANTED_TAGS) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'pud-tag-btn';
    btn.textContent = tag.label;
    btn.addEventListener('click', () => {
      areaSelect.value = tag.area;
      syncTagHighlight();
    });
    tagsWrap.append(btn);
  }

  function syncTagHighlight() {
    const current = areaSelect.value;
    for (const [idx, btn] of [...tagsWrap.children].entries()) {
      btn.classList.toggle('is-selected', WANTED_TAGS[idx]?.area === current);
    }
  }
  areaSelect.addEventListener('change', syncTagHighlight);
  syncTagHighlight();

  fetch(resolveAppUrl('/upload-config.json'), { cache: 'no-store' })
    .then(res => (res.ok ? res.json() : null))
    .then(remoteConfig => {
      if (remoteConfig && typeof remoteConfig === 'object') {
        config = {
          ...config,
          ...remoteConfig,
          supabaseUrl: remoteConfig.supabaseUrl || config.supabaseUrl,
          supabaseAnonKey: remoteConfig.supabaseAnonKey || config.supabaseAnonKey,
          endpoint: remoteConfig.endpoint || config.endpoint,
        };
        dialog.querySelector('#pud-dropzone-hint').textContent =
          `支持 JPG / PNG / WebP / HEIC 原图直传，单次最多 ${config.maxFiles} 张（单张 ≤ ${config.maxFileSizeMB} MB）`;
      }
    })
    .catch(() => {});

  function showFeedback(type, htmlContent) {
    feedbackBox.className = `pud-feedback is-${type}`;
    feedbackBox.innerHTML = htmlContent;
    feedbackBox.hidden = false;
  }

  function hideFeedback() {
    feedbackBox.hidden = true;
    feedbackBox.innerHTML = '';
  }

  function renderPreviews() {
    previewGrid.replaceChildren();
    if (!selectedFiles.length) {
      previewGrid.hidden = true;
      return;
    }
    previewGrid.hidden = false;
    selectedFiles.forEach((file, index) => {
      const item = document.createElement('div');
      item.className = 'pud-preview-item';
      let url = previewUrls.get(file);
      if (!url) {
        url = URL.createObjectURL(file);
        previewUrls.set(file, url);
      }
      const img = document.createElement('img');
      img.src = url;
      img.alt = file.name;
      const meta = document.createElement('div');
      meta.className = 'pud-preview-meta';
      meta.textContent = `${file.name} (${formatBytes(file.size)})`;
      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'pud-preview-remove';
      removeBtn.setAttribute('aria-label', `移除 ${file.name}`);
      removeBtn.textContent = '×';
      removeBtn.addEventListener('click', () => {
        const removed = selectedFiles.splice(index, 1)[0];
        if (removed && previewUrls.has(removed)) {
          URL.revokeObjectURL(previewUrls.get(removed));
          previewUrls.delete(removed);
        }
        renderPreviews();
      });
      item.append(img, meta, removeBtn);
      previewGrid.append(item);
    });
  }

  function addFiles(fileList) {
    hideFeedback();
    const incoming = [...fileList];
    if (!incoming.length) return;
    const maxBytes = (config.maxFileSizeMB || 25) * 1024 * 1024;
    const maxFiles = config.maxFiles || 10;
    const rejected = [];

    for (const file of incoming) {
      if (!file.type.startsWith('image/') && !/\.(jpe?g|png|webp|heic|heif|avif|bmp|gif)$/i.test(file.name)) {
        rejected.push(`${file.name}（非图片格式）`);
        continue;
      }
      if (file.size > maxBytes) {
        rejected.push(`${file.name}（超过 ${config.maxFileSizeMB} MB）`);
        continue;
      }
      if (selectedFiles.length >= maxFiles) {
        rejected.push(`单次最多上传 ${maxFiles} 张`);
        break;
      }
      const duplicate = selectedFiles.some(existing => existing.name === file.name && existing.size === file.size);
      if (!duplicate) selectedFiles.push(file);
    }

    fileInput.value = '';
    renderPreviews();
    if (rejected.length) {
      showFeedback('error', `部分文件未加入：${rejected.join('；')}`);
    }
  }

  fileInput.addEventListener('change', event => addFiles(event.target.files));
  dropzone.addEventListener('dragover', event => {
    event.preventDefault();
    dropzone.classList.add('is-dragover');
  });
  dropzone.addEventListener('dragleave', () => dropzone.classList.remove('is-dragover'));
  dropzone.addEventListener('drop', event => {
    event.preventDefault();
    dropzone.classList.remove('is-dragover');
    if (event.dataTransfer?.files?.length) addFiles(event.dataTransfer.files);
  });

  function buildBackupLinksHtml() {
    const issueUrl = buildGithubIssueUrl(config.githubRepo, {
      area: areaSelect.value,
      year: yearInput.value.trim(),
      description: descInput.value.trim(),
      contributor: contributorInput.value.trim(),
      fileCount: selectedFiles.length,
    });
    const mailSubject = encodeURIComponent(`[丛台老校区照片投稿] ${areaSelect.value} ${yearInput.value.trim()}`);
    const mailBody = encodeURIComponent(
      `拍摄区域：${areaSelect.value}\n大致年份：${yearInput.value.trim() || '未填'}\n说明与回忆：${descInput.value.trim() || '未填'}\n署名：${contributorInput.value.trim() || '热心校友'}\n\n（请将校园照片作为邮件附件发送，非常感谢！）`
    );
    const mailUrl = `mailto:${config.fallbackEmail || '2059982477@qq.com'}?subject=${mailSubject}&body=${mailBody}`;
    return `
      <div class="pud-backup-links">
        <a href="${issueUrl}" target="_blank" rel="noopener noreferrer">备用通道 1：跳转 GitHub Issue 拖拽传图（已预填上述信息）↗</a>
        <a href="${mailUrl}">备用通道 2：发送邮件附件至 ${config.fallbackEmail || '2059982477@qq.com'} ↗</a>
      </div>
    `;
  }

  function sanitizeAsciiName(filename) {
    const base = String(filename || 'photo').replace(/\.[a-zA-Z0-9]{2,5}$/, '');
    const ascii = base.replace(/[^a-zA-Z0-9_-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 32);
    return ascii || 'photo';
  }

  function uploadFileToSupabase(baseUrl, anonKey, bucket, objectPath, file, onProgress) {
    return new Promise((resolve, reject) => {
      const cleanBase = baseUrl.replace(/\/+$/, '');
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `${cleanBase}/storage/v1/object/${encodeURIComponent(bucket)}/${objectPath}`, true);
      xhr.setRequestHeader('apikey', anonKey);
      if (anonKey.startsWith('eyJ')) {
        xhr.setRequestHeader('Authorization', `Bearer ${anonKey}`);
      }
      xhr.setRequestHeader('x-upsert', 'false');
      xhr.setRequestHeader('Content-Type', file.type || 'image/jpeg');
      xhr.upload.addEventListener('progress', event => {
        if (event.lengthComputable && onProgress) onProgress(event.loaded, event.total);
      });
      xhr.addEventListener('load', () => {
        let payload = null;
        try { payload = JSON.parse(xhr.responseText); } catch {}
        if (xhr.status >= 200 && xhr.status < 300) resolve(payload || { Key: objectPath });
        else reject(new Error(payload?.message || payload?.error || `存储服务返回 HTTP ${xhr.status}`));
      });
      xhr.addEventListener('error', () => reject(new Error('网络连接中断，请检查网络后重试')));
      xhr.addEventListener('timeout', () => reject(new Error('上传超时，请稍后重试')));
      xhr.timeout = 120000;
      xhr.send(file);
    });
  }

  async function uploadAllToSupabase({ area, year, description, contributor }) {
    const baseUrl = config.supabaseUrl.trim().replace(/\/+$/, '');
    const anonKey = config.supabaseAnonKey.trim();
    const bucket = (config.supabaseBucket || 'campus-photos').trim();
    const now = new Date();
    const dateFolder = now.toISOString().slice(0, 10);
    const randId = (crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2, 10)).slice(0, 8);
    const submissionId = `${dateFolder.replace(/-/g, '')}-${randId}`;

    const totalBytes = selectedFiles.reduce((sum, f) => sum + (f.size || 1), 0);
    let completedBytes = 0;
    const savedFiles = [];

    for (let i = 0; i < selectedFiles.length; i++) {
      const file = selectedFiles[i];
      const extMatch = (file.name || '').match(/\.[a-zA-Z0-9]{2,5}$/);
      const ext = extMatch ? extMatch[0].toLowerCase() : '.jpg';
      const safeName = sanitizeAsciiName(file.name);
      const objectPath = `submissions/${dateFolder}/${submissionId}/${String(i + 1).padStart(2, '0')}_${safeName}${ext}`;

      await uploadFileToSupabase(baseUrl, anonKey, bucket, objectPath, file, loaded => {
        const pct = Math.min(96, Math.round(((completedBytes + loaded) / totalBytes) * 100));
        progressFill.style.width = `${pct}%`;
        progressText.textContent = `正在上传第 ${i + 1}/${selectedFiles.length} 张原图… ${pct}%`;
      });

      completedBytes += file.size || 1;
      savedFiles.push({
        bucket,
        path: objectPath,
        originalName: file.name,
        size: file.size,
        contentType: file.type || 'image/jpeg',
      });
    }

    progressFill.style.width = '98%';
    progressText.textContent = '正在登记照片说明档案…';

    const metaHeaders = {
      apikey: anonKey,
      'Content-Type': 'application/json',
      Prefer: 'return=minimal',
    };
    if (anonKey.startsWith('eyJ')) {
      metaHeaders.Authorization = `Bearer ${anonKey}`;
    }
    const metaRes = await fetch(`${baseUrl}/rest/v1/photo_submissions`, {
      method: 'POST',
      headers: metaHeaders,
      body: JSON.stringify({
        submission_id: submissionId,
        area,
        year,
        description,
        contributor,
        page: pageName,
        file_count: savedFiles.length,
        files: savedFiles,
      }),
    });

    if (!metaRes.ok) {
      let errText = '';
      try { errText = (await metaRes.json())?.message || ''; } catch {}
      console.warn('photo_submissions metadata insert warning:', metaRes.status, errText);
    }

    return { ok: true, submissionId, uploadedCount: savedFiles.length };
  }

  function uploadViaXhr(endpoint, formData) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', endpoint, true);
      xhr.upload.addEventListener('progress', event => {
        if (event.lengthComputable) {
          const pct = Math.min(99, Math.round((event.loaded / event.total) * 100));
          progressFill.style.width = `${pct}%`;
          progressText.textContent = `正在上传原图至云端档案库… ${pct}%`;
        }
      });
      xhr.addEventListener('load', () => {
        let payload = null;
        try { payload = JSON.parse(xhr.responseText); } catch {}
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(payload || { ok: true });
        } else {
          reject(new Error(payload?.error || `上传服务返回 HTTP ${xhr.status}`));
        }
      });
      xhr.addEventListener('error', () => reject(new Error('网络连接中断或跨域未放行')));
      xhr.addEventListener('timeout', () => reject(new Error('上传超时，请稍后重试')));
      xhr.timeout = 120000;
      xhr.send(formData);
    });
  }

  async function handleSubmit() {
    if (uploading) return;
    hideFeedback();

    if (!selectedFiles.length) {
      showFeedback('error', '请先点击上方虚线框或拖拽添加至少 1 张校园照片。');
      return;
    }

    const hasSupabase = Boolean((config.supabaseUrl || '').trim() && (config.supabaseAnonKey || '').trim());
    const endpoint = (config.endpoint || '').trim();
    if (!hasSupabase && !endpoint) {
      showFeedback(
        'info',
        `<strong>云端直传存储尚未填入连接参数</strong>：在 <code>public/upload-config.json</code> 填入免绑卡的 Supabase 地址与公钥后即可在此一键直传。当前你填写的说明已保留，可立即通过下方备用通道投递照片：${buildBackupLinksHtml()}`
      );
      return;
    }

    const metaPayload = {
      area: areaSelect.value,
      year: yearInput.value.trim(),
      description: descInput.value.trim(),
      contributor: contributorInput.value.trim(),
    };

    uploading = true;
    submitBtn.disabled = true;
    progressWrap.hidden = false;
    progressFill.style.width = '4%';
    progressText.textContent = '正在准备上传…';

    try {
      let result;
      if (hasSupabase) {
        result = await uploadAllToSupabase(metaPayload);
      } else {
        const formData = new FormData();
        selectedFiles.forEach(file => formData.append('photos', file, file.name));
        formData.append('area', metaPayload.area);
        formData.append('year', metaPayload.year);
        formData.append('description', metaPayload.description);
        formData.append('contributor', metaPayload.contributor);
        formData.append('page', pageName);
        formData.append('submittedAt', new Date().toISOString());
        result = await uploadViaXhr(endpoint, formData);
      }
      progressFill.style.width = '100%';
      progressText.textContent = '上传完成！';
      const count = result.uploadedCount || selectedFiles.length;
      const receipt = result.submissionId ? `（档案编号：<code>${result.submissionId}</code>）` : '';

      for (const url of previewUrls.values()) URL.revokeObjectURL(url);
      previewUrls.clear();
      selectedFiles = [];
      renderPreviews();
      form.reset();
      syncTagHighlight();

      showFeedback(
        'success',
        `<strong>已成功接收 ${count} 张校园照片！</strong>${receipt}<br />感谢你为丛台老校区三维复原提供宝贵影像，我们会结合你提供的线索核对建筑与道路细节。`
      );
    } catch (error) {
      showFeedback(
        'error',
        `直传暂未成功（${error.message}）。你也可以直接通过下方备用通道投递刚才选择的照片：${buildBackupLinksHtml()}`
      );
    } finally {
      uploading = false;
      submitBtn.disabled = false;
      setTimeout(() => {
        if (!uploading) progressWrap.hidden = true;
      }, 1800);
    }
  }

  function closeModal() {
    if (dontShowCheck.checked) {
      try { localStorage.setItem(DISMISS_STORAGE_KEY, '1'); } catch {}
    } else {
      try { localStorage.removeItem(DISMISS_STORAGE_KEY); } catch {}
    }
    if (dialog.open) dialog.close();
  }

  function openModal(presetArea = '') {
    hideFeedback();
    if (presetArea) {
      const matched = matchAreaOption(presetArea);
      if (matched) {
        areaSelect.value = matched;
        syncTagHighlight();
      }
    }
    try {
      dontShowCheck.checked = localStorage.getItem(DISMISS_STORAGE_KEY) === '1' || true;
    } catch {}
    if (!dialog.open) dialog.showModal();
  }

  submitBtn.addEventListener('click', handleSubmit);
  form.addEventListener('submit', event => {
    event.preventDefault();
    handleSubmit();
  });
  closeBtn.addEventListener('click', closeModal);
  laterBtn.addEventListener('click', closeModal);
  dialog.addEventListener('click', event => {
    if (event.target === dialog) closeModal();
  });

  document.querySelectorAll('[data-open-photo-upload]').forEach(trigger => {
    trigger.addEventListener('click', () => {
      const areaHint = trigger.dataset.uploadArea || '';
      openModal(areaHint);
    });
  });

  if (autoOpen) {
    let dismissed = false;
    try { dismissed = localStorage.getItem(DISMISS_STORAGE_KEY) === '1'; } catch {}
    const forceWelcome = new URLSearchParams(window.location.search).get('welcome') === '1';
    if (!dismissed || forceWelcome) {
      setTimeout(() => {
        if (!dialog.open) openModal();
      }, 650);
    }
  }

  return { openModal, closeModal, dialog };
}
