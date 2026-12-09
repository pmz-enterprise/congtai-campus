const rawBase = import.meta.env.BASE_URL || './';
export const APP_BASE = rawBase.endsWith('/') ? rawBase : `${rawBase}/`;

export function resolveAppUrl(url) {
  if (!url || typeof url !== 'string') return url;
  if (/^(?:[a-z][a-z0-9+.-]*:|\/\/|#)/i.test(url)) return url;
  if (url.startsWith('/')) {
    if (APP_BASE !== '/' && APP_BASE !== './' && url.startsWith(APP_BASE)) return url;
    return `${APP_BASE}${url.slice(1)}`;
  }
  return url;
}

export function resolveDeepUrls(value) {
  if (typeof value === 'string') {
    return /^\/(?!\/)(?:reconstruction|references|models|favicon\.svg|(?:index|structure|detail|panorama|reconstruction)\.html(?:[?#]|$))/.test(value)
      ? resolveAppUrl(value)
      : value;
  }
  if (Array.isArray(value)) {
    return value.map(item => resolveDeepUrls(item));
  }
  if (value && typeof value === 'object') {
    const out = {};
    for (const [k, v] of Object.entries(value)) {
      out[k] = resolveDeepUrls(v);
    }
    return out;
  }
  return value;
}
