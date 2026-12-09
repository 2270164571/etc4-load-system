"""Shared LLM provider settings validation and error types (decoupled from legacy proofreading)."""
from __future__ import annotations

from urllib.parse import urlsplit


class ModelOutputTruncated(ValueError):
    """A retryable generation limit, distinct from connection/protocol failures."""


def default_llm_settings() -> dict:
    return {
        'provider': 'compatible',
        'base_url': '',
        'model': '',
        'timeout': 120,
        'api_key': '',
    }


def validate_settings(settings: dict) -> dict:
    url = str(settings.get('base_url') or '').strip().rstrip('/')
    parsed = urlsplit(url)
    if (
        parsed.scheme not in ('http', 'https')
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError('模型地址须为 HTTP(S) 地址，不能包含密钥、账号、查询参数或片段')
    model = str(settings.get('model') or '').strip()
    if not model:
        raise ValueError('请填写模型名称')
    provider = settings.get('provider')
    if provider not in ('ollama', 'compatible'):
        raise ValueError('模型提供方仅支持 ollama 或 compatible')
    timeout = int(settings.get('timeout', 120))
    if timeout < 10 or timeout > 600:
        raise ValueError('超时时间须在 10 到 600 秒之间')
    return {
        **settings,
        'provider': provider,
        'base_url': url,
        'model': model,
        'timeout': timeout,
    }


def sanitize_public_settings(settings: dict) -> dict:
    return {
        **{k: v for k, v in settings.items() if k != 'api_key'},
        'has_key': bool(settings.get('api_key')),
    }
