"""Shared host-path and secret desensitization utilities."""
from __future__ import annotations

import re
from typing import Any

_ABS_WIN_RE = re.compile(r'[A-Za-z]:[\\/][^\s"\'<>|]+')
_ABS_UNIX_HOME_RE = re.compile(r'/(?:Users|home|root)/[^\s"\'<>|]+')
_SENSITIVE_KEY_RE = re.compile(r'(api[_-]?key|token|secret|password|authorization)', re.IGNORECASE)


def is_abs_host_path(text: str) -> bool:
    s = str(text or '').strip()
    if not s:
        return False
    return bool(re.match(r'^[A-Za-z]:[\\/]', s) or s.startswith('\\\\') or re.match(r'^/(?:Users|home|root|mnt|tmp|var|opt)/', s))


def desensitize_text(text: str) -> str:
    cleaned = _ABS_WIN_RE.sub('<LOCAL_PATH>', str(text or ''))
    cleaned = _ABS_UNIX_HOME_RE.sub('<LOCAL_PATH>', cleaned)
    return cleaned


def desensitize_payload(value: Any) -> Any:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if _SENSITIVE_KEY_RE.search(str(k)):
                continue
            out[k] = desensitize_payload(v)
        return out
    if isinstance(value, list):
        return [desensitize_payload(item) for item in value]
    if isinstance(value, str):
        return desensitize_text(value)
    return value
