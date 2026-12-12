"""Detection, configuration, and API connectivity helpers for PDF recognition models."""
from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import ProxyHandler, Request, build_opener, urlopen

from .core.config_store import WorkbenchConfigStore
from .core.io import read_json, write_json

VALID_MODES = ('builtin', 'local', 'remote_api')
VALID_LOCAL_ENGINES = ('mineru', 'marker')


def _default_pdf_models_config() -> dict[str, Any]:
    return {
        'mode': 'builtin',
        'local_engine': 'mineru',
        'python_executable': '',
        'base_url': '',
        'model': 'mineru',
        'timeout': 120,
        'api_key': '',
    }


def _normalize_timeout(value: Any, default: int = 120) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(10, min(600, parsed))


def read_pdf_models_config(store: WorkbenchConfigStore) -> dict[str, Any]:
    path = store.config_dir / 'pdf_models.json'
    base = _default_pdf_models_config()
    if path.is_file():
        try:
            saved = read_json(path)
            if isinstance(saved, dict):
                if saved.get('mode') in VALID_MODES:
                    base['mode'] = str(saved['mode'])
                if saved.get('local_engine') in VALID_LOCAL_ENGINES:
                    base['local_engine'] = str(saved['local_engine'])
                if saved.get('python_executable') is not None:
                    base['python_executable'] = str(saved['python_executable']).strip()
                if saved.get('base_url') is not None:
                    base['base_url'] = str(saved['base_url']).strip()
                if saved.get('model') is not None:
                    base['model'] = str(saved['model']).strip()
                if saved.get('timeout') is not None:
                    base['timeout'] = _normalize_timeout(saved['timeout'])
                if saved.get('api_key') is not None:
                    base['api_key'] = str(saved['api_key']).strip()
        except Exception:
            pass
    return base


def write_pdf_models_config(store: WorkbenchConfigStore, payload: dict[str, Any]) -> dict[str, Any]:
    cur = read_pdf_models_config(store)
    if 'mode' in payload and payload['mode'] is not None:
        mode = str(payload['mode']).strip()
        if mode not in VALID_MODES:
            raise ValueError(f'不支持的 PDF 识别模式：{mode}')
        cur['mode'] = mode
    if 'local_engine' in payload and payload['local_engine'] is not None:
        engine = str(payload['local_engine']).strip()
        if engine not in VALID_LOCAL_ENGINES:
            raise ValueError(f'不支持的本地 PDF 解析引擎：{engine}')
        cur['local_engine'] = engine
    if 'python_executable' in payload and payload['python_executable'] is not None:
        cur['python_executable'] = str(payload['python_executable']).strip()
    if 'base_url' in payload and payload['base_url'] is not None:
        cur['base_url'] = str(payload['base_url']).strip()
    if 'model' in payload and payload['model'] is not None:
        cur['model'] = str(payload['model']).strip()
    if 'timeout' in payload and payload['timeout'] is not None:
        cur['timeout'] = _normalize_timeout(payload['timeout'])
    if payload.get('clear_key'):
        cur['api_key'] = ''
    elif 'api_key' in payload and payload['api_key'] is not None:
        new_key = str(payload['api_key']).strip()
        if new_key:
            cur['api_key'] = new_key
    write_json(store.config_dir / 'pdf_models.json', cur)
    return cur


def _resolve_python_executable(configured: str) -> tuple[Path | None, str]:
    raw = str(configured or '').strip()
    if not raw:
        return Path(sys.executable), ''
    cand = Path(raw).expanduser()
    if cand.is_file():
        return cand.resolve(), ''
    found = shutil.which(raw)
    if found:
        return Path(found).resolve(), ''
    return None, f'指定的 Python 解释器不存在：{raw}'


def _find_mineru_cli_near_python(python_exe: Path) -> Path | None:
    for name in ('mineru-kit.exe', 'mineru-kit', 'mineru.exe', 'mineru'):
        cand = python_exe.parent / name
        if cand.is_file():
            return cand
    return None


def _build_engine_status(
    *,
    name: str,
    desc: str,
    pkg_hint: str,
    available: bool,
    version: str,
    prefix: str,
) -> dict[str, Any]:
    if available:
        ver_text = f'（{version}）' if version else ''
        return {
            'available': True,
            'version': version,
            'message': f'已检测到 {name}{ver_text}，{desc}。',
        }
    return {
        'available': False,
        'version': '',
        'message': f'{prefix}未检测到 {pkg_hint}。',
    }


def _detect_in_current_python(python_exe: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    def _check_pkg(mod: str, dist: str) -> tuple[bool, str]:
        if importlib.util.find_spec(mod) is None:
            return False, ''
        try:
            return True, importlib.metadata.version(dist)
        except Exception:
            return True, 'installed'

    r_ok, r_ver = _check_pkg('rapidocr_onnxruntime', 'rapidocr-onnxruntime')
    m_ok, m_ver = _check_pkg('marker', 'marker-pdf')

    mu_ok, mu_ver = _check_pkg('mineru', 'mineru')
    if not mu_ok:
        mu_ok, mu_ver = _check_pkg('magic_pdf', 'magic-pdf')
    if not mu_ok:
        cli = _find_mineru_cli_near_python(python_exe)
        if cli is not None:
            mu_ok, mu_ver = True, cli.name

    return (
        _build_engine_status(
            name='RapidOCR',
            desc='可用于区域文字与公式 OCR',
            pkg_hint='rapidocr-onnxruntime',
            available=r_ok,
            version=r_ver,
            prefix='当前 Python 环境',
        ),
        _build_engine_status(
            name='Marker',
            desc='可用于高精度 PDF 版面解析',
            pkg_hint='marker-pdf',
            available=m_ok,
            version=m_ver,
            prefix='当前 Python 环境',
        ),
        _build_engine_status(
            name='MinerU',
            desc='可用于版面结构化与深度 OCR 提取',
            pkg_hint='mineru / magic-pdf / mineru-kit',
            available=mu_ok,
            version=mu_ver,
            prefix='当前 Python 环境',
        ),
    )


_PROBE_SCRIPT = """
import importlib.metadata, importlib.util, json, pathlib, sys
def check(mod, dist):
    if importlib.util.find_spec(mod) is None:
        return {"available": False, "version": ""}
    try:
        ver = importlib.metadata.version(dist)
    except Exception:
        ver = "installed"
    return {"available": True, "version": ver}

mu = check("mineru", "mineru")
if not mu["available"]:
    mu = check("magic_pdf", "magic-pdf")
if not mu["available"]:
    py_dir = pathlib.Path(sys.executable).parent
    for name in ("mineru-kit.exe", "mineru-kit", "mineru.exe", "mineru"):
        if (py_dir / name).is_file():
            mu = {"available": True, "version": name}
            break

print(json.dumps({
    "rapidocr": check("rapidocr_onnxruntime", "rapidocr-onnxruntime"),
    "marker": check("marker", "marker-pdf"),
    "mineru": mu,
}))
""".strip()


def _detect_via_subprocess(python_exe: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    try:
        proc = subprocess.run(
            [str(python_exe), '-c', _PROBE_SCRIPT],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or f'exit {proc.returncode}').strip().splitlines()[-1][:120]
            msg = f'执行 Python 检测失败：{err}'
            err_item = {'available': False, 'version': '', 'message': msg}
            return err_item, dict(err_item), dict(err_item)
        data = json.loads((proc.stdout or '{}').strip())
        r_info = data.get('rapidocr') or {}
        m_info = data.get('marker') or {}
        mu_info = data.get('mineru') or {}
        return (
            _build_engine_status(
                name='RapidOCR',
                desc='可用于区域文字与公式 OCR',
                pkg_hint='rapidocr-onnxruntime',
                available=bool(r_info.get('available')),
                version=str(r_info.get('version') or ''),
                prefix='指定 Python 环境',
            ),
            _build_engine_status(
                name='Marker',
                desc='可用于高精度 PDF 版面解析',
                pkg_hint='marker-pdf',
                available=bool(m_info.get('available')),
                version=str(m_info.get('version') or ''),
                prefix='指定 Python 环境',
            ),
            _build_engine_status(
                name='MinerU',
                desc='可用于版面结构化与深度 OCR 提取',
                pkg_hint='mineru / magic-pdf / mineru-kit',
                available=bool(mu_info.get('available')),
                version=str(mu_info.get('version') or ''),
                prefix='指定 Python 环境',
            ),
        )
    except Exception as exc:
        msg = f'检测指定 Python 环境失败：{exc}'
        err_item = {'available': False, 'version': '', 'message': msg}
        return err_item, dict(err_item), dict(err_item)


def get_pdf_models_status(store: WorkbenchConfigStore) -> dict[str, Any]:
    cfg = read_pdf_models_config(store)
    configured = cfg['python_executable']
    python_exe, err = _resolve_python_executable(configured)
    if python_exe is None:
        err_item = {'available': False, 'version': '', 'message': err}
        rapid, marker, mineru = err_item, dict(err_item), dict(err_item)
        resolved_python = ''
    elif not configured or os.path.normcase(str(python_exe)) == os.path.normcase(str(Path(sys.executable).resolve())):
        rapid, marker, mineru = _detect_in_current_python(python_exe)
        resolved_python = '内置运行时（已打包）' if getattr(sys, 'frozen', False) else str(python_exe)
    else:
        rapid, marker, mineru = _detect_via_subprocess(python_exe)
        resolved_python = str(python_exe)

    return {
        'config': {
            'mode': cfg['mode'],
            'local_engine': cfg['local_engine'],
            'python_executable': configured,
            'base_url': cfg['base_url'],
            'model': cfg['model'],
            'timeout': cfg['timeout'],
            'has_key': bool(cfg['api_key']),
        },
        'resolved_python': resolved_python,
        'rapidocr': rapid,
        'marker': marker,
        'mineru': mineru,
    }


def _is_loopback(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or '').lower()
    except Exception:
        return False
    return host in ('127.0.0.1', 'localhost', '0.0.0.0', '::1')


def test_pdf_model_api(store: WorkbenchConfigStore) -> dict[str, Any]:
    cfg = read_pdf_models_config(store)
    base_url = cfg['base_url'].strip().rstrip('/')
    if not base_url:
        return {'ok': False, 'latency_ms': None, 'status_code': None, 'message': '请先填写 PDF 识别 API 服务地址（Base URL）。'}
    parsed = urlparse(base_url)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        return {'ok': False, 'latency_ms': None, 'status_code': None, 'message': '服务地址格式无效，请以 http:// 或 https:// 开头。'}

    headers = {'Accept': 'application/json'}
    if cfg['api_key']:
        headers['Authorization'] = f"Bearer {cfg['api_key']}"

    timeout = min(15, max(3, int(cfg['timeout'])))
    candidates = [f'{base_url}/health', base_url]
    opener = build_opener(ProxyHandler({})) if _is_loopback(base_url) else None

    last_error = ''
    for target in candidates:
        req = Request(target, headers=headers, method='GET')
        started = time.perf_counter()
        try:
            resp = opener.open(req, timeout=timeout) if opener else urlopen(req, timeout=timeout)
            with resp:
                latency_ms = int((time.perf_counter() - started) * 1000)
                code = getattr(resp, 'status', 200)
                return {
                    'ok': True,
                    'latency_ms': latency_ms,
                    'status_code': code,
                    'message': f'接口连通正常（HTTP {code}，延迟 {latency_ms} ms）。',
                }
        except HTTPError as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            if exc.code in (401, 403):
                return {
                    'ok': False,
                    'latency_ms': latency_ms,
                    'status_code': exc.code,
                    'message': f'接口可达但鉴权失败（HTTP {exc.code}），请检查 API Key。',
                }
            if exc.code == 405 and target == base_url:
                return {
                    'ok': True,
                    'latency_ms': latency_ms,
                    'status_code': exc.code,
                    'message': f'接口服务可达（HTTP 405，仅接受 POST 请求，延迟 {latency_ms} ms）。',
                }
            last_error = f'HTTP {exc.code}'
        except URLError as exc:
            last_error = str(exc.reason or exc)
        except Exception as exc:
            last_error = str(exc)

    return {
        'ok': False,
        'latency_ms': None,
        'status_code': None,
        'message': f'无法连接到 PDF 识别 API：{last_error or "连接失败"}',
    }
