"""Software update checker and incremental hot-update manager via Cloudflare Worker gateway."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import ProxyHandler, Request, build_opener, urlopen
import zipfile

from .core.config_store import WorkbenchConfigStore
from .core.io import read_json, write_json
from .version import APP_VERSION, RUNTIME_VERSION

DEFAULT_UPDATE_GATEWAY_URL = 'https://api.2270164.xyz'
_VERSION_PART_RE = re.compile(r'\d+')


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_version(raw: str) -> tuple[int, ...]:
    nums = [int(m) for m in _VERSION_PART_RE.findall(str(raw or '').strip())]
    return tuple(nums) if nums else (0,)


def is_newer_version(candidate: str, current: str) -> bool:
    a = list(parse_version(candidate))
    b = list(parse_version(current))
    max_len = max(len(a), len(b))
    a.extend([0] * (max_len - len(a)))
    b.extend([0] * (max_len - len(b)))
    return tuple(a) > tuple(b)


def detect_install_mode() -> str:
    if not getattr(sys, 'frozen', False):
        return 'source'
    if os.name == 'nt':
        return 'windows_exe'
    if sys.platform == 'darwin':
        return 'macos_app'
    return 'linux_bin'


def _is_loopback(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or '').lower()
    except Exception:
        return False
    return host in ('127.0.0.1', 'localhost', '0.0.0.0', '::1')


def _open_url(
    url: str,
    *,
    timeout: int = 20,
    accept: str = '*/*',
    access_key: str = '',
    client_id: str = '',
):
    headers = {
        'User-Agent': f'etc46-workbench/{APP_VERSION}',
        'Accept': accept,
    }
    if access_key:
        headers['Authorization'] = f'Bearer {access_key}'
    if client_id:
        headers['X-Client-Id'] = client_id
    req = Request(url, headers=headers, method='GET')
    if _is_loopback(url):
        return build_opener(ProxyHandler({})).open(req, timeout=timeout)
    return urlopen(req, timeout=timeout)


def _extract_http_error_detail(exc: HTTPError) -> str:
    try:
        raw = exc.read().decode('utf-8', errors='replace').strip()
        if not raw:
            return ''
        data = json.loads(raw)
        if isinstance(data, dict):
            return str(data.get('error') or data.get('detail') or data.get('message') or '').strip()
        return raw[:200]
    except Exception:
        return ''


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, 'r') as zf:
        for member in zf.infolist():
            name = member.filename.replace('\\', '/')
            if not name or name.startswith('/') or '..' in Path(name).parts:
                raise ValueError(f'更新包包含非法路径：{member.filename}')
            target = (dest_resolved / name).resolve()
            if not target.is_relative_to(dest_resolved):
                raise ValueError(f'更新包路径越界：{member.filename}')
        zf.extractall(dest_resolved)


class AppUpdateService:
    """Checks, downloads, verifies, applies, and rolls back incremental software updates."""

    def __init__(self, data_dir: Path, config_store: WorkbenchConfigStore) -> None:
        self.data_dir = Path(data_dir).resolve()
        self.config_store = config_store
        self.updates_root = self.data_dir / 'app_updates'
        self.current_dir = self.updates_root / 'current'
        self.previous_dir = self.updates_root / 'previous'
        self.staging_dir = self.updates_root / 'staging'
        self.state_path = self.updates_root / 'state.json'

    def _read_state(self) -> dict[str, Any]:
        base = {
            'update_base_url': '',
            'last_checked_at': '',
            'last_manifest': None,
        }
        if self.state_path.is_file():
            try:
                saved = read_json(self.state_path)
                if isinstance(saved, dict):
                    base.update(saved)
            except Exception:
                pass
        return base

    def _write_state(self, updates: dict[str, Any]) -> dict[str, Any]:
        cur = self._read_state()
        cur.update(updates)
        self.updates_root.mkdir(parents=True, exist_ok=True)
        write_json(self.state_path, cur)
        return cur

    def _read_overlay_meta(self, folder: Path) -> dict[str, Any] | None:
        meta_path = folder / 'meta.json'
        if not meta_path.is_file():
            return None
        try:
            data = read_json(meta_path)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def get_effective_base_url(self) -> str:
        state = self._read_state()
        custom = str(state.get('update_base_url') or '').strip().rstrip('/')
        if custom:
            return custom
        sync_cfg = self.config_store.get_sync_settings()
        sync_url = str(sync_cfg.get('release_base_url') or '').strip().rstrip('/')
        if sync_url and sync_url.startswith(('http://', 'https://')):
            return sync_url
        return DEFAULT_UPDATE_GATEWAY_URL

    def save_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        if 'update_base_url' in payload and payload['update_base_url'] is not None:
            raw = str(payload['update_base_url']).strip().rstrip('/')
            if raw and not raw.startswith(('http://', 'https://')):
                raise ValueError('更新网关地址必须以 http:// 或 https:// 开头，或留空自动复用同步网关')
            self._write_state({'update_base_url': raw})
        return self.get_status()

    def get_status(self) -> dict[str, Any]:
        state = self._read_state()
        staged_meta = self._read_overlay_meta(self.current_dir)
        active_env = os.environ.get('EXAM_WORKBENCH_ACTIVE_UPDATE_DIR', '').strip()
        active_meta = self._read_overlay_meta(Path(active_env)) if active_env else None

        running_version = str((active_meta or {}).get('app_version') or APP_VERSION)
        staged_version = str((staged_meta or {}).get('app_version') or '')
        pending_restart = bool(staged_version and staged_version != running_version)

        return {
            'app_version': running_version,
            'builtin_version': APP_VERSION,
            'staged_version': staged_version,
            'runtime_version': RUNTIME_VERSION,
            'install_mode': detect_install_mode(),
            'update_base_url': str(state.get('update_base_url') or ''),
            'effective_base_url': self.get_effective_base_url(),
            'active_overlay': bool(active_meta),
            'has_staged_overlay': bool(staged_meta),
            'has_previous_overlay': bool(self._read_overlay_meta(self.previous_dir)),
            'pending_restart': pending_restart,
            'last_checked_at': str(state.get('last_checked_at') or ''),
        }

    def _build_asset_url(self, base_url: str, tag: str, filename: str) -> str:
        return f'{base_url}/app/releases/{quote(tag, safe="")}/{quote(filename, safe="")}'

    def _auth_params(self) -> dict[str, str]:
        return {
            'access_key': self.config_store.get_remote_access_key(),
            'client_id': self.config_store.get_client_id(),
        }

    def check_update(self) -> dict[str, Any]:
        status = self.get_status()
        base_url = status['effective_base_url']
        manifest_url = f'{base_url}/app/manifest.json'
        auth = self._auth_params()
        try:
            with _open_url(manifest_url, timeout=15, accept='application/json', **auth) as resp:
                raw = resp.read().decode('utf-8')
            manifest = json.loads(raw)
            if not isinstance(manifest, dict):
                raise ValueError('远端 app_manifest.json 格式无效')
        except HTTPError as exc:
            detail = _extract_http_error_detail(exc)
            if exc.code in (401, 403):
                hint = f'（{detail}）' if detail else ''
                raise RuntimeError(f'软件更新鉴权失败（HTTP {exc.code}）{hint}，请先在「GitHub 点赞授权与访问密钥」中配置有效密钥。') from exc
            if exc.code == 404:
                raise RuntimeError('远端尚未发布软件更新清单（/app/manifest.json 返回 404）。') from exc
            hint = f'：{detail}' if detail else ''
            raise RuntimeError(f'检查软件更新失败（HTTP {exc.code}{hint}）。') from exc
        except URLError as exc:
            raise RuntimeError(f'无法连接软件更新网关（{base_url}）：{exc.reason}') from exc
        except Exception as exc:
            raise RuntimeError(f'解析软件更新清单失败：{exc}') from exc

        latest_version = str(manifest.get('app_version') or '').strip()
        if not latest_version:
            raise RuntimeError('远端更新清单缺少 app_version 字段。')

        tag = str(manifest.get('tag') or f'v{latest_version}').strip()
        min_runtime = int(manifest.get('min_runtime_version') or 1)
        changelog_raw = manifest.get('changelog')
        if isinstance(changelog_raw, list):
            changelog = [str(item).strip() for item in changelog_raw if str(item).strip()]
        elif isinstance(changelog_raw, str) and changelog_raw.strip():
            changelog = [line.strip() for line in changelog_raw.splitlines() if line.strip()]
        else:
            changelog = []

        bundle = manifest.get('bundle') if isinstance(manifest.get('bundle'), dict) else {}
        bundle_filename = str(bundle.get('filename') or '').strip()
        bundle_sha256 = str(bundle.get('sha256') or '').strip().lower()
        bundle_size = int(bundle.get('size') or 0)
        bundle_url = self._build_asset_url(base_url, tag, bundle_filename) if bundle_filename else ''

        installers = manifest.get('installers') if isinstance(manifest.get('installers'), dict) else {}
        install_mode = status['install_mode']
        installer_key = 'windows' if install_mode == 'windows_exe' else ('macos' if install_mode == 'macos_app' else '')
        installer_filename = str(installers.get(installer_key) or '').strip() if installer_key else ''
        installer_url = self._build_asset_url(base_url, tag, installer_filename) if installer_filename else ''

        current_effective = status['staged_version'] or status['app_version']
        has_newer = is_newer_version(latest_version, current_effective)

        if not has_newer:
            update_type = 'none'
            message = f'当前已是最新版本 v{current_effective}。'
        elif min_runtime > RUNTIME_VERSION:
            update_type = 'installer_required'
            message = f'发现大版本 v{latest_version}（需要新版运行环境 v{min_runtime}），请下载新版安装包升级。'
        elif bundle_url and bundle_sha256:
            update_type = 'incremental'
            message = f'发现新版本 v{latest_version}，支持轻量增量热更新。'
        else:
            update_type = 'installer_required'
            message = f'发现新版本 v{latest_version}，请前往发布页下载更新。'

        checked_at = _now_iso()
        self._write_state({
            'last_checked_at': checked_at,
            'last_manifest': {
                'app_version': latest_version,
                'tag': tag,
                'min_runtime_version': min_runtime,
                'published_at': str(manifest.get('published_at') or ''),
                'changelog': changelog,
            },
        })

        return {
            'ok': True,
            'checked_at': checked_at,
            'current_version': status['app_version'],
            'staged_version': status['staged_version'],
            'latest_version': latest_version,
            'tag': tag,
            'published_at': str(manifest.get('published_at') or ''),
            'min_runtime_version': min_runtime,
            'runtime_version': RUNTIME_VERSION,
            'install_mode': install_mode,
            'update_available': has_newer,
            'update_type': update_type,
            'changelog': changelog,
            'bundle': {
                'filename': bundle_filename,
                'size': bundle_size,
                'sha256': bundle_sha256,
                'download_url': bundle_url,
            },
            'installer_download_url': installer_url,
            'message': message,
        }

    def apply_incremental_update(self) -> dict[str, Any]:
        info = self.check_update()
        if not info['update_available']:
            return {
                'ok': True,
                'applied': False,
                'pending_restart': self.get_status()['pending_restart'],
                'applied_version': info['current_version'],
                'message': info['message'],
            }
        if info['update_type'] != 'incremental':
            raise ValueError(info['message'])

        bundle = info['bundle']
        download_url = bundle['download_url']
        expected_sha = bundle['sha256']
        if not download_url or not expected_sha:
            raise ValueError('更新清单缺少增量包地址或 SHA256 校验值。')

        self.updates_root.mkdir(parents=True, exist_ok=True)
        auth = self._auth_params()
        with tempfile.TemporaryDirectory(dir=str(self.updates_root), prefix='dl-') as tmp_str:
            tmp_zip = Path(tmp_str) / (bundle['filename'] or 'app-bundle.zip')
            hasher = hashlib.sha256()
            try:
                with _open_url(download_url, timeout=120, accept='application/octet-stream', **auth) as resp, tmp_zip.open('wb') as out:
                    while True:
                        chunk = resp.read(64 * 1024)
                        if not chunk:
                            break
                        hasher.update(chunk)
                        out.write(chunk)
            except HTTPError as exc:
                detail = _extract_http_error_detail(exc)
                if exc.code in (401, 403):
                    hint = f'（{detail}）' if detail else ''
                    raise RuntimeError(f'下载增量更新包鉴权失败（HTTP {exc.code}）{hint}，请检查访问密钥。') from exc
                raise RuntimeError(f'下载增量更新包失败（HTTP {exc.code}）：{detail or exc}') from exc
            except Exception as exc:
                raise RuntimeError(f'下载增量更新包失败：{exc}') from exc

            actual_sha = hasher.hexdigest().lower()
            if actual_sha != expected_sha:
                raise RuntimeError(f'增量更新包 SHA256 校验失败（期望 {expected_sha[:12]}…，实际 {actual_sha[:12]}…）。')

            if self.staging_dir.exists():
                shutil.rmtree(self.staging_dir, ignore_errors=True)
            self.staging_dir.mkdir(parents=True, exist_ok=True)
            _safe_extract_zip(tmp_zip, self.staging_dir)

            if not (self.staging_dir / 'exam_workbench' / '__init__.py').is_file():
                shutil.rmtree(self.staging_dir, ignore_errors=True)
                raise ValueError('更新包结构不完整：缺少 exam_workbench/__init__.py')
            if not (self.staging_dir / 'web' / 'dist' / 'index.html').is_file():
                shutil.rmtree(self.staging_dir, ignore_errors=True)
                raise ValueError('更新包结构不完整：缺少 web/dist/index.html')

            write_json(
                self.staging_dir / 'meta.json',
                {
                    'app_version': info['latest_version'],
                    'tag': info['tag'],
                    'min_runtime_version': info['min_runtime_version'],
                    'sha256': actual_sha,
                    'applied_at': _now_iso(),
                },
            )

            if self.previous_dir.exists():
                shutil.rmtree(self.previous_dir, ignore_errors=True)
            if self.current_dir.exists():
                shutil.move(str(self.current_dir), str(self.previous_dir))
            shutil.move(str(self.staging_dir), str(self.current_dir))

        return {
            'ok': True,
            'applied': True,
            'pending_restart': True,
            'applied_version': info['latest_version'],
            'message': f"增量更新 v{info['latest_version']} 已下载并校验完成，请重启工作台生效。",
        }

    def rollback_update(self) -> dict[str, Any]:
        if self.previous_dir.is_dir() and self._read_overlay_meta(self.previous_dir):
            if self.current_dir.exists():
                shutil.rmtree(self.current_dir, ignore_errors=True)
            shutil.move(str(self.previous_dir), str(self.current_dir))
            restored = self._read_overlay_meta(self.current_dir) or {}
            ver = restored.get('app_version') or APP_VERSION
            return {
                'ok': True,
                'pending_restart': True,
                'restored_version': ver,
                'message': f'已回滚至上一版本 v{ver}，请重启工作台生效。',
            }
        if self.current_dir.exists():
            shutil.rmtree(self.current_dir, ignore_errors=True)
            return {
                'ok': True,
                'pending_restart': True,
                'restored_version': APP_VERSION,
                'message': f'已清除热更新覆盖层并恢复至内置版本 v{APP_VERSION}，请重启工作台生效。',
            }
        return {
            'ok': True,
            'pending_restart': False,
            'restored_version': APP_VERSION,
            'message': '当前正在使用内置版本，无需回滚。',
        }
