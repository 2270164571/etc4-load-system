"""Unified thread-safe local configuration store for workbench_data/local/config/."""
from __future__ import annotations

import os
from pathlib import Path
from threading import RLock
import time
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from .io import read_json, utc_now, write_json
from .paths import (
    DEFAULT_UPSTREAM_INBOX_REL,
    DEFAULT_UPSTREAM_RELEASES_REL,
    PROJECT_ROOT,
    to_portable_path,
)


class WorkbenchConfigStore:
    """Centralized store for client_identity, sync_channel, sync_state, ai_settings, and speaklab_models."""

    def __init__(self, config_dir: Path, *, project_root: Path = PROJECT_ROOT) -> None:
        self.project_root = project_root.resolve()
        self.config_dir = config_dir.resolve()
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.identity_path = self.config_dir / 'client_identity.json'
        self.sync_path = self.config_dir / 'sync_channel.json'
        self.sync_state_path = self.config_dir / 'sync_state.json'
        self.ai_settings_path = self.config_dir / 'ai_settings.json'
        self.speaklab_models_path = self.config_dir / 'speaklab_models.json'
        self.remote_auth_path = self.config_dir / 'remote_auth.json'
        self.lock = RLock()

    # ---- Anonymous Client Identity ----

    def get_client_id(self) -> str:
        with self.lock:
            if self.identity_path.is_file():
                try:
                    data = read_json(self.identity_path)
                    cid = str(data.get('client_id') or '').strip()
                    if cid:
                        return cid
                except Exception:
                    pass
            cid = f'wb-{uuid4().hex[:16]}'
            write_json(self.identity_path, {'client_id': cid, 'created_at': utc_now()})
            return cid

    def _read_sync_profile(self) -> dict[str, Any]:
        """Load repo-tracked sync_profile.json, overlaid with gitignored sync_profile.local.json."""
        merged: dict[str, Any] = {}
        for path in (
            self.project_root / 'config' / 'sync_profile.json',
            self.project_root / 'config' / 'sync_profile.local.json',
        ):
            if path.is_file():
                try:
                    data = read_json(path)
                    if isinstance(data, dict):
                        merged.update(data)
                except Exception:
                    pass
        return merged

    def is_local_sync_available(self) -> bool:
        """Require both local profile opt-in (allow_local_sync=true) and sibling admin repo."""
        if os.environ.get('WORKBENCH_ALLOW_LOCAL_SYNC', '').strip() == '1':
            return True
        profile = self._read_sync_profile()
        if not bool(profile.get('allow_local_sync', False)):
            return False
        return (self.project_root.parent / '四六级试卷管理系统').is_dir()

    # ---- Sync Channel Settings (Portable Relative Paths) ----

    def default_sync_settings(self) -> dict[str, Any]:
        defaults: dict[str, Any] = {
            'mode': 'remote_http',
            'releases_dir': DEFAULT_UPSTREAM_RELEASES_REL,
            'inbox_dir': DEFAULT_UPSTREAM_INBOX_REL,
            'admin_base_url': 'http://127.0.0.1:8766',
            'release_base_url': 'https://api.2270164.xyz',
            'inbox_api_url': 'https://api.2270164.xyz/inbox',
            'auto_check_on_startup': True,
            'telemetry_enabled': True,
            'timeout_seconds': 20,
        }
        profile = self._read_sync_profile()
        for key in defaults:
            if key in profile and profile[key] is not None:
                defaults[key] = profile[key]
        return defaults

    def _normalize_sync_dirs(self, data: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        out = dict(data)
        changed = False
        for key, default_rel in (
            ('releases_dir', DEFAULT_UPSTREAM_RELEASES_REL),
            ('inbox_dir', DEFAULT_UPSTREAM_INBOX_REL),
        ):
            raw = str(out.get(key) or '').strip()
            portable = to_portable_path(raw, base=self.project_root) if raw else default_rel
            if portable != raw:
                changed = True
            out[key] = portable
        return out, changed

    def _enforce_public_remote_mode(self, settings: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
        if not (self.project_root / 'config' / 'sync_profile.json').is_file():
            return settings
        if self.is_local_sync_available():
            return settings
        out = dict(settings)
        if out.get('mode') != 'remote_http':
            out['mode'] = 'remote_http'
        if not str(out.get('release_base_url') or '').strip():
            out['release_base_url'] = str(defaults.get('release_base_url') or 'https://api.2270164.xyz')
        if not str(out.get('inbox_api_url') or '').strip():
            out['inbox_api_url'] = str(defaults.get('inbox_api_url') or 'https://api.2270164.xyz/inbox')
        return out

    def get_sync_settings(self) -> dict[str, Any]:
        with self.lock:
            base = self.default_sync_settings()
            if self.sync_path.is_file():
                try:
                    saved = read_json(self.sync_path)
                    if isinstance(saved, dict):
                        base.update(saved)
                        normalized, healed = self._normalize_sync_dirs(base)
                        if healed:
                            try:
                                write_json(self.sync_path, normalized)
                            except OSError:
                                pass
                        return self._enforce_public_remote_mode(normalized, self.default_sync_settings())
                except Exception:
                    pass
            return self._enforce_public_remote_mode(base, base)

    def save_sync_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            current = self.get_sync_settings()
            merged = {**current, **{k: v for k, v in payload.items() if v is not None}}
            mode = merged.get('mode')
            if mode not in ('local_dir', 'local_http', 'remote_http'):
                raise ValueError('同步模式仅支持 local_dir、local_http 或 remote_http')
            for url_key in ('admin_base_url', 'release_base_url', 'inbox_api_url'):
                raw = str(merged.get(url_key) or '').strip().rstrip('/')
                if raw:
                    parsed = urlsplit(raw)
                    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
                        raise ValueError(f'{url_key} 必须为合法的 HTTP(S) 地址')
                merged[url_key] = raw
            merged, _ = self._normalize_sync_dirs(merged)
            merged['auto_check_on_startup'] = bool(merged.get('auto_check_on_startup', True))
            merged['telemetry_enabled'] = bool(merged.get('telemetry_enabled', True))
            merged['timeout_seconds'] = max(3, min(120, int(merged.get('timeout_seconds', 20))))
            write_json(self.sync_path, merged)
            return merged

    # ---- Sync Runtime State ----

    def read_sync_state(self) -> dict[str, Any]:
        with self.lock:
            if not self.sync_state_path.is_file():
                return {}
            try:
                data = read_json(self.sync_state_path)
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}

    def write_sync_state(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            state = self.read_sync_state()
            state.update(patch)
            write_json(self.sync_state_path, state)
            return state

    # ---- Shared AI Settings (Answer Generation & SpeakLab Text LLM) ----

    def read_ai_settings(self, fallback: dict[str, Any] | None = None) -> dict[str, Any]:
        with self.lock:
            if self.ai_settings_path.is_file():
                try:
                    data = read_json(self.ai_settings_path)
                    if isinstance(data, dict):
                        return data
                except Exception:
                    pass
            return dict(fallback or {})

    def write_ai_settings(self, settings: dict[str, Any]) -> None:
        with self.lock:
            write_json(self.ai_settings_path, settings)

    # ---- SpeakLab Models Config (Portable Path Normalization) ----

    def normalize_speaklab_paths(self, cfg: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        changed = False
        out = dict(cfg)
        for sec_key in ('tts', 'asr'):
            sec = out.get(sec_key)
            if not isinstance(sec, dict):
                continue
            sec_copy = dict(sec)
            for p_key in ('python_path', 'model_path'):
                raw = str(sec_copy.get(p_key) or '').strip()
                if raw:
                    portable = to_portable_path(raw, base=self.project_root)
                    if portable != raw:
                        changed = True
                        sec_copy[p_key] = portable
            raw_models = sec_copy.get('local_models')
            if isinstance(raw_models, list):
                new_models = []
                for item in raw_models:
                    if not isinstance(item, dict):
                        continue
                    item_copy = dict(item)
                    for p_key in ('python_path', 'model_path'):
                        raw = str(item_copy.get(p_key) or '').strip()
                        if raw:
                            portable = to_portable_path(raw, base=self.project_root)
                            if portable != raw:
                                changed = True
                                item_copy[p_key] = portable
                    new_models.append(item_copy)
                sec_copy['local_models'] = new_models
            out[sec_key] = sec_copy
        return out, changed

    def read_speaklab_models(self) -> dict[str, Any] | None:
        with self.lock:
            if not self.speaklab_models_path.is_file():
                return None
            try:
                saved = read_json(self.speaklab_models_path)
                if not isinstance(saved, dict):
                    return None
                normalized, healed = self.normalize_speaklab_paths(saved)
                if healed:
                    try:
                        write_json(self.speaklab_models_path, normalized)
                    except OSError:
                        pass
                return normalized
            except Exception:
                return None

    def write_speaklab_models(self, config: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            normalized, _ = self.normalize_speaklab_paths(config)
            write_json(self.speaklab_models_path, normalized)
            return normalized


    # ---- Remote Gateway Access Key (GitHub Star Auth) ----

    def _read_remote_auth_raw(self) -> dict[str, Any]:
        if not self.remote_auth_path.is_file():
            return {}
        try:
            data = read_json(self.remote_auth_path)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def get_remote_access_key(self) -> str:
        with self.lock:
            return str(self._read_remote_auth_raw().get('access_key') or '').strip()

    def get_remote_auth_info(self) -> dict[str, Any]:
        with self.lock:
            raw = self._read_remote_auth_raw()
            key = str(raw.get('access_key') or '').strip()
            expires_at = int(raw.get('expires_at') or 0)
            permanent = bool(raw.get('permanent')) or key.startswith('etc46.adm.')
            key_type = str(raw.get('key_type') or ('admin' if permanent else ('star' if key else '')))
            now = int(time.time())
            days_left = 0 if permanent else (max(0, (expires_at - now + 86399) // 86400) if expires_at > now else 0)
            masked = ''
            if key:
                masked = f'{key[:12]}...{key[-6:]}' if len(key) > 22 else f'{key[:6]}***'
            return {
                'has_access_key': bool(key),
                'access_key_masked': masked,
                'key_type': key_type,
                'permanent': permanent,
                'github_login': str(raw.get('github_login') or ''),
                'expires_at': 0 if permanent else expires_at,
                'days_left': days_left,
                'expired': False if permanent else bool(key and expires_at > 0 and now >= expires_at),
                'updated_at': str(raw.get('updated_at') or ''),
            }

    def set_remote_access_key(
        self,
        access_key: str,
        *,
        github_login: str = '',
        expires_at: int = 0,
        key_type: str = '',
        permanent: bool | None = None,
    ) -> dict[str, Any]:
        with self.lock:
            cleaned = str(access_key or '').strip()
            if not cleaned:
                raise ValueError('访问密钥不能为空')
            if len(cleaned) > 2048:
                raise ValueError('访问密钥长度异常')
            is_permanent = bool(permanent) if permanent is not None else cleaned.startswith('etc46.adm.')
            resolved_type = str(key_type or ('admin' if is_permanent else 'star')).strip()
            payload = {
                'access_key': cleaned,
                'key_type': resolved_type,
                'permanent': is_permanent,
                'github_login': str(github_login or '').strip(),
                'expires_at': 0 if is_permanent else max(0, int(expires_at or 0)),
                'updated_at': utc_now(),
            }
            write_json(self.remote_auth_path, payload)
            return self.get_remote_auth_info()

    def clear_remote_access_key(self) -> dict[str, Any]:
        with self.lock:
            if self.remote_auth_path.is_file():
                try:
                    self.remote_auth_path.unlink()
                except OSError:
                    write_json(self.remote_auth_path, {})
            return self.get_remote_auth_info()


# Backward-compatible alias for callers importing SyncConfigStore
SyncConfigStore = WorkbenchConfigStore
