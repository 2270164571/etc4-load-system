/**
 * Cloudflare Worker Gateway for etc4-load-system
 * - GitHub OAuth Star check (one-time check on key issuance)
 * - AES-256-GCM encrypted 30-day access keys bound to client_id (multi-device per GitHub user)
 * - Authenticated proxy to private GitHub data repo (etc46-exam-data)
 */

const TOKEN_PREFIX = 'etc46.v1.';
const ADMIN_TOKEN_PREFIX = 'etc46.adm.v1.';
const DEFAULT_TTL_DAYS = 30;
const OAUTH_STATE_TTL_SEC = 600;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/+$/, '') || '/';

    try {
      if (request.method === 'OPTIONS') {
        return new Response(null, { status: 204, headers: corsHeaders() });
      }

      if (path === '/' || path === '/health') {
        return jsonResponse({ ok: true, service: 'etc46-exam-gateway', version: 1 });
      }
      if (path === '/auth/login' && request.method === 'GET') {
        return handleAuthLogin(url, env);
      }
      if (path === '/auth/callback' && request.method === 'GET') {
        return handleAuthCallback(url, env);
      }
      if (path === '/auth/verify' && request.method === 'GET') {
        return handleAuthVerify(request, env);
      }
      if (path === '/admin/keys' || path.startsWith('/admin/keys/')) {
        return handleAdminKeys(request, path, env);
      }
      if (path === '/admin/inbox' || path.startsWith('/admin/inbox/')) {
        return handleAdminInbox(request, url, path, env);
      }
      if (path === '/admin/online' && request.method === 'GET') {
        return handleAdminOnline(request, url, env);
      }
      if (path.startsWith('/inbox/') && request.method === 'POST') {
        return handleInboxPost(request, path, env);
      }
      if ((path === '/app/manifest.json' || path.startsWith('/app/releases/')) && (request.method === 'GET' || request.method === 'HEAD')) {
        return handleAppUpdateProxy(request, path, env);
      }

      if (request.method === 'GET' || request.method === 'HEAD') {
        return handleDataProxy(request, url, env);
      }

      return jsonResponse({ ok: false, error: 'Method Not Allowed' }, 405);
    } catch (err) {
      return jsonResponse({ ok: false, error: err?.message || 'Internal Error' }, 500);
    }
  },
};

function corsHeaders() {
  return {
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Methods': 'GET, POST, PATCH, DELETE, HEAD, OPTIONS',
    'Access-Control-Allow-Headers': 'Authorization, X-Client-Id, X-Admin-Secret, Content-Type',
  };
}

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8', ...corsHeaders() },
  });
}

function htmlResponse(title, messageHtml, status = 200) {
  const html = `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>${escapeHtml(title)}</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; background: #f8fafc; color: #0f172a; display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; padding: 24px; }
    .card { max-width: 520px; width: 100%; background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; padding: 28px; box-shadow: 0 10px 30px rgba(15,23,42,0.06); }
    h1 { font-size: 20px; margin: 0 0 12px; }
    p { line-height: 1.6; color: #334155; }
    code, textarea { font-family: ui-monospace, SFMono-Regular, monospace; background: #f1f5f9; border: 1px solid #cbd5e1; border-radius: 8px; padding: 10px; width: 100%; box-sizing: border-box; font-size: 13px; }
    a.btn { display: inline-block; margin-top: 12px; padding: 10px 18px; background: #2563eb; color: #fff; text-decoration: none; border-radius: 8px; font-weight: 600; }
  </style>
</head>
<body>
  <div class="card">
    <h1>${escapeHtml(title)}</h1>
    ${messageHtml}
  </div>
</body>
</html>`;
  return new Response(html, {
    status,
    headers: { 'Content-Type': 'text/html; charset=utf-8' },
  });
}

function escapeHtml(text) {
  return String(text || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function isAllowedLocalRedirect(rawUrl) {
  if (!rawUrl) return false;
  try {
    const parsed = new URL(rawUrl);
    return (
      parsed.protocol === 'http:' &&
      (parsed.hostname === '127.0.0.1' || parsed.hostname === 'localhost')
    );
  } catch {
    return false;
  }
}

async function importAesKey(env) {
  const raw = String(env.AES_KEY || '').trim();
  if (!raw) {
    throw new Error('Server misconfigured: AES_KEY missing');
  }
  let bytes;
  if (/^[0-9a-fA-F]{64}$/.test(raw)) {
    bytes = new Uint8Array(32);
    for (let i = 0; i < 32; i++) {
      bytes[i] = parseInt(raw.slice(i * 2, i * 2 + 2), 16);
    }
  } else {
    const bin = atob(raw.replace(/-/g, '+').replace(/_/g, '/'));
    bytes = Uint8Array.from(bin, (c) => c.charCodeAt(0));
  }
  if (bytes.length !== 32) {
    throw new Error('Server misconfigured: AES_KEY must be 32 bytes (64 hex chars or base64)');
  }
  return crypto.subtle.importKey('raw', bytes, { name: 'AES-GCM' }, false, ['encrypt', 'decrypt']);
}

function toB64Url(bytes) {
  let bin = '';
  for (let i = 0; i < bytes.length; i++) {
    bin += String.fromCharCode(bytes[i]);
  }
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function fromB64Url(str) {
  const padded = str.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((str.length + 3) % 4);
  const bin = atob(padded);
  return Uint8Array.from(bin, (c) => c.charCodeAt(0));
}

async function encryptPayload(payloadObj, env, prefix = TOKEN_PREFIX) {
  const key = await importAesKey(env);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const encoded = new TextEncoder().encode(JSON.stringify(payloadObj));
  const cipherBuf = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, encoded);
  return `${prefix}${toB64Url(iv)}.${toB64Url(new Uint8Array(cipherBuf))}`;
}

async function decryptToken(token, env, prefix = TOKEN_PREFIX) {
  if (!token || !token.startsWith(prefix)) {
    throw new Error('密钥格式无效');
  }
  const rest = token.slice(prefix.length);
  const parts = rest.split('.');
  if (parts.length !== 2) {
    throw new Error('密钥结构无效');
  }
  const iv = fromB64Url(parts[0]);
  const cipher = fromB64Url(parts[1]);
  if (iv.length !== 12 || cipher.length < 16) {
    throw new Error('密钥长度无效');
  }
  const key = await importAesKey(env);
  const plainBuf = await crypto.subtle.decrypt({ name: 'AES-GCM', iv }, key, cipher);
  return JSON.parse(new TextDecoder().decode(plainBuf));
}

async function verifyAdminPermanentToken(token, env) {
  if (!env.ADMIN_KEYS) {
    return { ok: false, status: 500, error: '服务端尚未绑定 ADMIN_KEYS KV，无法校验管理员永久密钥。' };
  }
  let payload;
  try {
    payload = await decryptToken(token, env, ADMIN_TOKEN_PREFIX);
  } catch {
    return { ok: false, status: 401, error: '管理员密钥无效或已损坏。' };
  }
  if (payload.v !== 1 || payload.type !== 'admin' || !payload.kid) {
    return { ok: false, status: 401, error: '管理员密钥载荷不完整。' };
  }
  const recordRaw = await env.ADMIN_KEYS.get(`key:${payload.kid}`);
  if (!recordRaw) {
    return { ok: false, status: 401, error: '该管理员密钥已被删除，无法继续使用。' };
  }
  let record;
  try {
    record = JSON.parse(recordRaw);
  } catch {
    return { ok: false, status: 500, error: '管理员密钥状态记录损坏。' };
  }
  if (!record.enabled) {
    return { ok: false, status: 403, error: '该管理员密钥已被手动禁用。' };
  }
  return {
    ok: true,
    key_type: 'admin',
    permanent: true,
    kid: payload.kid,
    label: record.label || payload.label || '管理端密钥',
    login: record.label || payload.label || '管理端密钥',
    iat: payload.iat,
    exp: 0,
    days_left: 0,
  };
}

async function verifyRequestAuth(request, env) {
  const auth = request.headers.get('Authorization') || '';
  const match = auth.match(/^Bearer\s+(.+)$/i);
  if (!match) {
    return { ok: false, status: 401, error: '缺少访问密钥（Authorization Bearer），请先完成 GitHub 点赞验证或配置管理端密钥。' };
  }
  const token = match[1].trim();
  if (token.startsWith(ADMIN_TOKEN_PREFIX)) {
    return verifyAdminPermanentToken(token, env);
  }

  const clientId = (request.headers.get('X-Client-Id') || '').trim();
  if (!clientId) {
    return { ok: false, status: 401, error: '缺少客户端标识（X-Client-Id）。' };
  }
  let payload;
  try {
    payload = await decryptToken(token, env, TOKEN_PREFIX);
  } catch {
    return { ok: false, status: 401, error: '访问密钥无效或已损坏，请重新验证获取。' };
  }
  const now = Math.floor(Date.now() / 1000);
  if (payload.v !== 1 || !payload.uid || !payload.cid) {
    return { ok: false, status: 401, error: '访问密钥载荷不完整。' };
  }
  if (payload.cid !== clientId) {
    return { ok: false, status: 403, error: '该密钥绑定的是其他设备，请在当前设备重新验证 GitHub 点赞状态获取专属密钥。' };
  }
  if (env.ADMIN_KEYS) {
    if (!payload.kid) {
      return { ok: false, status: 401, error: '该旧版访问密钥已失效，请重新前往 GitHub 点赞验证获取新版永久密钥。' };
    }
    const recordRaw = await env.ADMIN_KEYS.get(`key:${payload.kid}`);
    if (!recordRaw) {
      return { ok: false, status: 401, error: '该访问密钥已被管理员删除，无法继续使用。' };
    }
    try {
      const record = JSON.parse(recordRaw);
      if (!record.enabled) {
        return { ok: false, status: 403, error: '该访问密钥已被管理员禁用。' };
      }
    } catch {
      return { ok: false, status: 500, error: '访问密钥状态记录损坏。' };
    }
  }
  const isPermanent = Boolean(payload.permanent) || !payload.exp || Number(payload.exp) <= 0;
  if (!isPermanent && now >= Number(payload.exp)) {
    return { ok: false, status: 401, error: '访问密钥已过期，请重新验证 GitHub 点赞状态续签。' };
  }
  const daysLeft = isPermanent ? 0 : Math.max(0, Math.ceil((Number(payload.exp) - now) / 86400));
  return {
    ok: true,
    key_type: 'star',
    permanent: isPermanent,
    kid: payload.kid || '',
    uid: payload.uid,
    login: payload.login,
    cid: payload.cid,
    iat: payload.iat,
    exp: isPermanent ? 0 : Number(payload.exp),
    days_left: daysLeft,
  };
}

async function handleAuthLogin(url, env) {
  const cid = (url.searchParams.get('cid') || '').trim();
  const redirect = (url.searchParams.get('redirect') || '').trim();
  if (!cid || cid.length > 128) {
    return htmlResponse('参数错误', '<p>缺少有效的客户端标识（cid），请从四六级试卷工作台发起验证。</p>', 400);
  }
  if (redirect && !isAllowedLocalRedirect(redirect)) {
    return htmlResponse('回调地址不受支持', '<p>仅允许回调本地工作台地址（127.0.0.1 / localhost）。</p>', 400);
  }
  if (!env.GITHUB_OAUTH_CLIENT_ID || !env.GITHUB_OAUTH_CLIENT_SECRET) {
    return htmlResponse('服务端未配置', '<p>Worker 尚未配置 GitHub OAuth 凭据。</p>', 500);
  }

  const statePayload = {
    t: 'oauth_state',
    cid,
    redirect,
    ts: Math.floor(Date.now() / 1000),
    nonce: toB64Url(crypto.getRandomValues(new Uint8Array(8))),
  };
  const state = await encryptPayload(statePayload, env);
  const callbackUrl = `${url.origin}/auth/callback`;
  const authUrl = new URL('https://github.com/login/oauth/authorize');
  authUrl.searchParams.set('client_id', env.GITHUB_OAUTH_CLIENT_ID);
  authUrl.searchParams.set('redirect_uri', callbackUrl);
  authUrl.searchParams.set('state', state);
  authUrl.searchParams.set('scope', 'read:user');

  return Response.redirect(authUrl.toString(), 302);
}

async function handleAuthCallback(url, env) {
  const code = (url.searchParams.get('code') || '').trim();
  const stateToken = (url.searchParams.get('state') || '').trim();
  if (!code || !stateToken) {
    return htmlResponse('授权失败', '<p>GitHub 未返回有效的授权码，请重试。</p>', 400);
  }

  let state;
  try {
    state = await decryptToken(stateToken, env);
  } catch {
    return htmlResponse('授权状态无效', '<p>授权会话已失效或被篡改，请从工作台重新发起验证。</p>', 400);
  }
  const now = Math.floor(Date.now() / 1000);
  if (state.t !== 'oauth_state' || now - Number(state.ts || 0) > OAUTH_STATE_TTL_SEC) {
    return htmlResponse('授权已超时', '<p>本次 GitHub 授权已超时（超过 10 分钟），请返回工作台重试。</p>', 400);
  }

  const tokenResp = await fetch('https://github.com/login/oauth/access_token', {
    method: 'POST',
    headers: {
      'Accept': 'application/json',
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      client_id: env.GITHUB_OAUTH_CLIENT_ID,
      client_secret: env.GITHUB_OAUTH_CLIENT_SECRET,
      code,
      redirect_uri: `${url.origin}/auth/callback`,
    }),
  });
  const tokenJson = await tokenResp.json();
  const oauthToken = tokenJson.access_token;
  if (!oauthToken) {
    return htmlResponse('GitHub 授权失败', `<p>换取 GitHub 令牌失败：${escapeHtml(tokenJson.error_description || tokenJson.error || '未知错误')}</p>`, 400);
  }

  const ghHeaders = {
    'Authorization': `Bearer ${oauthToken}`,
    'Accept': 'application/vnd.github+json',
    'User-Agent': 'etc46-exam-gateway',
  };

  const userResp = await fetch('https://api.github.com/user', { headers: ghHeaders });
  if (!userResp.ok) {
    return htmlResponse('读取用户信息失败', '<p>无法获取您的 GitHub 账号信息，请稍后重试。</p>', 502);
  }
  const ghUser = await userResp.json();

  const starOwner = env.STAR_REPO_OWNER || '2270164571';
  const starRepo = env.STAR_REPO_NAME || 'etc4-load-system';
  const starResp = await fetch(`https://api.github.com/user/starred/${starOwner}/${starRepo}`, {
    headers: ghHeaders,
  });

  if (starResp.status !== 204) {
    const repoUrl = `https://github.com/${starOwner}/${starRepo}`;
    return htmlResponse(
      '尚未检测到项目 Star',
      `<p>你好 <strong>${escapeHtml(ghUser.login)}</strong>，暂未检测到你对项目仓库点亮 Star。</p>
       <p>请先点击下方按钮前往 GitHub 仓库右上角点亮 <strong>Star</strong>，然后刷新本页面或返回工作台重新验证：</p>
       <p><a class="btn" href="${escapeHtml(repoUrl)}" target="_blank" rel="noopener">前往 GitHub 点亮 Star</a></p>`,
      403
    );
  }

  const iat = Math.floor(Date.now() / 1000);
  const kid = `star-${toB64Url(crypto.getRandomValues(new Uint8Array(6)))}`;
  if (env.ADMIN_KEYS) {
    const issuedStamp = new Date(iat * 1000).toISOString().replace(/[-:TZ.]/g, '').slice(0, 14);
    const record = {
      kid,
      label: `GitHub Star · ${ghUser.login}`,
      key_type: 'star',
      source: 'github_star',
      enabled: true,
      permanent: true,
      github_login: ghUser.login,
      github_uid: ghUser.id,
      client_id: state.cid,
      meta: {
        key_code: kid,
        header_prefix: 'GITHUB',
        issued_time: issuedStamp,
        note: `GitHub 点赞自动签发 · 账号 @${ghUser.login} · 设备 ${state.cid}`,
      },
      created_at: iat,
      updated_at: iat,
    };
    await env.ADMIN_KEYS.put(`key:${kid}`, JSON.stringify(record));
  }
  const accessKey = await encryptPayload(
    {
      v: 1,
      type: 'star',
      kid,
      uid: ghUser.id,
      login: ghUser.login,
      cid: state.cid,
      permanent: true,
      iat,
      exp: 0,
    },
    env
  );

  if (state.redirect && isAllowedLocalRedirect(state.redirect)) {
    const target = new URL(state.redirect);
    target.searchParams.set('key', accessKey);
    target.searchParams.set('login', ghUser.login);
    target.searchParams.set('expires_at', '0');
    target.searchParams.set('permanent', '1');
    return Response.redirect(target.toString(), 302);
  }

  return htmlResponse(
    '验证成功，已签发永久访问密钥',
    `<p>你好 <strong>${escapeHtml(ghUser.login)}</strong>，已确认你为项目点亮 Star！</p>
     <p>请复制下方专属访问密钥并粘贴到工作台「设置 → GitHub 点赞授权与访问密钥」中（永久有效，绑定当前设备）：</p>
     <textarea rows="4" readonly onclick="this.select()">${escapeHtml(accessKey)}</textarea>`
  );
}

async function handleAuthVerify(request, env) {
  const res = await verifyRequestAuth(request, env);
  if (!res.ok) {
    return jsonResponse({ ok: false, error: res.error }, res.status);
  }
  return jsonResponse({
    ok: true,
    key_type: res.key_type,
    permanent: res.permanent,
    kid: res.kid || '',
    label: res.label || '',
    uid: res.uid || 0,
    login: res.login,
    cid: res.cid || '',
    iat: res.iat,
    exp: res.exp,
    days_left: res.days_left,
  });
}

function constantTimeEqual(a, b) {
  if (!a || !b || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

async function handleAdminKeys(request, path, env) {
  const adminSecret = String(env.ADMIN_API_SECRET || '').trim();
  if (!adminSecret) {
    return jsonResponse({ ok: false, error: '服务端未配置 ADMIN_API_SECRET' }, 500);
  }
  const supplied = (request.headers.get('X-Admin-Secret') || '').trim();
  if (!constantTimeEqual(supplied, adminSecret)) {
    return jsonResponse({ ok: false, error: '管理员口令错误（X-Admin-Secret）' }, 401);
  }
  if (!env.ADMIN_KEYS) {
    return jsonResponse({ ok: false, error: '服务端未绑定 ADMIN_KEYS KV 命名空间' }, 500);
  }

  if (path === '/admin/keys' && request.method === 'GET') {
    const list = await env.ADMIN_KEYS.list({ prefix: 'key:' });
    const items = [];
    for (const entry of list.keys) {
      const raw = await env.ADMIN_KEYS.get(entry.name);
      if (!raw) continue;
      try {
        items.push(JSON.parse(raw));
      } catch {
        // skip corrupted record
      }
    }
    items.sort((a, b) => Number(b.created_at || 0) - Number(a.created_at || 0));
    return jsonResponse({ ok: true, items });
  }

  if (path === '/admin/keys' && request.method === 'POST') {
    let body = {};
    try {
      body = await request.json();
    } catch {
      body = {};
    }
    const label = String(body.label || '管理端永久密钥').trim().slice(0, 64) || '管理端永久密钥';
    const enabled = body.enabled !== false;
    const rawKid = typeof body.kid === 'string' ? body.kid.trim() : '';
    let kid = /^[A-Za-z0-9_-]{4,64}$/.test(rawKid)
      ? rawKid
      : `adm-${toB64Url(crypto.getRandomValues(new Uint8Array(6)))}`;
    if (rawKid && (await env.ADMIN_KEYS.get(`key:${kid}`))) {
      kid = `${kid.slice(0, 56)}-${toB64Url(crypto.getRandomValues(new Uint8Array(3)))}`;
    }
    const now = Math.floor(Date.now() / 1000);
    const meta = body.meta && typeof body.meta === 'object' ? body.meta : undefined;
    const record = {
      kid,
      label,
      enabled,
      permanent: true,
      ...(meta ? { meta } : {}),
      created_at: now,
      updated_at: now,
    };
    await env.ADMIN_KEYS.put(`key:${kid}`, JSON.stringify(record));
    const accessKey = await encryptPayload(
      { v: 1, type: 'admin', kid, label, iat: now },
      env,
      ADMIN_TOKEN_PREFIX
    );
    return jsonResponse({ ok: true, key: accessKey, record }, 201);
  }

  const kidMatch = path.match(/^\/admin\/keys\/([A-Za-z0-9_-]+)$/);
  if (!kidMatch) {
    return jsonResponse({ ok: false, error: '无效的密钥管理路径' }, 404);
  }
  const kid = kidMatch[1];
  const kvKey = `key:${kid}`;

  if (request.method === 'PATCH') {
    const raw = await env.ADMIN_KEYS.get(kvKey);
    if (!raw) {
      return jsonResponse({ ok: false, error: '密钥不存在或已被删除' }, 404);
    }
    let body = {};
    try {
      body = await request.json();
    } catch {
      return jsonResponse({ ok: false, error: '请求体必须为 JSON' }, 400);
    }
    const record = JSON.parse(raw);
    if (typeof body.enabled === 'boolean') {
      record.enabled = body.enabled;
    }
    if (typeof body.label === 'string' && body.label.trim()) {
      record.label = body.label.trim().slice(0, 64);
    }
    record.updated_at = Math.floor(Date.now() / 1000);
    await env.ADMIN_KEYS.put(kvKey, JSON.stringify(record));
    return jsonResponse({ ok: true, record });
  }

  if (request.method === 'DELETE') {
    const existing = await env.ADMIN_KEYS.get(kvKey);
    if (!existing) {
      return jsonResponse({ ok: false, error: '密钥不存在或已被删除' }, 404);
    }
    await env.ADMIN_KEYS.delete(kvKey);
    return jsonResponse({ ok: true, deleted: true, kid });
  }

  return jsonResponse({ ok: false, error: 'Method Not Allowed' }, 405);
}

async function handleDataProxy(request, url, env) {
  const authRes = await verifyRequestAuth(request, env);
  if (!authRes.ok) {
    return jsonResponse({ ok: false, error: authRes.error }, authRes.status);
  }
  if (!env.GITHUB_DATA_TOKEN) {
    return jsonResponse({ ok: false, error: '服务端未配置 GITHUB_DATA_TOKEN' }, 500);
  }

  let relPath = decodeURIComponent(url.pathname).replace(/^\/+/, '');
  if (relPath.startsWith('data/')) {
    relPath = relPath.slice('data/'.length);
  }
  if (!relPath || relPath.includes('..') || relPath.startsWith('.git')) {
    return jsonResponse({ ok: false, error: '非法文件路径' }, 400);
  }

  // Prefer private Cloudflare R2 bucket for media/ assets (zero egress, no GitHub raw limits).
  // Falls back to GitHub raw if an object is not yet migrated to R2.
  if (relPath.startsWith('media/') && env.MEDIA_BUCKET) {
    const r2Obj = request.method === 'HEAD'
      ? await env.MEDIA_BUCKET.head(relPath)
      : await env.MEDIA_BUCKET.get(relPath);
    if (r2Obj) {
      const r2Headers = new Headers(corsHeaders());
      const ct = r2Obj.httpMetadata?.contentType || guessContentType(relPath);
      r2Headers.set('Content-Type', ct);
      if (typeof r2Obj.size === 'number') {
        r2Headers.set('Content-Length', String(r2Obj.size));
      }
      if (r2Obj.httpEtag) {
        r2Headers.set('ETag', r2Obj.httpEtag);
      }
      r2Headers.set('Cache-Control', 'private, max-age=300');
      r2Headers.set('X-Storage-Backend', 'r2');
      return new Response(request.method === 'HEAD' ? null : r2Obj.body, {
        status: 200,
        headers: r2Headers,
      });
    }
  }

  const owner = env.DATA_REPO_OWNER || '2270164571';
  const repo = env.DATA_REPO_NAME || 'etc46-exam-data';
  const branch = env.DATA_REPO_BRANCH || 'main';
  const rawUrl = `https://raw.githubusercontent.com/${owner}/${repo}/${branch}/${relPath}`;

  const upstream = await fetch(rawUrl, {
    method: request.method,
    headers: {
      'Authorization': `Bearer ${env.GITHUB_DATA_TOKEN}`,
      'User-Agent': 'etc46-exam-gateway',
    },
  });

  if (!upstream.ok) {
    if (upstream.status === 404) {
      return jsonResponse({ ok: false, error: `远端文件不存在：${relPath}` }, 404);
    }
    return jsonResponse({ ok: false, error: `上游数据仓库返回 HTTP ${upstream.status}` }, upstream.status);
  }

  const headers = new Headers(corsHeaders());
  const contentType = upstream.headers.get('Content-Type');
  const contentLength = upstream.headers.get('Content-Length');
  const etag = upstream.headers.get('ETag');
  if (contentType) headers.set('Content-Type', contentType);
  if (contentLength) headers.set('Content-Length', contentLength);
  if (etag) headers.set('ETag', etag);
  headers.set('Cache-Control', 'private, max-age=300');

  return new Response(upstream.body, { status: 200, headers });
}

async function githubPutFile(env, repoPath, bytesOrText, message) {
  const owner = env.INBOX_REPO_OWNER || '2270164571';
  const repo = env.INBOX_REPO_NAME || 'etc46-community-inbox';
  const branch = env.INBOX_REPO_BRANCH || 'main';
  const token = String(env.GITHUB_INBOX_TOKEN || '').trim();
  if (!token) {
    throw new Error('服务端未配置 GITHUB_INBOX_TOKEN');
  }

  let contentB64;
  if (typeof bytesOrText === 'string') {
    contentB64 = toB64(new TextEncoder().encode(bytesOrText));
  } else {
    contentB64 = toB64(bytesOrText);
  }

  const encodedPath = repoPath.split('/').map(encodeURIComponent).join('/');
  const apiUrl = `https://api.github.com/repos/${owner}/${repo}/contents/${encodedPath}`;
  const resp = await fetch(apiUrl, {
    method: 'PUT',
    headers: {
      'Authorization': `Bearer ${token}`,
      'Accept': 'application/vnd.github+json',
      'Content-Type': 'application/json',
      'User-Agent': 'etc46-exam-gateway',
    },
    body: JSON.stringify({
      message,
      content: contentB64,
      branch,
    }),
  });
  if (!resp.ok) {
    const errText = await resp.text().catch(() => '');
    throw new Error(`写入私有收件箱仓库失败（HTTP ${resp.status}）：${errText.slice(0, 160)}`);
  }
  return resp.json();
}

function toB64(bytes) {
  let bin = '';
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    bin += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(bin);
}

function base64ToBytes(b64) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) {
    bytes[i] = bin.charCodeAt(i);
  }
  return bytes;
}

function guessContentType(relPath) {
  const lower = String(relPath || '').toLowerCase();
  if (lower.endsWith('.pdf')) return 'application/pdf';
  if (lower.endsWith('.mp3')) return 'audio/mpeg';
  if (lower.endsWith('.wav')) return 'audio/wav';
  if (lower.endsWith('.m4a')) return 'audio/mp4';
  if (lower.endsWith('.png')) return 'image/png';
  if (lower.endsWith('.jpg') || lower.endsWith('.jpeg')) return 'image/jpeg';
  if (lower.endsWith('.webp')) return 'image/webp';
  if (lower.endsWith('.json')) return 'application/json; charset=utf-8';
  return 'application/octet-stream';
}

function sanitizeFilename(name) {
  return String(name || 'attachment.bin').replace(/[^A-Za-z0-9._-]/g, '_').slice(0, 80);
}

async function saveInboxFile(env, prefix, filename, b64Data) {
  if (!b64Data) return '';
  const safeName = sanitizeFilename(filename);
  const stamp = new Date().toISOString().replace(/[:.]/g, '-');
  const rand = toB64Url(crypto.getRandomValues(new Uint8Array(4)));
  const filePath = `files/${prefix}/${stamp}-${rand}-${safeName}`;
  await githubPutFile(env, filePath, base64ToBytes(b64Data), `inbox(file): ${filePath}`);
  return filePath;
}

async function insertInboxEvent(env, { category, itemId, action, clientId, login, payload, fileKey = '' }) {
  const now = Math.floor(Date.now() / 1000);
  const stamp = new Date().toISOString().replace(/[:.]/g, '-');
  const rand = toB64Url(crypto.getRandomValues(new Uint8Array(3)));
  const safeId = sanitizeFilename(itemId).slice(0, 48);
  const eventPath = `events/${category}/${stamp}-${safeId}-${action}-${rand}.json`;
  const doc = {
    category,
    item_id: itemId,
    action,
    client_id: clientId,
    github_login: login || '',
    file_path: fileKey,
    created_at: now,
    payload,
  };
  await githubPutFile(
    env,
    eventPath,
    JSON.stringify(doc, null, 2),
    `inbox(${category}): ${action} ${itemId}`
  );
  return eventPath;
}

async function handleInboxPost(request, path, env) {
  const authRes = await verifyRequestAuth(request, env);
  if (!authRes.ok) {
    return jsonResponse({ ok: false, error: authRes.error }, authRes.status);
  }
  if (!env.GITHUB_INBOX_TOKEN) {
    return jsonResponse({ ok: false, error: '服务端尚未配置 GITHUB_INBOX_TOKEN（私有收件箱仓库令牌）。' }, 500);
  }

  let body;
  try {
    body = await request.json();
  } catch {
    return jsonResponse({ ok: false, error: '请求体必须为 JSON' }, 400);
  }
  if (!body || typeof body !== 'object') {
    return jsonResponse({ ok: false, error: '请求体不能为空' }, 400);
  }

  const clientId = (request.headers.get('X-Client-Id') || authRes.cid || '').trim();
  const login = authRes.login || '';
  const subPath = path.slice('/inbox'.length);

  if (subPath === '/feedback') {
    const clean = { ...body };
    const ssB64 = typeof clean.screenshot_b64 === 'string' ? clean.screenshot_b64 : '';
    const ssName = typeof clean.screenshot_name === 'string' ? clean.screenshot_name : 'screenshot.png';
    delete clean.screenshot_b64;
    const fileKey = ssB64 ? await saveInboxFile(env, 'feedback', ssName, ssB64) : '';
    const itemId = String(clean.id || `fb-${Date.now()}`);
    await insertInboxEvent(env, {
      category: 'feedback',
      itemId,
      action: 'create',
      clientId,
      login,
      payload: clean,
      fileKey,
    });
    return jsonResponse({ ok: true, id: itemId, file_key: fileKey }, 201);
  }

  const fbAction = subPath.match(/^\/feedback\/([^/]+)\/(upvote|withdraw)$/);
  if (fbAction) {
    const itemId = decodeURIComponent(fbAction[1]);
    const action = fbAction[2];
    await insertInboxEvent(env, { category: 'feedback', itemId, action, clientId, login, payload: body });
    return jsonResponse({ ok: true, id: itemId, action });
  }

  if (subPath === '/submissions') {
    const clean = { ...body };
    const fileB64 = typeof clean.file_b64 === 'string' ? clean.file_b64 : '';
    const filename = typeof clean.filename === 'string' ? clean.filename : 'submission.bin';
    delete clean.file_b64;
    const fileKey = fileB64 ? await saveInboxFile(env, 'submissions', filename, fileB64) : '';
    const itemId = String(clean.id || `sub-${Date.now()}`);
    await insertInboxEvent(env, {
      category: 'submission',
      itemId,
      action: 'create',
      clientId,
      login,
      payload: clean,
      fileKey,
    });
    return jsonResponse({ ok: true, id: itemId, file_key: fileKey }, 201);
  }

  const subWithdraw = subPath.match(/^\/submissions\/([^/]+)\/withdraw$/);
  if (subWithdraw) {
    const itemId = decodeURIComponent(subWithdraw[1]);
    await insertInboxEvent(env, { category: 'submission', itemId, action: 'withdraw', clientId, login, payload: body });
    return jsonResponse({ ok: true, id: itemId, action: 'withdraw' });
  }

  if (subPath === '/patches') {
    const itemId = String(body.patch_id || body.id || `patch-${Date.now()}`);
    await insertInboxEvent(env, { category: 'patch', itemId, action: 'create', clientId, login, payload: body });
    return jsonResponse({ ok: true, patch_id: itemId }, 201);
  }

  const patchWithdraw = subPath.match(/^\/patches\/([^/]+)\/withdraw$/);
  if (patchWithdraw) {
    const itemId = decodeURIComponent(patchWithdraw[1]);
    await insertInboxEvent(env, { category: 'patch', itemId, action: 'withdraw', clientId, login, payload: body });
    return jsonResponse({ ok: true, patch_id: itemId, action: 'withdraw' });
  }

  if (subPath === '/analytics/heartbeat') {
    const kv = env.ONLINE_KV || env.ADMIN_KEYS;
    const cid = String(body.client_id || clientId || '').trim();
    if (!cid) {
      return jsonResponse({ ok: false, error: '缺少 client_id' }, 400);
    }
    const appVersion = String(body.app_version || body?.meta?.app_version || '').trim().slice(0, 40);
    if (kv) {
      await recordOnlineHeartbeat(kv, env, { clientId: cid, login, appVersion });
      return jsonResponse({ ok: true, storage: 'kv', client_id: cid });
    }
    const itemId = `ana-${Date.now()}`;
    await insertInboxEvent(env, {
      category: 'analytics',
      itemId,
      action: 'batch',
      clientId: cid,
      login,
      payload: {
        events: [
          {
            id: `evt-${Date.now()}`,
            type: 'heartbeat',
            client_id: cid,
            timestamp: new Date().toISOString().replace(/\.\d{3}Z$/, 'Z'),
            meta: appVersion ? { app_version: appVersion } : undefined,
          },
        ],
      },
    });
    return jsonResponse({ ok: true, storage: 'github', client_id: cid });
  }

  if (subPath === '/analytics/events/batch') {
    const events = Array.isArray(body.events) ? body.events : [];
    const kv = env.ONLINE_KV || env.ADMIN_KEYS;
    if (kv) {
      const heartbeats = [];
      const otherEvents = [];
      for (const ev of events) {
        if (ev && typeof ev === 'object' && ev.type === 'heartbeat') {
          heartbeats.push(ev);
        } else if (ev && typeof ev === 'object') {
          otherEvents.push(ev);
        }
      }
      const seenHbClients = new Map();
      for (const hb of heartbeats) {
        const cid = String(hb.client_id || clientId || '').trim();
        if (!cid) continue;
        const ver = String(hb?.meta?.app_version || '').trim().slice(0, 40);
        seenHbClients.set(cid, ver);
      }
      for (const [cid, appVersion] of seenHbClients.entries()) {
        await recordOnlineHeartbeat(kv, env, { clientId: cid, login, appVersion });
      }
      if (otherEvents.length > 0) {
        const itemId = `ana-${Date.now()}`;
        await insertInboxEvent(env, {
          category: 'analytics',
          itemId,
          action: 'batch',
          clientId,
          login,
          payload: { events: otherEvents },
        });
      }
      return jsonResponse({
        ok: true,
        count: events.length,
        heartbeats_kv: seenHbClients.size,
        persisted_events: otherEvents.length,
      });
    }
    const itemId = `ana-${Date.now()}`;
    await insertInboxEvent(env, {
      category: 'analytics',
      itemId,
      action: 'batch',
      clientId,
      login,
      payload: { events },
    });
    return jsonResponse({ ok: true, count: events.length });
  }

  if (subPath === '/system-feedback/bugs' || subPath === '/system-feedback/suggestions') {
    const category = subPath.endsWith('/bugs') ? 'system_bug' : 'system_suggestion';
    const clean = { ...body };
    const atts = Array.isArray(clean.attachments_b64) ? clean.attachments_b64 : [];
    delete clean.attachments_b64;
    const fileKeys = [];
    for (const item of atts.slice(0, 5)) {
      if (item && typeof item.data_b64 === 'string') {
        const fk = await saveInboxFile(env, category, item.filename || 'attachment.bin', item.data_b64);
        if (fk) fileKeys.push(fk);
      }
    }
    const itemId = String(clean.id || `${category}-${Date.now()}`);
    await insertInboxEvent(env, {
      category,
      itemId,
      action: 'create',
      clientId,
      login,
      payload: clean,
      fileKey: fileKeys.join(','),
    });
    return jsonResponse({ ok: true, id: itemId, file_keys: fileKeys }, 201);
  }

  return jsonResponse({ ok: false, error: `未知的上行接口路径：${subPath}` }, 404);
}

async function handleAdminInbox(request, url, path, env) {
  const adminSecret = String(env.ADMIN_API_SECRET || '').trim();
  if (!adminSecret) {
    return jsonResponse({ ok: false, error: '服务端未配置 ADMIN_API_SECRET' }, 500);
  }
  const supplied = (request.headers.get('X-Admin-Secret') || '').trim();
  if (!constantTimeEqual(supplied, adminSecret)) {
    return jsonResponse({ ok: false, error: '管理员口令错误（X-Admin-Secret）' }, 401);
  }
  const token = String(env.GITHUB_INBOX_TOKEN || '').trim();
  if (!token) {
    return jsonResponse({ ok: false, error: '服务端未配置 GITHUB_INBOX_TOKEN' }, 500);
  }

  const owner = env.INBOX_REPO_OWNER || '2270164571';
  const repo = env.INBOX_REPO_NAME || 'etc46-community-inbox';
  const branch = env.INBOX_REPO_BRANCH || 'main';
  const ghHeaders = {
    'Authorization': `Bearer ${token}`,
    'Accept': 'application/vnd.github+json',
    'User-Agent': 'etc46-exam-gateway',
  };

  if (path === '/admin/inbox' && request.method === 'GET') {
    const category = (url.searchParams.get('category') || '').trim();
    const treeResp = await fetch(
      `https://api.github.com/repos/${owner}/${repo}/git/trees/${branch}?recursive=1`,
      { headers: ghHeaders }
    );
    if (!treeResp.ok) {
      return jsonResponse({ ok: false, error: `读取收件箱仓库目录失败（HTTP ${treeResp.status}）` }, treeResp.status);
    }
    const treeJson = await treeResp.json();
    const prefix = category ? `events/${category}/` : 'events/';
    const items = (treeJson.tree || [])
      .filter((t) => t.type === 'blob' && t.path.startsWith(prefix) && t.path.endsWith('.json'))
      .map((t) => ({ path: t.path, sha: t.sha, size: t.size }));
    return jsonResponse({ ok: true, items });
  }

  if (path.startsWith('/admin/inbox/files/') && request.method === 'GET') {
    const relPath = decodeURIComponent(path.slice('/admin/inbox/files/'.length)).replace(/^\/+/, '');
    if (!relPath || relPath.includes('..')) {
      return jsonResponse({ ok: false, error: '非法文件路径' }, 400);
    }
    const rawResp = await fetch(
      `https://raw.githubusercontent.com/${owner}/${repo}/${branch}/${relPath}`,
      { headers: { 'Authorization': `Bearer ${token}`, 'User-Agent': 'etc46-exam-gateway' } }
    );
    if (!rawResp.ok) {
      return jsonResponse({ ok: false, error: `读取收件箱文件失败（HTTP ${rawResp.status}）` }, rawResp.status);
    }
    return new Response(rawResp.body, {
      status: 200,
      headers: { 'Content-Type': rawResp.headers.get('Content-Type') || 'application/octet-stream' },
    });
  }

  return jsonResponse({ ok: false, error: 'Method Not Allowed' }, 405);
}

const ONLINE_KV_PREFIX = 'online:';

function getOnlineTtlSeconds(env) {
  const n = Number(env.ONLINE_TTL_SECONDS || 300);
  if (!Number.isFinite(n) || n < 60) return 300;
  return Math.min(3600, Math.floor(n));
}

async function recordOnlineHeartbeat(kv, env, { clientId, login = '', appVersion = '' }) {
  const ttl = getOnlineTtlSeconds(env);
  const nowSec = Math.floor(Date.now() / 1000);
  const nowIso = new Date(nowSec * 1000).toISOString().replace(/\.\d{3}Z$/, 'Z');
  const safeCid = String(clientId || '').trim().slice(0, 128);
  if (!safeCid) return;
  const meta = {
    cid: safeCid,
    ver: String(appVersion || '').slice(0, 40),
    login: String(login || '').slice(0, 64),
    ts: nowSec,
    last_seen: nowIso,
  };
  await kv.put(`${ONLINE_KV_PREFIX}${safeCid}`, JSON.stringify(meta), {
    expirationTtl: ttl,
    metadata: meta,
  });
}

async function handleAdminOnline(request, url, env) {
  const adminSecret = String(env.ADMIN_API_SECRET || '').trim();
  if (!adminSecret) {
    return jsonResponse({ ok: false, error: '服务端未配置 ADMIN_API_SECRET' }, 500);
  }
  const supplied = (request.headers.get('X-Admin-Secret') || '').trim();
  if (!constantTimeEqual(supplied, adminSecret)) {
    return jsonResponse({ ok: false, error: '管理员口令错误（X-Admin-Secret）' }, 401);
  }
  const kv = env.ONLINE_KV || env.ADMIN_KEYS;
  if (!kv) {
    return jsonResponse({ ok: false, error: '服务端未绑定 ONLINE_KV 或 ADMIN_KEYS KV 命名空间' }, 500);
  }

  const windowSec = Number(url.searchParams.get('window_seconds') || 0);
  const nowSec = Math.floor(Date.now() / 1000);
  const cutoffSec = Number.isFinite(windowSec) && windowSec > 0 ? nowSec - Math.floor(windowSec) : 0;

  const clients = [];
  let cursor = undefined;
  for (let page = 0; page < 20; page++) {
    const listRes = await kv.list({ prefix: ONLINE_KV_PREFIX, cursor });
    for (const entry of listRes.keys || []) {
      const meta = entry.metadata && typeof entry.metadata === 'object' ? entry.metadata : null;
      const cid = (meta && meta.cid) || entry.name.slice(ONLINE_KV_PREFIX.length);
      const ts = meta && Number(meta.ts) ? Number(meta.ts) : nowSec;
      if (cutoffSec > 0 && ts < cutoffSec) continue;
      clients.push({
        client_id: cid,
        app_version: (meta && meta.ver) || '',
        login: (meta && meta.login) || '',
        last_seen: (meta && meta.last_seen) || new Date(ts * 1000).toISOString().replace(/\.\d{3}Z$/, 'Z'),
      });
    }
    if (listRes.list_complete || !listRes.cursor) break;
    cursor = listRes.cursor;
  }

  return jsonResponse({
    ok: true,
    count: clients.length,
    ttl_seconds: getOnlineTtlSeconds(env),
    clients,
  });
}


/**
 * Authenticated proxy for software updates from GitHub Releases.
 * - GET /app/manifest.json
 * - GET /app/releases/<tag>/<filename>
 */
async function handleAppUpdateProxy(request, path, env) {
  const authRes = await verifyRequestAuth(request, env);
  if (!authRes.ok) {
    return jsonResponse({ ok: false, error: authRes.error }, authRes.status);
  }

  const owner = String(env.APP_REPO_OWNER || env.STAR_REPO_OWNER || '2270164571').trim();
  const repo = String(env.APP_REPO_NAME || env.STAR_REPO_NAME || 'etc4-load-system').trim();

  let upstreamUrl = '';
  let cacheTtl = 300;
  let isManifest = false;

  if (path === '/app/manifest.json') {
    upstreamUrl = `https://github.com/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/releases/latest/download/app_manifest.json`;
    cacheTtl = 300;
    isManifest = true;
  } else {
    const rest = path.slice('/app/releases/'.length);
    const parts = rest.split('/').filter(Boolean);
    if (parts.length !== 2) {
      return jsonResponse({ ok: false, error: '无效的发布文件路径，应为 /app/releases/<tag>/<filename>' }, 400);
    }
    const [tag, filename] = parts;
    const safeSeg = /^[A-Za-z0-9._-]+$/;
    if (!safeSeg.test(tag) || !safeSeg.test(filename) || filename.includes('..') || tag.includes('..')) {
      return jsonResponse({ ok: false, error: '发布路径包含非法字符' }, 400);
    }
    upstreamUrl = `https://github.com/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/releases/download/${encodeURIComponent(tag)}/${encodeURIComponent(filename)}`;
    cacheTtl = 86400;
  }

  const upstreamHeaders = {
    'User-Agent': 'etc46-exam-gateway/1.0',
    Accept: isManifest ? 'application/json' : 'application/octet-stream',
  };
  const rangeHeader = request.headers.get('Range');
  if (rangeHeader && !isManifest) {
    upstreamHeaders.Range = rangeHeader;
  }

  const upstream = await fetch(upstreamUrl, {
    method: request.method === 'HEAD' ? 'HEAD' : 'GET',
    headers: upstreamHeaders,
    redirect: 'follow',
    cf: { cacheEverything: true, cacheTtl },
  });

  if (!upstream.ok) {
    if (upstream.status === 404) {
      return jsonResponse(
        {
          ok: false,
          error: isManifest ? '远端尚未发布 app_manifest.json' : '请求的软件发布文件不存在',
        },
        404
      );
    }
    return jsonResponse(
      { ok: false, error: `拉取 GitHub Release 失败（HTTP ${upstream.status}）` },
      upstream.status >= 500 ? 502 : upstream.status
    );
  }

  const outHeaders = new Headers(corsHeaders());
  const passThrough = [
    'content-type',
    'content-length',
    'content-disposition',
    'content-range',
    'accept-ranges',
    'etag',
    'last-modified',
  ];
  for (const key of passThrough) {
    const val = upstream.headers.get(key);
    if (val) outHeaders.set(key, val);
  }
  if (isManifest) {
    outHeaders.set('Content-Type', 'application/json; charset=utf-8');
    outHeaders.set('Cache-Control', 'public, max-age=180');
  } else {
    outHeaders.set('Cache-Control', 'public, max-age=86400');
  }

  return new Response(request.method === 'HEAD' ? null : upstream.body, {
    status: upstream.status,
    headers: outHeaders,
  });
}
