"""Qwen3-TTS 1.7B / OpenAI-compatible HTTP TTS provider adapter."""
from __future__ import annotations

import json
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from .base import ProviderUnavailableError, TTSProvider


class DisabledTTSProvider(TTSProvider):
    def synthesize(self, text: str) -> bytes:
        raise ProviderUnavailableError('TTS 模型未启用，已降级为浏览器语音朗读')

    def health_check(self) -> dict:
        return {'ok': False, 'provider': 'disabled', 'detail': '未启用本地 TTS 服务'}


class HttpCompatibleTTSProvider(TTSProvider):
    """Calls a local Qwen3-TTS 1.7B HTTP server or any OpenAI-compatible /v1/audio/speech endpoint."""

    def __init__(self, *, base_url: str, model: str, voice: str = 'bf_emma', instruct: str = '', speed: float = 0.9, api_key: str = '', timeout: int = 60) -> None:
        raw = base_url.rstrip('/')
        self.base_url = raw[:-3] if raw.endswith('/v1') else raw
        self.model = model
        cleaned_voice = (voice or '').strip()
        self.voice = 'bf_emma' if not cleaned_voice or cleaned_voice == 'default' else cleaned_voice
        self.instruct = str(instruct or '').strip()
        try:
            self.speed = max(0.5, min(2.0, float(speed or 0.9)))
        except (TypeError, ValueError):
            self.speed = 0.9
        self.api_key = api_key
        self.timeout = timeout
        # Local inference endpoints must bypass system HTTP proxies
        self._opener = build_opener(ProxyHandler({})) if '127.0.0.1' in self.base_url or 'localhost' in self.base_url else build_opener()

    def synthesize(self, text: str) -> bytes:
        if not self.base_url:
            raise ProviderUnavailableError('未配置 TTS 服务地址')
        endpoint = f'{self.base_url}/v1/audio/speech'
        body = {
            'model': self.model,
            'input': text,
            'voice': self.voice,
            'speed': self.speed,
            'response_format': 'wav',
        }
        if self.instruct:
            body['instruct'] = self.instruct
        payload = json.dumps(body).encode('utf-8')
        headers = {'Content-Type': 'application/json'}
        if self.api_key:
            headers['Authorization'] = f'Bearer {self.api_key}'
        req = Request(endpoint, data=payload, headers=headers, method='POST')
        try:
            with self._opener.open(req, timeout=max(self.timeout, 300)) as resp:
                data = resp.read()
                if not data:
                    raise ProviderUnavailableError('TTS 服务返回空音频')
                return data
        except (URLError, OSError) as exc:
            raise ProviderUnavailableError(f'无法连接 TTS 服务或推理超时（{self.base_url}）：{exc}') from exc

    def health_check(self) -> dict:
        if not self.base_url:
            return {'ok': False, 'provider': 'http_compatible', 'model': self.model, 'detail': '未配置服务地址'}
        parsed = urlsplit(self.base_url)
        if parsed.hostname in ('127.0.0.1', 'localhost', '::1'):
            port = parsed.port or (443 if parsed.scheme == 'https' else 80)
            try:
                with socket.create_connection((parsed.hostname, port), timeout=0.35):
                    pass
            except OSError:
                return {'ok': False, 'provider': 'http_compatible', 'model': self.model, 'detail': f'无法连接 {self.base_url}'}
        t0 = time.perf_counter()
        headers = {'Authorization': f'Bearer {self.api_key}'} if self.api_key else {}
        for suffix in ('/health', '/v1/models'):
            req = Request(f'{self.base_url}{suffix}', headers=headers, method='GET')
            try:
                with self._opener.open(req, timeout=2) as resp:
                    if 200 <= resp.status < 300:
                        ms = round((time.perf_counter() - t0) * 1000)
                        return {'ok': True, 'provider': 'http_compatible', 'model': self.model, 'latency_ms': ms}
            except HTTPError:
                continue
            except (URLError, OSError):
                break
        return {'ok': False, 'provider': 'http_compatible', 'model': self.model, 'detail': f'无法连接 {self.base_url}'}
