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
  if (payload.v !== 1 || !payload.uid || !payload.cid || !payload.exp) {
    return { ok: false, status: 401, error: '访问密钥载荷不完整。' };
  }
  if (payload.cid !== clientId) {
    return { ok: false, status: 403, error: '该密钥绑定的是其他设备，请在当前设备重新验证 GitHub 点赞状态获取专属密钥。' };
  }
  if (now >= Number(payload.exp)) {
    return { ok: false, status: 401, error: '访问密钥已过期（有效期 30 天），请重新验证 GitHub 点赞状态续签。' };
  }
  const daysLeft = Math.max(0, Math.ceil((Number(payload.exp) - now) / 86400));
  return {
    ok: true,
    key_type: 'star',
    permanent: false,
    uid: payload.uid,
    login: payload.login,
    cid: payload.cid,
    iat: payload.iat,
    exp: payload.exp,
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

  const ttlDays = Math.max(1, Number(env.TOKEN_TTL_DAYS || DEFAULT_TTL_DAYS));
  const iat = Math.floor(Date.now() / 1000);
  const exp = iat + ttlDays * 86400;
  const accessKey = await encryptPayload(
    {
      v: 1,
      uid: ghUser.id,
      login: ghUser.login,
      cid: state.cid,
      iat,
      exp,
    },
    env
  );

  if (state.redirect && isAllowedLocalRedirect(state.redirect)) {
    const target = new URL(state.redirect);
    target.searchParams.set('key', accessKey);
    target.searchParams.set('login', ghUser.login);
    target.searchParams.set('expires_at', String(exp));
    return Response.redirect(target.toString(), 302);
  }

  return htmlResponse(
    '验证成功，已签发 30 天访问密钥',
    `<p>你好 <strong>${escapeHtml(ghUser.login)}</strong>，已确认你为项目点亮 Star！</p>
     <p>请复制下方专属访问密钥并粘贴到工作台「设置 → 同步通道与匿名统计」中（有效期 ${ttlDays} 天，绑定当前设备）：</p>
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
    const kid = `adm-${toB64Url(crypto.getRandomValues(new Uint8Array(6)))}`;
    const now = Math.floor(Date.now() / 1000);
    const record = {
      kid,
      label,
      enabled,
      permanent: true,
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
