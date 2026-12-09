"""Pluggable provider factory and config helpers for SpeakLab."""
from __future__ import annotations

from urllib.parse import urlsplit

from ...llm_provider import sanitize_public_settings
from .asr_qwen import DisabledASRProvider, HttpCompatibleASRProvider
from .base import ASRProvider, TTSProvider
from .tts_qwen import DisabledTTSProvider, HttpCompatibleTTSProvider


def is_loopback_url(base_url: str) -> tuple[bool, str, int | None]:
    """Return (is_local, host, port) for an HTTP(S) base URL."""
    url = str(base_url or '').strip()
    if not url:
        return False, '', None
    parsed = urlsplit(url)
    host = (parsed.hostname or '').lower()
    if host not in ('127.0.0.1', 'localhost', '::1'):
        return False, host, parsed.port
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    return True, host, port


def _builtin_tts_model() -> dict:
    return {
        'id': 'builtin-kokoro',
        'name': 'Kokoro-82M（系统默认）',
        'builtin': True,
        'model': 'kokoro',
        'base_url': 'http://127.0.0.1:8880',
        'launch_mode': 'builtin',
        'python_path': '',
        'model_path': '',
        'custom_command': '',
        'device': 'cuda:0',
        'dtype': 'bfloat16',
    }


def _builtin_asr_model() -> dict:
    return {
        'id': 'builtin-qwen3-asr',
        'name': 'Qwen3-ASR-0.6B（系统默认）',
        'builtin': True,
        'model': 'Qwen3-ASR-0.6B',
        'base_url': 'http://127.0.0.1:8782',
        'launch_mode': 'builtin',
        'python_path': '',
        'model_path': '',
        'custom_command': '',
        'device': 'cuda:0',
        'dtype': 'bfloat16',
    }


def default_models_config() -> dict:
    return {
        'tts': {
            'provider': 'http_compatible',
            'word_mode': 'windows_sapi',
            'sentence_mode': 'local',
            'windows_voice': '',
            'active_local_model_id': 'builtin-kokoro',
            'local_models': [_builtin_tts_model()],
            'model': 'kokoro',
            'base_url': 'http://127.0.0.1:8880',
            'voice': 'bf_emma',
            'speed': 0.9,
            'instruct': '',
            'device': 'cuda:0',
            'dtype': 'bfloat16',
            'timeout': 60,
            'api_key': '',
            'launch_mode': 'builtin',
            'python_path': '',
            'model_path': '',
            'custom_command': '',
        },
        'asr': {
            'provider': 'http_compatible',
            'mode': 'local',
            'active_local_model_id': 'builtin-qwen3-asr',
            'local_models': [_builtin_asr_model()],
            'model': 'Qwen3-ASR-0.6B',
            'base_url': 'http://127.0.0.1:8782',
            'device': 'cuda:0',
            'dtype': 'bfloat16',
            'timeout': 60,
            'api_key': '',
            'launch_mode': 'builtin',
            'python_path': '',
            'model_path': '',
            'custom_command': '',
        },
        'llm_advice_enabled': False,
    }


def _validate_endpoint(section_name: str, cfg: dict) -> dict:
    provider = str(cfg.get('provider') or 'disabled')
    if provider not in ('http_compatible', 'disabled'):
        raise ValueError(f'{section_name} 提供方仅支持 http_compatible 或 disabled')
    url = str(cfg.get('base_url') or '').strip().rstrip('/')
    if provider == 'http_compatible' and url:
        parsed = urlsplit(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError(f'{section_name} 地址须为合法 HTTP(S) URL，不能包含账号密码')
    timeout = int(cfg.get('timeout', 60))
    if timeout < 5 or timeout > 300:
        raise ValueError(f'{section_name} 超时时间须在 5 到 300 秒之间')
    launch_mode = str(cfg.get('launch_mode') or 'builtin')
    if launch_mode not in ('builtin', 'custom'):
        raise ValueError(f'{section_name} 启动模式仅支持 builtin 或 custom')
    dtype = str(cfg.get('dtype') or 'bfloat16').strip() or 'bfloat16'
    if dtype not in ('bfloat16', 'float16', 'float32', 'auto'):
        raise ValueError(f'{section_name} 精度仅支持 bfloat16、float16、float32 或 auto')
    speed = cfg.get('speed', 0.9)
    try:
        speed_val = round(float(speed), 2)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'{section_name} 语速须为数字') from exc
    if speed_val < 0.5 or speed_val > 2.0:
        raise ValueError(f'{section_name} 语速须在 0.50 到 2.00 之间')
    return {
        **cfg,
        'provider': provider,
        'base_url': url,
        'model': str(cfg.get('model') or '').strip(),
        'instruct': str(cfg.get('instruct') or '').strip(),
        'speed': speed_val,
        'timeout': timeout,
        'device': str(cfg.get('device') or 'cuda:0').strip() or 'cuda:0',
        'dtype': dtype,
        'launch_mode': launch_mode,
        'python_path': str(cfg.get('python_path') or '').strip(),
        'model_path': str(cfg.get('model_path') or '').strip(),
        'custom_command': str(cfg.get('custom_command') or '').strip(),
    }


def _validate_local_models(section_name: str, raw_list: object, builtin_item: dict, active_id: str) -> tuple[list[dict], str, dict]:
    items: list[dict] = [dict(builtin_item)]
    seen_ids = {builtin_item['id']}
    if isinstance(raw_list, list):
        for idx, raw_item in enumerate(raw_list):
            if not isinstance(raw_item, dict):
                continue
            item_id = str(raw_item.get('id') or '').strip()
            if not item_id or item_id == builtin_item['id'] or item_id in seen_ids:
                continue
            seen_ids.add(item_id)
            name = str(raw_item.get('name') or f'自定义模型 {idx + 1}').strip()
            url = str(raw_item.get('base_url') or '').strip().rstrip('/')
            if url:
                parsed = urlsplit(url)
                if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
                    raise ValueError(f'{section_name} 本地模型「{name}」服务地址无效')
            launch_mode = str(raw_item.get('launch_mode') or 'builtin')
            if launch_mode not in ('builtin', 'custom'):
                launch_mode = 'builtin'
            dtype = str(raw_item.get('dtype') or 'bfloat16').strip() or 'bfloat16'
            if dtype not in ('bfloat16', 'float16', 'float32', 'auto'):
                dtype = 'bfloat16'
            items.append({
                'id': item_id,
                'name': name,
                'builtin': False,
                'model': str(raw_item.get('model') or '').strip(),
                'base_url': url or builtin_item['base_url'],
                'launch_mode': launch_mode,
                'python_path': str(raw_item.get('python_path') or '').strip(),
                'model_path': str(raw_item.get('model_path') or '').strip(),
                'custom_command': str(raw_item.get('custom_command') or '').strip(),
                'device': str(raw_item.get('device') or 'cuda:0').strip() or 'cuda:0',
                'dtype': dtype,
            })
    chosen = next((x for x in items if x['id'] == active_id), items[0])
    return items, chosen['id'], chosen


def _normalize_mode(val: object, valid: tuple[str, ...], default: str) -> str:
    s = str(val or default).strip()
    if s in ('local_default', 'local_custom'):
        s = 'local'
    return s if s in valid else default


def validate_models_config(raw: dict) -> dict:
    defaults = default_models_config()
    tts = _validate_endpoint('TTS', {**defaults['tts'], **(raw.get('tts') or {})})
    asr = _validate_endpoint('ASR', {**defaults['asr'], **(raw.get('asr') or {})})

    valid_tts_modes = ('windows_sapi', 'local', 'remote_api')
    tts['word_mode'] = _normalize_mode(tts.get('word_mode'), valid_tts_modes, 'windows_sapi')
    tts['sentence_mode'] = _normalize_mode(tts.get('sentence_mode'), valid_tts_modes, 'local')
    tts['windows_voice'] = str(tts.get('windows_voice') or '').strip()
    tts_models, tts_active_id, tts_active = _validate_local_models(
        'TTS',
        tts.get('local_models'),
        _builtin_tts_model(),
        str(tts.get('active_local_model_id') or 'builtin-kokoro'),
    )
    tts['local_models'] = tts_models
    tts['active_local_model_id'] = tts_active_id
    if 'local' in (tts['word_mode'], tts['sentence_mode']):
        for k in ('model', 'base_url', 'launch_mode', 'python_path', 'model_path', 'custom_command', 'device', 'dtype'):
            tts[k] = tts_active[k]

    valid_asr_modes = ('local', 'remote_api')
    asr['mode'] = _normalize_mode(asr.get('mode'), valid_asr_modes, 'local')
    asr_models, asr_active_id, asr_active = _validate_local_models(
        'ASR',
        asr.get('local_models'),
        _builtin_asr_model(),
        str(asr.get('active_local_model_id') or 'builtin-qwen3-asr'),
    )
    asr['local_models'] = asr_models
    asr['active_local_model_id'] = asr_active_id
    if asr['mode'] == 'local':
        for k in ('model', 'base_url', 'launch_mode', 'python_path', 'model_path', 'custom_command', 'device', 'dtype'):
            asr[k] = asr_active[k]

    return {
        'tts': tts,
        'asr': asr,
        'llm_advice_enabled': bool(raw.get('llm_advice_enabled', False)),
    }


def sanitize_models_config(cfg: dict) -> dict:
    return {
        'tts': sanitize_public_settings(cfg.get('tts') or {}),
        'asr': sanitize_public_settings(cfg.get('asr') or {}),
        'llm_advice_enabled': bool(cfg.get('llm_advice_enabled', False)),
    }


def build_tts_provider(cfg: dict, *, mode_override: str | None = None) -> TTSProvider:
    tts = cfg.get('tts') or {}
    defaults = default_models_config()['tts']
    mode = str(mode_override or tts.get('sentence_mode') or defaults['sentence_mode'])
    if mode == 'local':
        models = tts.get('local_models') or [_builtin_tts_model()]
        active_id = str(tts.get('active_local_model_id') or 'builtin-kokoro')
        chosen = next((m for m in models if m.get('id') == active_id), models[0])
        return HttpCompatibleTTSProvider(
            base_url=chosen.get('base_url') or defaults['base_url'],
            model=chosen.get('model') or defaults['model'],
            voice=tts.get('voice') or defaults['voice'],
            instruct=str(tts.get('instruct') or '').strip(),
            speed=float(tts.get('speed', 0.9)),
            api_key='',
            timeout=int(tts.get('timeout', 60)),
        )
    if tts.get('provider') == 'http_compatible' and tts.get('base_url'):
        return HttpCompatibleTTSProvider(
            base_url=tts['base_url'],
            model=tts.get('model') or 'kokoro',
            voice=tts.get('voice') or 'bf_emma',
            instruct=str(tts.get('instruct') or '').strip(),
            speed=float(tts.get('speed', 0.9)),
            api_key=tts.get('api_key') or '',
            timeout=int(tts.get('timeout', 60)),
        )
    return DisabledTTSProvider()


def build_asr_provider(cfg: dict) -> ASRProvider:
    asr = cfg.get('asr') or {}
    defaults = default_models_config()['asr']
    mode = str(asr.get('mode') or defaults['mode'])
    if mode == 'local':
        models = asr.get('local_models') or [_builtin_asr_model()]
        active_id = str(asr.get('active_local_model_id') or 'builtin-qwen3-asr')
        chosen = next((m for m in models if m.get('id') == active_id), models[0])
        return HttpCompatibleASRProvider(
            base_url=chosen.get('base_url') or defaults['base_url'],
            model=chosen.get('model') or defaults['model'],
            api_key='',
            timeout=int(asr.get('timeout', 60)),
        )
    if asr.get('provider') == 'http_compatible' and asr.get('base_url'):
        return HttpCompatibleASRProvider(
            base_url=asr['base_url'],
            model=asr.get('model') or 'Qwen3-ASR-0.6B',
            api_key=asr.get('api_key') or '',
            timeout=int(asr.get('timeout', 60)),
        )
    return DisabledASRProvider()
