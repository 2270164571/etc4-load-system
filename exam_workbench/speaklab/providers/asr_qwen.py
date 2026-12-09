"""Qwen3-ASR (0.6B / 1.7B) / OpenAI-compatible HTTP ASR provider adapter."""
from __future__ import annotations

import json
from pathlib import Path
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener
import uuid

from .base import ASRProvider, ASRResult, ProviderUnavailableError


class DisabledASRProvider(ASRProvider):
    def transcribe(self, audio_path: Path) -> ASRResult:
        raise ProviderUnavailableError('ASR 模型未启用')

    def health_check(self) -> dict:
        return {'ok': False, 'provider': 'disabled', 'detail': '未启用本地 ASR 服务'}


class HttpCompatibleASRProvider(ASRProvider):
    """Calls a local Qwen3-ASR HTTP server or any OpenAI-compatible /v1/audio/transcriptions endpoint."""

    def __init__(self, *, base_url: str, model: str, api_key: str = '', timeout: int = 60) -> None:
        raw = base_url.rstrip('/')
        self.base_url = raw[:-3] if raw.endswith('/v1') else raw
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self._opener = build_opener(ProxyHandler({})) if '127.0.0.1' in self.base_url or 'localhost' in self.base_url else build_opener()

    def transcribe(self, audio_path: Path) -> ASRResult:
        if not self.base_url:
            raise ProviderUnavailableError('未配置 ASR 服务地址')
        boundary = f'----SpeakLabBoundary{uuid.uuid4().hex}'
        audio_bytes = audio_path.read_bytes()
        filename = audio_path.name
        mime = 'audio/wav' if filename.endswith('.wav') else 'audio/webm'

        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="model"\r\n\r\n{self.model}\r\n'.encode('utf-8'),
            f'--{boundary}\r\nContent-Disposition: form-data; name="language"\r\n\r\nen\r\n'.encode('utf-8'),
            (
                f'--{boundary}\r\n'
                f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                f'Content-Type: {mime}\r\n\r\n'
            ).encode('utf-8'),
            audio_bytes,
            f'\r\n--{boundary}--\r\n'.encode('utf-8'),
        ]
        body = b''.join(parts)
        headers = {'Content-Type': f'multipart/form-data; boundary={boundary}'}
        if self.api_key:
            headers['Authorization'] = f'Bearer {self.api_key}'

        req = Request(f'{self.base_url}/v1/audio/transcriptions', data=body, headers=headers, method='POST')
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                return ASRResult(text=str(data.get('text') or '').strip(), segments=data.get('segments'))
        except (URLError, OSError, ValueError) as exc:
            raise ProviderUnavailableError(f'无法连接 ASR 服务（{self.base_url}）：{exc}') from exc

    def align_bytes(self, audio_bytes: bytes, text: str, *, language: str = 'English', filename: str = 'chunk.wav') -> list[dict]:
        if not self.base_url:
            raise ProviderUnavailableError('未配置 ASR/对齐服务地址')
        boundary = f'----SpeakLabAlign{uuid.uuid4().hex}'
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="text"\r\n\r\n{text}\r\n'.encode('utf-8'),
            f'--{boundary}\r\nContent-Disposition: form-data; name="language"\r\n\r\n{language}\r\n'.encode('utf-8'),
            (
                f'--{boundary}\r\n'
                f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                f'Content-Type: audio/wav\r\n\r\n'
            ).encode('utf-8'),
            audio_bytes,
            f'\r\n--{boundary}--\r\n'.encode('utf-8'),
        ]
        body = b''.join(parts)
        headers = {'Content-Type': f'multipart/form-data; boundary={boundary}'}
        if self.api_key:
            headers['Authorization'] = f'Bearer {self.api_key}'
        req = Request(f'{self.base_url}/v1/audio/align', data=body, headers=headers, method='POST')
        try:
            with self._opener.open(req, timeout=max(self.timeout, 120)) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                return list(data.get('items') or [])
        except (URLError, OSError, ValueError) as exc:
            raise ProviderUnavailableError(f'无法连接对齐服务（{self.base_url}）：{exc}') from exc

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
