"""EL gateway transport and memory-only login sessions."""
from dataclasses import dataclass, field
import json
from threading import RLock
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4


class ElError(ValueError):
    def __init__(self, message, code=None, status=None, uncertain=False):
        super().__init__(message)
        self.code, self.status, self.uncertain = code, status, uncertain


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def normalize_base(value):
    try:
        parsed = urlsplit(value.strip())
        if (parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.query or parsed.fragment):
            raise ValueError()
        parsed.port
        return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip('/'), '', ''))
    except ValueError:
        raise ElError('请输入有效的 EL 网关地址，例如 http://localhost:9090；地址不能包含账号、查询参数或片段') from None


def post_json(base, path, body, token=None):
    headers = {'Content-Type': 'application/json', 'Accept': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    request = Request(base + path, data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
                      headers=headers, method='POST')
    try:
        with build_opener(NoRedirect()).open(request, timeout=240) as response:
            status, raw = response.status, response.read()
    except HTTPError as error:
        status, raw = error.code, error.read()
    except (URLError, OSError, TimeoutError):
        raise ElError('连接 EL 失败或请求超时，请检查网关地址后重试；本批结果可能尚未确认',
                      code='EL_CONNECTION', uncertain=True) from None
    try:
        value = json.loads(raw.decode('utf-8-sig'))
    except (ValueError, UnicodeError):
        raise ElError(f'EL 返回了无法识别的响应（HTTP {status}），请检查网关地址',
                      code='EL_RESPONSE', status=status, uncertain=200 <= status < 300 or status >= 500) from None
    if not isinstance(value, dict) or not 200 <= status < 300 or value.get('success') is not True:
        message = value.get('message') if isinstance(value, dict) else None
        code = value.get('errorCode') if isinstance(value, dict) else None
        raise ElError(str(message or f'EL 请求失败（HTTP {status}）'), code=code, status=status,
                      uncertain=status >= 500 or 200 <= status < 300)
    if not isinstance(value.get('data'), dict):
        raise ElError('EL 响应缺少有效的 data，请检查服务版本', code='EL_RESPONSE', uncertain=True)
    return value['data']


@dataclass
class Session:
    id: str
    base: str
    user: dict
    access_token: str
    refresh_token: str
    expires_at: float
    lock: RLock = field(default_factory=RLock)

    def public(self):
        return {'session_id': self.id, 'base_url': self.base, 'user': self.user,
                'expires_at': self.expires_at,
                'destination': '全局文库' if 'SUPER_ADMIN' in self.user['roles'] else '个人文章'}

    def target(self):
        return {'base_url': self.base, 'user_id': self.user['id'], 'tenant_id': self.user.get('tenantId'),
                'account': self.user.get('account') or self.user.get('username') or self.user['id']}


class ElSessions:
    def __init__(self):
        self.lock = RLock()
        self.sessions = {}

    def _tokens(self, value):
        try:
            access, refresh = value['accessToken'], value['refreshToken']
            expiry = float(value['expiresIn'])
            if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh or expiry <= 0:
                raise ValueError()
            return access, refresh, time.time() + expiry
        except (KeyError, ValueError, TypeError):
            raise ElError('EL 登录响应中的令牌或有效期无效，请检查服务版本') from None

    def login(self, base_url, identifier, password):
        base = normalize_base(base_url)
        value = post_json(base, '/api/users/login', {'loginIdentifier': identifier, 'password': password})
        user = value.get('user') or {}
        roles = user.get('roles')
        if not isinstance(roles, list) or not all(isinstance(r, str) for r in roles):
            raise ElError('EL 登录响应缺少有效角色信息')
        if 'SUPER_ADMIN' not in roles and set(roles) != {'USER'}:
            raise ElError('该 EL 账号没有文章上传资格；需超级管理员或仅具有 USER 角色的账号',
                          code='AUTHZ_2001', status=403)
        if not isinstance(user.get('id'), str) or not user['id']:
            raise ElError('EL 用户 ID 必须是非空字符串，请检查服务版本')
        public_user = {k: user.get(k) for k in ('id', 'account', 'username', 'tenantId', 'roles')}
        access, refresh, expiry = self._tokens(value)
        session = Session(uuid4().hex, base, public_user, access, refresh, expiry)
        with self.lock:
            self.sessions = {k: v for k, v in self.sessions.items() if v.expires_at > time.time()}
            self.sessions[session.id] = session
        return session.public()

    def get(self, session_id):
        with self.lock:
            session = self.sessions.get(session_id)
        if session is None:
            raise ElError('EL 登录状态已失效，请重新登录后继续', code='EL_LOGIN_REQUIRED', status=401)
        return session

    def ensure(self, session):
        # Callers hold the per-session lock through refresh AND submission.
        remaining = session.expires_at - time.time()
        if remaining <= 0:
            raise ElError('EL 登录已到期，请重新登录后继续', code='EL_LOGIN_REQUIRED', status=401)
        if remaining <= 300:
            try:
                value = post_json(session.base, '/api/users/refresh', {'refreshToken': session.refresh_token}, session.access_token)
                session.access_token, session.refresh_token, session.expires_at = self._tokens(value)
            except ElError:
                raise ElError('EL 令牌刷新失败，请重新登录后继续', code='EL_LOGIN_REQUIRED', status=401) from None

    def batch(self, session_id, items):
        session = self.get(session_id)
        with session.lock:
            self.ensure(session)
            return post_json(session.base, '/api/articles/import/batch',
                             {'analyzeMetadata': False, 'items': items}, session.access_token)

    def logout(self, session_id):
        with self.lock:
            session = self.sessions.pop(session_id, None)
        if session:
            with session.lock:
                try:
                    post_json(session.base, '/api/users/logout', {'refreshToken': session.refresh_token}, session.access_token)
                except ElError:
                    pass
        return {'logged_out': True}

    def clear(self):
        with self.lock:
            self.sessions.clear()
