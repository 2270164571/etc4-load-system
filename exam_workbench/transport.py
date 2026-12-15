"""Pluggable SyncTransport adapters (local_dir / local_http / remote_http) & client identity config."""
from __future__ import annotations

import hashlib
import http.client
import io
import json
import mimetypes
import queue
import shutil
import time
import zlib
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import ProxyHandler, Request, build_opener, getproxies, proxy_bypass
from uuid import uuid4

from .config import (
    DEFAULT_UPSTREAM_INBOX_REL,
    DEFAULT_UPSTREAM_RELEASES_REL,
    ROOT,
    read_json,
    write_bytes_atomic,
    write_json,
)
from .core.config_store import SyncConfigStore, WorkbenchConfigStore
from .core.http_multipart import build_multipart_body
from .core.paths import resolve_portable_path


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _safe_rel(rel_path: str) -> str:
    cleaned = str(rel_path or '').replace('\\', '/').lstrip('/')
    if not cleaned or '..' in cleaned.split('/'):
        raise ValueError(f'非法的相对路径：{rel_path}')
    return cleaned


def _http_opener(bypass_proxy_for_local: bool = True):
    if bypass_proxy_for_local:
        return build_opener(ProxyHandler({}))
    return build_opener()


_DEFAULT_HTTP_OPENER_FN = _http_opener


class _KeepAlivePool:
    """Thread-safe HTTP/1.1 Keep-Alive connection pool using Python stdlib http.client."""

    def __init__(self, max_per_origin: int = 16) -> None:
        self._max_per_origin = max_per_origin
        self._pools: dict[tuple[str, str, int, str], queue.LifoQueue] = {}
        self._lock = Lock()

    def _bucket(self, key: tuple[str, str, int, str]) -> queue.LifoQueue:
        with self._lock:
            q = self._pools.get(key)
            if q is None:
                q = queue.LifoQueue(maxsize=self._max_per_origin)
                self._pools[key] = q
            return q

    @staticmethod
    def _proxy_for_scheme(scheme: str, host: str) -> str:
        if proxy_bypass(host):
            return ''
        proxies = getproxies()
        raw = str(proxies.get(scheme) or proxies.get('all') or '').strip()
        if not raw:
            return ''
        if '://' not in raw:
            raw = f'http://{raw}'
        parsed = urlsplit(raw)
        if parsed.scheme not in ('http', 'https') or parsed.username or parsed.password:
            raise RuntimeError('unsupported_proxy')
        return raw

    @staticmethod
    def _make_connection(scheme: str, host: str, port: int, proxy_url: str, timeout: int) -> http.client.HTTPConnection:
        if proxy_url:
            p = urlsplit(proxy_url)
            p_port = p.port or (443 if p.scheme == 'https' else 80)
            if scheme == 'https':
                conn: http.client.HTTPConnection = http.client.HTTPSConnection(p.hostname, p_port, timeout=timeout)
                conn.set_tunnel(host, port)
                return conn
            return http.client.HTTPConnection(p.hostname, p_port, timeout=timeout)
        if scheme == 'https':
            return http.client.HTTPSConnection(host, port, timeout=timeout)
        return http.client.HTTPConnection(host, port, timeout=timeout)

    def _borrow(self, scheme: str, host: str, port: int, proxy_url: str, timeout: int):
        key = (scheme, host, port, proxy_url)
        q = self._bucket(key)
        try:
            conn = q.get_nowait()
            conn.timeout = timeout
            if conn.sock is not None:
                conn.sock.settimeout(timeout)
            return key, conn, True
        except queue.Empty:
            return key, self._make_connection(scheme, host, port, proxy_url, timeout), False

    def _release(self, key: tuple[str, str, int, str], conn: http.client.HTTPConnection, keep: bool) -> None:
        if not keep:
            try:
                conn.close()
            except Exception:
                pass
            return
        q = self._bucket(key)
        try:
            q.put_nowait(conn)
        except queue.Full:
            try:
                conn.close()
            except Exception:
                pass

    def get(
        self,
        url: str,
        headers: dict[str, str],
        *,
        timeout: int,
        dest_path: Path | None = None,
        expected_sha256: str | None = None,
    ) -> bytes | tuple[int, str]:
        current_url = url
        req_headers = {**headers, 'Connection': 'keep-alive', 'Accept-Encoding': 'gzip'}
        for _ in range(5):
            parts = urlsplit(current_url)
            scheme = parts.scheme.lower()
            if scheme not in ('http', 'https') or not parts.hostname:
                raise ValueError(f'不支持的 URL：{current_url}')
            host = parts.hostname
            port = parts.port or (443 if scheme == 'https' else 80)
            proxy_url = self._proxy_for_scheme(scheme, host)
            path = (parts.path or '/') + (f'?{parts.query}' if parts.query else '')
            target = current_url if (proxy_url and scheme == 'http') else path

            last_exc: Exception | None = None
            for attempt in range(2):
                key, conn, reused = self._borrow(scheme, host, port, proxy_url, timeout)
                keep = False
                try:
                    conn.request('GET', target, headers=req_headers)
                    resp = conn.getresponse()
                    status = resp.status
                    if status in (301, 302, 303, 307, 308):
                        loc = resp.getheader('Location')
                        resp.read()
                        keep = not resp.will_close
                        self._release(key, conn, keep)
                        if not loc:
                            raise HTTPError(current_url, status, resp.reason, resp.headers, None)
                        current_url = urljoin(current_url, loc)
                        break
                    if status >= 400:
                        err_body = resp.read()
                        keep = not resp.will_close
                        self._release(key, conn, keep)
                        raise HTTPError(current_url, status, resp.reason, resp.headers, io.BytesIO(err_body))

                    encoding = (resp.getheader('Content-Encoding') or '').lower().strip()
                    if dest_path is not None and encoding != 'gzip':
                        result = _stream_to_atomic_file(resp, dest_path, expected_sha256=expected_sha256)
                        keep = not resp.will_close
                        self._release(key, conn, keep)
                        return result

                    raw = resp.read()
                    keep = not resp.will_close
                    self._release(key, conn, keep)
                    if encoding == 'gzip':
                        raw = zlib.decompress(raw, 16 + zlib.MAX_WBITS)
                    if dest_path is not None:
                        return _stream_to_atomic_file(io.BytesIO(raw), dest_path, expected_sha256=expected_sha256)
                    return raw
                except HTTPError:
                    raise
                except (http.client.HTTPException, ConnectionError, TimeoutError, OSError) as exc:
                    self._release(key, conn, False)
                    last_exc = exc
                    if reused and attempt == 0:
                        continue
                    raise URLError(exc) from exc
            else:
                if last_exc is not None:
                    raise URLError(last_exc) from last_exc
        raise ValueError('远端请求重定向次数过多')


_REMOTE_KEEPALIVE_POOL = _KeepAlivePool()


def _stream_to_atomic_file(
    stream,
    dest_path: Path,
    expected_sha256: str | None = None,
    chunk_size: int = 1024 * 1024,
) -> tuple[int, str]:
    """Stream bytes to a temp file, verify optional SHA256, and atomically replace dest_path."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_suffix(dest_path.suffix + f'.{uuid4().hex[:8]}.tmp')
    hasher = hashlib.sha256()
    total = 0
    try:
        with tmp_path.open('wb') as out:
            while True:
                chunk = stream.read(chunk_size)
                if not chunk:
                    break
                out.write(chunk)
                hasher.update(chunk)
                total += len(chunk)
        digest = hasher.hexdigest()
        if expected_sha256 and digest != expected_sha256:
            raise ValueError(
                f'文件 SHA256 校验失败（{dest_path.name}）：期望 {expected_sha256[:12]}，实际 {digest[:12]}'
            )
        for attempt in range(20):
            try:
                tmp_path.replace(dest_path)
                return total, digest
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(0.1)
        return total, digest
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


# SyncConfigStore is imported from .core.config_store above.


class SyncTransport(ABC):
    """Abstract downstream (read release) + upstream (write inbox) transport."""

    mode: str = 'abstract'

    @abstractmethod
    def read_release_bytes(self, rel_path: str) -> bytes:
        raise NotImplementedError

    def download_release_file(
        self,
        rel_path: str,
        dest_path: Path,
        expected_sha256: str | None = None,
    ) -> tuple[int, str]:
        import io

        raw = self.read_release_bytes(rel_path)
        return _stream_to_atomic_file(io.BytesIO(raw), dest_path, expected_sha256=expected_sha256)

    def read_release_json(self, rel_path: str) -> dict[str, Any]:
        raw = self.read_release_bytes(rel_path)
        data = json.loads(raw.decode('utf-8'))
        if not isinstance(data, dict):
            raise ValueError(f'上游资源不是 JSON 对象：{rel_path}')
        return data

    def read_release_json_optional(self, rel_path: str) -> dict[str, Any] | None:
        try:
            return self.read_release_json(rel_path)
        except FileNotFoundError:
            return None

    @abstractmethod
    def push_feedback(self, record: dict[str, Any], screenshot_bytes: bytes | None = None, screenshot_name: str | None = None) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def push_feedback_upvote(self, ticket_id: str, client_id: str) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def withdraw_feedback(self, ticket_id: str, client_id: str) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def push_submission(self, record: dict[str, Any], file_bytes: bytes, filename: str) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def withdraw_submission(self, submission_id: str, client_id: str) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def push_patch(self, record: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def withdraw_patch(self, patch_id: str, client_id: str) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def push_analytics_events(self, events: list[dict[str, Any]]) -> int:
        raise NotImplementedError

    @abstractmethod
    def push_system_bug(
        self,
        record: dict[str, Any],
        attachments: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def push_system_suggestion(
        self,
        record: dict[str, Any],
        attachments: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def test_connection(self) -> dict[str, Any]:
        raise NotImplementedError


class LocalDirTransport(SyncTransport):
    """Stage-1 local closed-loop adapter: reads releases/current and appends to remote_inbox/."""

    mode = 'local_dir'

    def __init__(self, releases_dir: Path, inbox_dir: Path, *, project_root: Path = ROOT) -> None:
        self.project_root = project_root
        self.releases_dir = resolve_portable_path(releases_dir, base=project_root)
        self.inbox_dir = resolve_portable_path(inbox_dir, base=project_root)

    @staticmethod
    def _resolve_path(p: Path | str) -> Path:
        return resolve_portable_path(p, base=ROOT)

    def _ensure_inbox_dirs(self) -> None:
        for sub in ('feedback', 'system_bugs', 'system_suggestions', 'submissions', 'patches', 'media', 'analytics'):
            (self.inbox_dir / sub).mkdir(parents=True, exist_ok=True)

    def read_release_bytes(self, rel_path: str) -> bytes:
        rel = _safe_rel(rel_path)
        target = (self.releases_dir / rel).resolve()
        if not target.is_relative_to(self.releases_dir) or not target.is_file():
            raise FileNotFoundError(f'上游发布文件不存在：{rel}')
        return target.read_bytes()

    def download_release_file(
        self,
        rel_path: str,
        dest_path: Path,
        expected_sha256: str | None = None,
    ) -> tuple[int, str]:
        rel = _safe_rel(rel_path)
        target = (self.releases_dir / rel).resolve()
        if not target.is_relative_to(self.releases_dir) or not target.is_file():
            raise FileNotFoundError(f'上游发布文件不存在：{rel}')
        with target.open('rb') as src:
            return _stream_to_atomic_file(src, dest_path, expected_sha256=expected_sha256)

    def push_feedback(
        self,
        record: dict[str, Any],
        screenshot_bytes: bytes | None = None,
        screenshot_name: str | None = None,
    ) -> dict[str, Any]:
        self._ensure_inbox_dirs()
        out = json.loads(json.dumps(record, ensure_ascii=False))
        if screenshot_bytes and screenshot_name:
            safe_name = f"{out['id']}-{Path(screenshot_name).name}"
            media_target = self.inbox_dir / 'media' / safe_name
            write_bytes_atomic(media_target, screenshot_bytes)
            details = out.setdefault('details', {})
            details['screenshot'] = {
                'rel_path': f'media/{safe_name}',
                'original_filename': Path(screenshot_name).name,
                'size': len(screenshot_bytes),
            }
        write_json(self.inbox_dir / 'feedback' / f"{out['id']}.json", out)
        return {'delivered': True, 'channel': 'local_dir', 'id': out['id']}

    def _push_system_record_local(
        self,
        subdir: str,
        record: dict[str, Any],
        attachments: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        self._ensure_inbox_dirs()
        out = json.loads(json.dumps(record, ensure_ascii=False))
        saved_atts: list[dict[str, Any]] = []
        for idx, (fname, fbytes) in enumerate(attachments or []):
            safe_name = f"{out['id']}-{idx}-{Path(fname).name}"
            media_target = self.inbox_dir / 'media' / safe_name
            write_bytes_atomic(media_target, fbytes)
            saved_atts.append({
                'rel_path': f'media/{safe_name}',
                'original_filename': Path(fname).name,
                'size': len(fbytes),
            })
        out['attachments'] = saved_atts
        write_json(self.inbox_dir / subdir / f"{out['id']}.json", out)
        return {'delivered': True, 'channel': 'local_dir', 'id': out['id']}

    def push_system_bug(
        self,
        record: dict[str, Any],
        attachments: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        return self._push_system_record_local('system_bugs', record, attachments)

    def push_system_suggestion(
        self,
        record: dict[str, Any],
        attachments: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        return self._push_system_record_local('system_suggestions', record, attachments)

    def push_feedback_upvote(self, ticket_id: str, client_id: str) -> dict[str, Any]:
        self._ensure_inbox_dirs()
        upvote_file = self.inbox_dir / 'analytics' / 'feedback_upvotes.jsonl'
        entry = {
            'id': f'upv-{uuid4().hex[:10]}',
            'ticket_id': ticket_id,
            'client_id': client_id,
            'timestamp': _utc_now(),
        }
        with upvote_file.open('a', encoding='utf-8') as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + '\n')
        return {'delivered': True, 'channel': 'local_dir', 'ticket_id': ticket_id}

    def withdraw_feedback(self, ticket_id: str, client_id: str) -> dict[str, Any]:
        self._ensure_inbox_dirs()
        pending_file = self.inbox_dir / 'feedback' / f'{Path(ticket_id).name}.json'
        if pending_file.is_file():
            pending_file.unlink(missing_ok=True)
        w_file = self.inbox_dir / 'analytics' / 'feedback_withdrawals.jsonl'
        entry = {
            'ticket_id': ticket_id,
            'client_id': client_id,
            'timestamp': _utc_now(),
        }
        with w_file.open('a', encoding='utf-8') as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + '\n')
        return {'delivered': True, 'channel': 'local_dir', 'ticket_id': ticket_id, 'withdrawn': True}

    def push_submission(self, record: dict[str, Any], file_bytes: bytes, filename: str) -> dict[str, Any]:
        self._ensure_inbox_dirs()
        out = json.loads(json.dumps(record, ensure_ascii=False))
        safe_name = f"{out['id']}-{Path(filename).name}"
        media_target = self.inbox_dir / 'media' / safe_name
        write_bytes_atomic(media_target, file_bytes)
        file_meta = out.setdefault('file', {})
        file_meta['rel_path'] = f'media/{safe_name}'
        file_meta['original_filename'] = Path(filename).name
        file_meta['size'] = len(file_bytes)
        write_json(self.inbox_dir / 'submissions' / f"{out['id']}.json", out)
        return {'delivered': True, 'channel': 'local_dir', 'id': out['id']}

    def withdraw_submission(self, submission_id: str, client_id: str) -> dict[str, Any]:
        self._ensure_inbox_dirs()
        pending_file = self.inbox_dir / 'submissions' / f'{Path(submission_id).name}.json'
        if pending_file.is_file():
            pending_file.unlink(missing_ok=True)
        sw_file = self.inbox_dir / 'analytics' / 'submission_withdrawals.jsonl'
        entry = {
            'submission_id': submission_id,
            'client_id': client_id,
            'timestamp': _utc_now(),
        }
        with sw_file.open('a', encoding='utf-8') as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + '\n')
        return {'delivered': True, 'channel': 'local_dir', 'submission_id': submission_id, 'withdrawn': True}

    def _update_local_release_patches(self, *, upsert: dict[str, Any] | None = None, remove_id: str | None = None) -> None:
        cp_path = self.releases_dir / 'community_patches.json'
        if cp_path.is_file():
            try:
                doc = read_json(cp_path)
                if not isinstance(doc, dict):
                    doc = {'updated_at': _utc_now(), 'count': 0, 'items': []}
            except Exception:
                doc = {'updated_at': _utc_now(), 'count': 0, 'items': []}
        else:
            doc = {'updated_at': _utc_now(), 'count': 0, 'items': []}

        items = [it for it in (doc.get('items') or []) if isinstance(it, dict)]
        if remove_id:
            items = [it for it in items if str(it.get('patch_id') or it.get('id') or '') != remove_id]
        if upsert is not None:
            pid = str(upsert.get('patch_id') or upsert.get('id') or '')
            items = [it for it in items if str(it.get('patch_id') or it.get('id') or '') != pid]
            items.insert(0, upsert)
        doc['items'] = items
        doc['count'] = len(items)
        doc['updated_at'] = _utc_now()
        write_json(cp_path, doc)

    def push_patch(self, record: dict[str, Any]) -> dict[str, Any]:
        self._ensure_inbox_dirs()
        out = json.loads(json.dumps(record, ensure_ascii=False))
        pid = str(out.get('patch_id') or out.get('id') or '')
        if not pid:
            raise ValueError('补丁编号不能为空')
        write_json(self.inbox_dir / 'patches' / f'{Path(pid).name}.json', out)
        p_kind = str(out.get('patch_kind') or 'exam_patch')
        selected_parts = list(out.get('selected_parts') or [])
        base_rev_int = int(out.get('base_revision') or 0)
        base_ver = str(out.get('base_version') or '').strip() or f'v{base_rev_int}'
        release_item = {
            'patch_id': pid,
            'patch_kind': p_kind,
            'submission_id': out.get('submission_id'),
            'exam_id': out.get('exam_id'),
            'exam_title': out.get('exam_title') or out.get('exam_id'),
            'badge': '免审 · 答案补丁' if p_kind == 'answer_patch' else '免审 · 社区补丁',
            'base_revision': base_rev_int,
            'base_version': base_ver,
            'fingerprint': out.get('fingerprint') or '',
            'status': 'available',
            'status_label': f'适配最新 {base_ver} 可用',
            'adoption_count': 0,
            'changed_parts': selected_parts,
            'changed_answer_units': list((out.get('patch_answers') or {}).keys()) if p_kind == 'answer_patch' else [],
            'summary_items': [],
            'summary_text': out.get('note') or '',
            'note': out.get('note') or '',
            'client_id': out.get('client_id') or '',
            'created_at': _utc_now(),
            'updated_at': _utc_now(),
        }
        if p_kind == 'answer_patch':
            release_item['base_answers'] = out.get('base_answers') or {}
            release_item['patch_answers'] = out.get('patch_answers') or {}
        else:
            release_item['base_snapshot'] = out.get('base_snapshot') or {}
            release_item['patch_data'] = out.get('patch_data') or {}
        self._update_local_release_patches(upsert=release_item)
        return {'delivered': True, 'channel': 'local_dir', 'patch_id': pid}

    def withdraw_patch(self, patch_id: str, client_id: str) -> dict[str, Any]:
        self._ensure_inbox_dirs()
        pending_file = self.inbox_dir / 'patches' / f'{Path(patch_id).name}.json'
        if pending_file.is_file():
            pending_file.unlink(missing_ok=True)
        pw_file = self.inbox_dir / 'analytics' / 'patch_withdrawals.jsonl'
        entry = {
            'patch_id': patch_id,
            'client_id': client_id,
            'timestamp': _utc_now(),
        }
        with pw_file.open('a', encoding='utf-8') as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + '\n')
        self._update_local_release_patches(remove_id=patch_id)
        return {'delivered': True, 'channel': 'local_dir', 'patch_id': patch_id, 'withdrawn': True}

    def push_analytics_events(self, events: list[dict[str, Any]]) -> int:
        if not events:
            return 0
        self._ensure_inbox_dirs()
        fp = self.inbox_dir / 'analytics' / 'events.jsonl'
        with fp.open('a', encoding='utf-8') as fh:
            for ev in events:
                fh.write(json.dumps(ev, ensure_ascii=False) + '\n')
        return len(events)

    def test_connection(self) -> dict[str, Any]:
        manifest_path = self.releases_dir / 'manifest.json'
        readable = manifest_path.is_file()
        release_id = None
        exam_count = 0
        if readable:
            try:
                manifest = read_json(manifest_path)
                release_id = manifest.get('release_id')
                exam_count = int(manifest.get('exam_count', len(manifest.get('exams') or [])))
            except Exception as exc:
                return {
                    'ok': False,
                    'mode': self.mode,
                    'readable': False,
                    'writable': False,
                    'upstream_release_id': None,
                    'upstream_exam_count': 0,
                    'message': f'上游 manifest.json 解析失败：{exc}',
                }
        writable = False
        try:
            self._ensure_inbox_dirs()
            probe = self.inbox_dir / '.probe'
            probe.write_text('ok', encoding='utf-8')
            probe.unlink(missing_ok=True)
            writable = True
        except Exception:
            writable = False

        ok = readable and writable
        if readable and writable:
            msg = f'本地闭环通道正常：发现上游大版本 {release_id or "（未命名）"}（{exam_count} 套试卷），收件箱可写。'
        elif not readable:
            msg = '未在上游发布目录找到 manifest.json（请先在管理端执行一次「安全打包发布」或检查目录路径）。'
        else:
            msg = '上游发布源可读，但收件箱目录不可写。'
        return {
            'ok': ok,
            'mode': self.mode,
            'readable': readable,
            'writable': writable,
            'upstream_release_id': release_id,
            'upstream_exam_count': exam_count,
            'message': msg,
        }


class LocalHttpTransport(SyncTransport):
    """Live local HTTP adapter talking directly to admin_platform (127.0.0.1:8766)."""

    mode = 'local_http'

    def __init__(self, admin_base_url: str, fallback_releases_dir: Path | None = None, timeout: int = 20) -> None:
        self.base_url = admin_base_url.rstrip('/')
        self.timeout = timeout
        self.fallback_dir = fallback_releases_dir

    def _request(self, method: str, path: str, body: bytes | None = None, content_type: str | None = None) -> bytes:
        url = self.base_url + path
        headers: dict[str, str] = {}
        if content_type:
            headers['Content-Type'] = content_type
        req = Request(url, data=body, headers=headers, method=method)
        try:
            with _http_opener(True).open(req, timeout=self.timeout) as resp:
                return resp.read()
        except HTTPError as exc:
            if exc.code == 404:
                raise FileNotFoundError(f'远端资源不存在：{path}') from None
            raise ValueError(f'管理端接口返回 HTTP {exc.code}：{path}') from None
        except (URLError, TimeoutError, OSError) as exc:
            raise ValueError(f'无法连接管理端服务（{self.base_url}）：{exc}') from None

    def read_release_bytes(self, rel_path: str) -> bytes:
        rel = _safe_rel(rel_path)
        if rel == 'manifest.json':
            try:
                return self._request('GET', '/api/release/files/manifest.json')
            except FileNotFoundError:
                raw = self._request('GET', '/api/release/manifest')
                parsed = json.loads(raw.decode('utf-8'))
                manifest = parsed.get('manifest') if isinstance(parsed, dict) and 'manifest' in parsed else parsed
                if not isinstance(manifest, dict):
                    raise FileNotFoundError('上游尚未发布 manifest.json') from None
                return json.dumps(manifest, ensure_ascii=False).encode('utf-8')
        if self.fallback_dir is not None:
            candidate = (self.fallback_dir / rel).resolve()
            if candidate.is_relative_to(self.fallback_dir.resolve()) and candidate.is_file():
                return candidate.read_bytes()
        return self._request('GET', f'/api/release/files/{rel}')

    def download_release_file(
        self,
        rel_path: str,
        dest_path: Path,
        expected_sha256: str | None = None,
    ) -> tuple[int, str]:
        rel = _safe_rel(rel_path)
        if self.fallback_dir is not None:
            candidate = (self.fallback_dir / rel).resolve()
            if candidate.is_relative_to(self.fallback_dir.resolve()) and candidate.is_file():
                with candidate.open('rb') as src:
                    return _stream_to_atomic_file(src, dest_path, expected_sha256=expected_sha256)
        url = self.base_url + f'/api/release/files/{rel}'
        req = Request(url, method='GET')
        try:
            with _http_opener(True).open(req, timeout=max(self.timeout, 120)) as resp:
                return _stream_to_atomic_file(resp, dest_path, expected_sha256=expected_sha256)
        except HTTPError as exc:
            if exc.code == 404:
                raise FileNotFoundError(f'远端资源不存在：{rel}') from None
            raise ValueError(f'管理端接口返回 HTTP {exc.code}：{rel}') from None
        except (URLError, TimeoutError, OSError) as exc:
            raise ValueError(f'无法连接管理端服务（{self.base_url}）：{exc}') from None

    def push_feedback(
        self,
        record: dict[str, Any],
        screenshot_bytes: bytes | None = None,
        screenshot_name: str | None = None,
    ) -> dict[str, Any]:
        payload = json.dumps(
            {
                'exam_id': record['exam_id'],
                'exam_title': record.get('exam_title') or '',
                'revision': record.get('revision', 0),
                'category': record['category'],
                'subtype_code': record.get('subtype_code') or '',
                'subtype': record.get('subtype') or '',
                'details': record.get('details') or {},
                'reporter': record.get('reporter') or 'anonymous',
                'client_id': record.get('client_id') or '',
            },
            ensure_ascii=False,
        ).encode('utf-8')
        raw = self._request('POST', '/api/feedback', body=payload, content_type='application/json')
        created = json.loads(raw.decode('utf-8'))
        ticket_id = created.get('id') or record['id']
        if screenshot_bytes and screenshot_name and ticket_id:
            mime = mimetypes.guess_type(screenshot_name)[0] or 'image/png'
            parts, ctype = build_multipart_body({}, [('file', screenshot_name, screenshot_bytes, mime)])
            self._request('POST', f'/api/feedback/{ticket_id}/screenshot', body=parts, content_type=ctype)
        return {'delivered': True, 'channel': 'local_http', 'id': ticket_id}

    def push_feedback_upvote(self, ticket_id: str, client_id: str) -> dict[str, Any]:
        return {'delivered': True, 'channel': 'local_http', 'ticket_id': ticket_id}

    def withdraw_feedback(self, ticket_id: str, client_id: str) -> dict[str, Any]:
        payload = json.dumps({'client_id': client_id}, ensure_ascii=False).encode('utf-8')
        try:
            self._request('POST', f'/api/feedback/{ticket_id}/withdraw', body=payload, content_type='application/json')
        except FileNotFoundError:
            pass
        return {'delivered': True, 'channel': 'local_http', 'ticket_id': ticket_id, 'withdrawn': True}

    def _upload_multipart_image(self, path: str, filename: str, content: bytes) -> None:
        mime = mimetypes.guess_type(filename)[0] or 'image/png'
        parts, ctype = build_multipart_body({}, [('file', filename, content, mime)])
        self._request('POST', path, body=parts, content_type=ctype)

    def push_system_bug(
        self,
        record: dict[str, Any],
        attachments: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        payload = json.dumps(record, ensure_ascii=False).encode('utf-8')
        raw = self._request('POST', '/api/system-feedback/bugs', body=payload, content_type='application/json')
        created = json.loads(raw.decode('utf-8'))
        bid = created.get('id') or record['id']
        for fname, fbytes in attachments or []:
            self._upload_multipart_image(f'/api/system-feedback/bugs/{bid}/attachments', fname, fbytes)
        return {'delivered': True, 'channel': 'local_http', 'id': bid}

    def push_system_suggestion(
        self,
        record: dict[str, Any],
        attachments: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        payload = json.dumps(record, ensure_ascii=False).encode('utf-8')
        raw = self._request('POST', '/api/system-feedback/suggestions', body=payload, content_type='application/json')
        created = json.loads(raw.decode('utf-8'))
        sid = created.get('id') or record['id']
        for fname, fbytes in attachments or []:
            self._upload_multipart_image(f'/api/system-feedback/suggestions/{sid}/attachments', fname, fbytes)
        return {'delivered': True, 'channel': 'local_http', 'id': sid}

    def push_submission(self, record: dict[str, Any], file_bytes: bytes, filename: str) -> dict[str, Any]:
        fields = {
            'submission_type': record['submission_type'],
            'scenario': record.get('scenario') or 'supplement',
            'exam_id': record.get('exam_id') or '',
            'level': record.get('level') or '',
            'year': str(record.get('year') or ''),
            'month': str(record.get('month') or ''),
            'set_number': str(record.get('set_number') or ''),
            'note': record.get('note') or '',
            'contributor': record.get('contributor') or 'anonymous',
            'base_revision': str(record.get('base_revision') or 0),
        }
        non_empty_fields = {k: v for k, v in fields.items() if v != ''}
        mime = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
        body, ctype = build_multipart_body(non_empty_fields, [('file', filename, file_bytes, mime)])
        raw = self._request('POST', '/api/submissions', body=body, content_type=ctype)
        created = json.loads(raw.decode('utf-8'))
        return {'delivered': True, 'channel': 'local_http', 'id': created.get('id') or record['id']}

    def withdraw_submission(self, submission_id: str, client_id: str) -> dict[str, Any]:
        payload = json.dumps({'client_id': client_id}, ensure_ascii=False).encode('utf-8')
        try:
            self._request('POST', f'/api/submissions/{submission_id}/withdraw', body=payload, content_type='application/json')
        except FileNotFoundError:
            pass
        return {'delivered': True, 'channel': 'local_http', 'submission_id': submission_id, 'withdrawn': True}

    def push_patch(self, record: dict[str, Any]) -> dict[str, Any]:
        payload = json.dumps(record, ensure_ascii=False).encode('utf-8')
        raw = self._request('POST', '/api/patches', body=payload, content_type='application/json')
        created = json.loads(raw.decode('utf-8'))
        return {'delivered': True, 'channel': 'local_http', 'patch_id': created.get('patch_id') or record.get('patch_id')}

    def withdraw_patch(self, patch_id: str, client_id: str) -> dict[str, Any]:
        payload = json.dumps({'client_id': client_id}, ensure_ascii=False).encode('utf-8')
        try:
            self._request('POST', f'/api/patches/{patch_id}/withdraw', body=payload, content_type='application/json')
        except FileNotFoundError:
            pass
        return {'delivered': True, 'channel': 'local_http', 'patch_id': patch_id, 'withdrawn': True}

    def push_analytics_events(self, events: list[dict[str, Any]]) -> int:
        sent = 0
        for ev in events:
            payload = json.dumps(ev, ensure_ascii=False).encode('utf-8')
            endpoint = '/api/analytics/heartbeat' if ev.get('type') == 'heartbeat' else '/api/analytics/events'
            self._request('POST', endpoint, body=payload, content_type='application/json')
            sent += 1
        return sent

    def test_connection(self) -> dict[str, Any]:
        try:
            raw = self._request('GET', '/api/health')
            health = json.loads(raw.decode('utf-8'))
            manifest = self.read_release_json_optional('manifest.json') or {}
            release_id = manifest.get('release_id')
            exam_count = int(manifest.get('exam_count', len(manifest.get('exams') or [])))
            return {
                'ok': True,
                'mode': self.mode,
                'readable': bool(release_id),
                'writable': True,
                'upstream_release_id': release_id,
                'upstream_exam_count': exam_count,
                'message': f"已连接本地管理端服务（{health.get('service', 'admin')}），当前大版本：{release_id or '尚未发布'}。",
            }
        except Exception as exc:
            return {
                'ok': False,
                'mode': self.mode,
                'readable': False,
                'writable': False,
                'upstream_release_id': None,
                'upstream_exam_count': 0,
                'message': str(exc),
            }


class RemoteHttpTransport(SyncTransport):
    """Cloud-ready HTTPS transport (Stage 2 cloud distribution adapter)."""

    mode = 'remote_http'

    def __init__(
        self,
        release_base_url: str,
        inbox_api_url: str = '',
        timeout: int = 20,
        *,
        access_key: str = '',
        client_id: str = '',
    ) -> None:
        self.release_base_url = release_base_url.rstrip('/')
        self.inbox_api_url = inbox_api_url.rstrip('/')
        self.timeout = timeout
        self.access_key = access_key.strip()
        self.client_id = client_id.strip()

    def _auth_headers(self) -> dict[str, str]:
        headers: dict[str, str] = {
            'User-Agent': 'etc46-exam-workbench/1.0',
        }
        if self.access_key:
            headers['Authorization'] = f'Bearer {self.access_key}'
        if self.client_id:
            headers['X-Client-Id'] = self.client_id
        return headers

    @staticmethod
    def _extract_http_error(exc: HTTPError) -> str:
        try:
            raw = exc.read().decode('utf-8', errors='replace')
            data = json.loads(raw)
            if isinstance(data, dict) and data.get('error'):
                return str(data['error'])
        except Exception:
            pass
        if exc.code in (401, 403):
            return f'远端访问未授权（HTTP {exc.code}），请先完成 GitHub 点赞验证获取访问密钥。'
        return f'远端发布源返回 HTTP {exc.code}'

    def read_release_bytes(self, rel_path: str) -> bytes:
        if not self.release_base_url:
            raise ValueError('尚未配置远端发布源 URL')
        rel = _safe_rel(rel_path)
        url = f'{self.release_base_url}/{rel}'
        headers = self._auth_headers()
        try:
            if _http_opener is _DEFAULT_HTTP_OPENER_FN:
                try:
                    return _REMOTE_KEEPALIVE_POOL.get(url, headers, timeout=self.timeout)  # type: ignore[return-value]
                except RuntimeError as exc:
                    if str(exc) != 'unsupported_proxy':
                        raise
            req = Request(url, headers=headers, method='GET')
            with _http_opener(False).open(req, timeout=self.timeout) as resp:
                return resp.read()
        except HTTPError as exc:
            if exc.code == 404:
                raise FileNotFoundError(f'远端文件不存在：{rel}') from None
            raise ValueError(self._extract_http_error(exc)) from None
        except (URLError, TimeoutError, OSError) as exc:
            raise ValueError(f'无法访问远端发布源：{exc}') from None

    def download_release_file(
        self,
        rel_path: str,
        dest_path: Path,
        expected_sha256: str | None = None,
    ) -> tuple[int, str]:
        if not self.release_base_url:
            raise ValueError('尚未配置远端发布源 URL')
        rel = _safe_rel(rel_path)
        url = f'{self.release_base_url}/{rel}'
        headers = self._auth_headers()
        req_timeout = max(self.timeout, 120)
        try:
            if _http_opener is _DEFAULT_HTTP_OPENER_FN:
                try:
                    return _REMOTE_KEEPALIVE_POOL.get(  # type: ignore[return-value]
                        url,
                        headers,
                        timeout=req_timeout,
                        dest_path=dest_path,
                        expected_sha256=expected_sha256,
                    )
                except RuntimeError as exc:
                    if str(exc) != 'unsupported_proxy':
                        raise
            req = Request(url, headers=headers, method='GET')
            with _http_opener(False).open(req, timeout=req_timeout) as resp:
                return _stream_to_atomic_file(resp, dest_path, expected_sha256=expected_sha256)
        except HTTPError as exc:
            if exc.code == 404:
                raise FileNotFoundError(f'远端文件不存在：{rel}') from None
            raise ValueError(self._extract_http_error(exc)) from None
        except (URLError, TimeoutError, OSError) as exc:
            raise ValueError(f'无法访问远端发布源：{exc}') from None

    def verify_access_key(self) -> dict[str, Any]:
        if not self.release_base_url:
            return {'ok': False, 'valid': False, 'message': '尚未配置远端发布源 URL。'}
        if not self.access_key:
            return {'ok': False, 'valid': False, 'message': '尚未获取访问密钥，请先通过 GitHub 验证。'}
        req = Request(f'{self.release_base_url}/auth/verify', headers=self._auth_headers(), method='GET')
        try:
            with _http_opener(False).open(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode('utf-8'))
            permanent = bool(data.get('permanent')) or data.get('key_type') == 'admin'
            login = str(data.get('login') or data.get('label') or '')
            days_left = int(data.get('days_left') or 0)
            msg = (
                f"永久密钥有效（{login or '管理端签发'}，永不过期）。"
                if permanent
                else f"密钥有效（GitHub：{login or '已验证'}，剩余 {days_left} 天）。"
            )
            return {
                'ok': bool(data.get('ok')),
                'valid': bool(data.get('ok')),
                'key_type': str(data.get('key_type') or ('admin' if permanent else 'star')),
                'permanent': permanent,
                'github_login': login,
                'expires_at': 0 if permanent else int(data.get('exp') or 0),
                'days_left': 0 if permanent else days_left,
                'message': msg,
            }
        except HTTPError as exc:
            return {'ok': False, 'valid': False, 'status': exc.code, 'message': self._extract_http_error(exc)}
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            return {'ok': False, 'valid': False, 'message': f'密钥校验请求失败：{exc}'}

    def _post_json(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        if not self.inbox_api_url:
            raise ValueError('当前处于纯静态云端拉取模式，尚未配置上行社区中转接口 URL')
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        headers = {'Content-Type': 'application/json', **self._auth_headers()}
        req = Request(f'{self.inbox_api_url}{path}', data=data, headers=headers, method='POST')
        try:
            with _http_opener(False).open(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode('utf-8'))
        except HTTPError as exc:
            raise ValueError(self._extract_http_error(exc)) from None
        except (URLError, TimeoutError, OSError) as exc:
            raise ValueError(f'无法连接上行中转接口：{exc}') from None

    def push_feedback(self, record: dict[str, Any], screenshot_bytes: bytes | None = None, screenshot_name: str | None = None) -> dict[str, Any]:
        payload = dict(record)
        if screenshot_bytes:
            import base64
            payload['screenshot_b64'] = base64.b64encode(screenshot_bytes).decode('ascii')
            payload['screenshot_name'] = Path(screenshot_name or 'screenshot.png').name
        res = self._post_json('/feedback', payload)
        return {'delivered': True, 'channel': 'remote_http', 'id': res.get('id') or record['id']}

    def push_feedback_upvote(self, ticket_id: str, client_id: str) -> dict[str, Any]:
        self._post_json(f'/feedback/{ticket_id}/upvote', {'client_id': client_id})
        return {'delivered': True, 'channel': 'remote_http', 'ticket_id': ticket_id}

    def withdraw_feedback(self, ticket_id: str, client_id: str) -> dict[str, Any]:
        self._post_json(f'/feedback/{ticket_id}/withdraw', {'client_id': client_id})
        return {'delivered': True, 'channel': 'remote_http', 'ticket_id': ticket_id, 'withdrawn': True}

    def push_submission(self, record: dict[str, Any], file_bytes: bytes, filename: str) -> dict[str, Any]:
        if not self.inbox_api_url:
            raise ValueError('当前处于纯静态云端拉取模式，尚未配置上行社区中转接口 URL')
        import base64
        payload = {**record, 'filename': Path(filename).name, 'file_b64': base64.b64encode(file_bytes).decode('ascii')}
        res = self._post_json('/submissions', payload)
        return {'delivered': True, 'channel': 'remote_http', 'id': res.get('id') or record['id']}

    def withdraw_submission(self, submission_id: str, client_id: str) -> dict[str, Any]:
        self._post_json(f'/submissions/{submission_id}/withdraw', {'client_id': client_id})
        return {'delivered': True, 'channel': 'remote_http', 'submission_id': submission_id, 'withdrawn': True}

    def push_patch(self, record: dict[str, Any]) -> dict[str, Any]:
        res = self._post_json('/patches', record)
        return {'delivered': True, 'channel': 'remote_http', 'patch_id': res.get('patch_id') or record.get('patch_id')}

    def withdraw_patch(self, patch_id: str, client_id: str) -> dict[str, Any]:
        self._post_json(f'/patches/{patch_id}/withdraw', {'client_id': client_id})
        return {'delivered': True, 'channel': 'remote_http', 'patch_id': patch_id, 'withdrawn': True}

    def push_analytics_events(self, events: list[dict[str, Any]]) -> int:
        if not self.inbox_api_url or not events:
            return 0
        self._post_json('/analytics/events/batch', {'events': events})
        return len(events)

    def push_system_bug(
        self,
        record: dict[str, Any],
        attachments: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        payload = dict(record)
        if attachments:
            import base64
            payload['attachments_b64'] = [
                {'filename': Path(name).name, 'data_b64': base64.b64encode(raw).decode('ascii')}
                for name, raw in attachments[:5]
                if raw
            ]
        res = self._post_json('/system-feedback/bugs', payload)
        return {'delivered': True, 'channel': 'remote_http', 'id': res.get('id') or record['id']}

    def push_system_suggestion(
        self,
        record: dict[str, Any],
        attachments: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        payload = dict(record)
        if attachments:
            import base64
            payload['attachments_b64'] = [
                {'filename': Path(name).name, 'data_b64': base64.b64encode(raw).decode('ascii')}
                for name, raw in attachments[:5]
                if raw
            ]
        res = self._post_json('/system-feedback/suggestions', payload)
        return {'delivered': True, 'channel': 'remote_http', 'id': res.get('id') or record['id']}

    def test_connection(self) -> dict[str, Any]:
        if not self.release_base_url:
            return {
                'ok': False,
                'mode': self.mode,
                'readable': False,
                'writable': False,
                'upstream_release_id': None,
                'upstream_exam_count': 0,
                'message': '请先填写远端发布源地址（release_base_url）。',
            }
        try:
            manifest = self.read_release_json('manifest.json')
            release_id = manifest.get('release_id')
            exam_count = int(manifest.get('exam_count', len(manifest.get('exams') or [])))
            return {
                'ok': True,
                'mode': self.mode,
                'readable': True,
                'writable': bool(self.inbox_api_url),
                'upstream_release_id': release_id,
                'upstream_exam_count': exam_count,
                'message': f'远端发布源可正常读取（{release_id}，{exam_count} 套试卷）。',
            }
        except Exception as exc:
            return {
                'ok': False,
                'mode': self.mode,
                'readable': False,
                'writable': False,
                'upstream_release_id': None,
                'upstream_exam_count': 0,
                'message': str(exc),
            }


def build_transport(
    settings: dict[str, Any],
    *,
    project_root: Path = ROOT,
    client_id: str = '',
    access_key: str = '',
) -> SyncTransport:
    mode = settings.get('mode', 'local_dir')
    timeout = int(settings.get('timeout_seconds', 20))
    rel_dir = resolve_portable_path(settings.get('releases_dir') or DEFAULT_UPSTREAM_RELEASES_REL, base=project_root)
    inb_dir = resolve_portable_path(settings.get('inbox_dir') or DEFAULT_UPSTREAM_INBOX_REL, base=project_root)
    if mode == 'local_http':
        return LocalHttpTransport(
            admin_base_url=settings.get('admin_base_url') or 'http://127.0.0.1:8766',
            fallback_releases_dir=rel_dir,
            timeout=timeout,
        )
    if mode == 'remote_http':
        return RemoteHttpTransport(
            release_base_url=settings.get('release_base_url') or '',
            inbox_api_url=settings.get('inbox_api_url') or '',
            timeout=timeout,
            access_key=access_key,
            client_id=client_id,
        )
    return LocalDirTransport(
        releases_dir=rel_dir,
        inbox_dir=inb_dir,
        project_root=project_root,
    )


def build_configured_transport(config_store: SyncConfigStore) -> SyncTransport:
    """Build a SyncTransport with client_id and remote access key from a WorkbenchConfigStore."""
    return build_transport(
        config_store.get_sync_settings(),
        project_root=config_store.project_root,
        client_id=config_store.get_client_id(),
        access_key=config_store.get_remote_access_key(),
    )
