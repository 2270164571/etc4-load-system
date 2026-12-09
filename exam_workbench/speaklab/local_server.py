"""Standalone OpenAI-compatible HTTP inference server for SpeakLab local TTS & ASR models."""
from __future__ import annotations

import argparse
import io
import os
from pathlib import Path
import signal
import struct
import sys
import tempfile
import threading
from urllib.request import ProxyHandler, build_opener
import wave

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
import uvicorn


class SpeechSynthesisRequest(BaseModel):
    model: str = ''
    input: str
    voice: str = 'default'
    response_format: str = 'wav'
    instruct: str = ''
    speed: float = 1.0


DEFAULT_TTS_INSTRUCT = (
    'Read in a completely flat, neutral, unemotional tone at a steady, uniform pace, '
    'like a calm automated narrator.'
)
DEFAULT_TTS_GEN_KWARGS = {
    'do_sample': True,
    'temperature': 0.35,
    'top_p': 0.8,
    'top_k': 20,
    'repetition_penalty': 1.05,
}


def _make_silence_wav(duration_sec: float = 0.25, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    n_samples = max(1, int(duration_sec * rate))
    with wave.open(buf, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(struct.pack(f'<{n_samples}h', *([0] * n_samples)))
    return buf.getvalue()


def _audio_array_to_wav(audio, sample_rate: int) -> bytes:
    import numpy as np

    arr = np.asarray(audio, dtype=np.float32).squeeze()
    arr = np.clip(arr, -1.0, 1.0)
    pcm = (arr * 32767.0).astype('<i2')
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def _load_tts_backend(model_id: str, device: str, dtype: str, default_voice: str, mock: bool):
    if mock:
        print(f'[SpeakLab TTS] Mock mode active for {model_id}', flush=True)
        return lambda text, voice, instruct='', speed=1.0: _make_silence_wav(min(2.0, max(0.2, len(text) * 0.03)))

    # 1. Try Kokoro-82M (kokoro KPipeline)
    try:
        import shutil
        import numpy as np
        try:
            import espeakng_loader
            from phonemizer.backend.espeak.wrapper import EspeakWrapper

            src_espeak = Path(espeakng_loader.get_data_path())
            if not str(src_espeak).isascii():
                dst_espeak = Path(os.environ.get('LOCALAPPDATA') or tempfile.gettempdir()) / 'speaklab-espeak-ng-data'
                if not dst_espeak.exists():
                    shutil.copytree(src_espeak, dst_espeak)
                espeak_data = str(dst_espeak)
            else:
                espeak_data = str(src_espeak)
            os.environ['ESPEAK_DATA_PATH'] = espeak_data
            EspeakWrapper.set_data_path(espeak_data)
        except Exception:
            pass
        from kokoro import KPipeline

        resolved_default = default_voice if default_voice and default_voice != 'default' else 'bf_emma'
        lang_code = resolved_default[0] if len(resolved_default) >= 2 and resolved_default[1] in ('f', 'm') else 'a'
        pipe_device = None if device in ('', 'auto') else device
        print(f'[SpeakLab TTS] Loading Kokoro-82M KPipeline (lang={lang_code}, device={pipe_device})...', flush=True)
        pipelines: dict[str, KPipeline] = {
            lang_code: KPipeline(lang_code=lang_code, repo_id='hexgrad/Kokoro-82M', device=pipe_device),
        }

        def _synth_kokoro(text: str, voice: str, _instruct: str = '', speed: float = 1.0) -> bytes:
            chosen = voice if voice and voice != 'default' else resolved_default
            v_lang = chosen[0] if len(chosen) >= 2 and chosen[1] in ('f', 'm') else 'a'
            if v_lang not in pipelines:
                pipelines[v_lang] = KPipeline(lang_code=v_lang, repo_id='hexgrad/Kokoro-82M', device=pipe_device)
            safe_speed = max(0.5, min(2.0, float(speed or 1.0)))
            chunks = [audio for _, _, audio in pipelines[v_lang](text, voice=chosen, speed=safe_speed)]
            if not chunks:
                return _make_silence_wav(0.25, 24000)
            merged = np.concatenate([np.asarray(c, dtype=np.float32) for c in chunks])
            return _audio_array_to_wav(merged, 24000)

        print('[SpeakLab TTS] Kokoro-82M ready.', flush=True)
        return _synth_kokoro
    except ImportError:
        pass

    # 2. Try official Qwen3-TTS package (qwen_tts)
    try:
        import torch
        from qwen_tts import Qwen3TTSModel

        torch_dtype = getattr(torch, dtype, torch.bfloat16) if dtype != 'auto' else 'auto'
        print(f'[SpeakLab TTS] Loading Qwen3TTSModel: {model_id} ({device}, {dtype})...', flush=True)
        model = Qwen3TTSModel.from_pretrained(model_id, device_map=device, dtype=torch_dtype)

        def _synth(text: str, voice: str, instruct: str = '', _speed: float = 1.0) -> bytes:
            speaker = voice if voice and voice != 'default' else (default_voice if default_voice != 'default' else 'Vivian')
            effective_instruct = (instruct or '').strip() or DEFAULT_TTS_INSTRUCT
            if hasattr(model, 'generate_custom_voice'):
                wavs, sr = model.generate_custom_voice(
                    text=text,
                    language='English',
                    speaker=speaker,
                    instruct=effective_instruct,
                    **DEFAULT_TTS_GEN_KWARGS,
                )
            else:
                wavs, sr = model.generate(text=text)
            return _audio_array_to_wav(wavs[0], sr)

        print('[SpeakLab TTS] Qwen3TTSModel ready.', flush=True)
        return _synth
    except ImportError:
        pass

    # 2. Fallback: HuggingFace transformers text-to-speech pipeline
    try:
        import torch
        from transformers import pipeline

        torch_dtype = getattr(torch, dtype, torch.float16) if dtype != 'auto' else 'auto'
        print(f'[SpeakLab TTS] Loading transformers TTS pipeline: {model_id} ({device})...', flush=True)
        tts_pipe = pipeline('text-to-speech', model=model_id, device=device, torch_dtype=torch_dtype)

        def _synth_pipe(text: str, _voice: str, _instruct: str = '', _speed: float = 1.0) -> bytes:
            out = tts_pipe(text)
            return _audio_array_to_wav(out['audio'], int(out['sampling_rate']))

        print('[SpeakLab TTS] Transformers TTS pipeline ready.', flush=True)
        return _synth_pipe
    except ImportError as exc:
        raise RuntimeError(
            '当前 Python 环境缺少本地 TTS 推理依赖（未找到 kokoro、qwen_tts 或 transformers）。\n'
            '推荐使用 Docker 启动 kokoro-fastapi，或在 Python 环境中安装 kokoro>=0.9.4，'
            '也可在「设置与媒体 -> 本地启动配置 -> 自定义启动命令」中配置启动命令。'
        ) from exc


def _load_asr_backend(model_id: str, device: str, dtype: str, mock: bool):
    if mock:
        print(f'[SpeakLab ASR] Mock mode active for {model_id}', flush=True)
        return lambda _audio_path: 'mock transcription ready'

    # 1. Try official Qwen3-ASR package (qwen_asr)
    try:
        import torch
        try:
            import nagisa  # noqa: F401
        except RuntimeError:
            # dynet/nagisa (only used for Japanese forced alignment) fails to open
            # its C++ model file when the venv path contains non-ASCII characters on Windows.
            import types

            sys.modules.setdefault('nagisa', types.ModuleType('nagisa'))
        from qwen_asr import Qwen3ASRModel

        torch_dtype = getattr(torch, dtype, torch.bfloat16) if dtype != 'auto' else 'auto'
        print(f'[SpeakLab ASR] Loading Qwen3ASRModel: {model_id} ({device}, {dtype})...', flush=True)
        model = Qwen3ASRModel.from_pretrained(model_id, dtype=torch_dtype, device_map=device)

        def _transcribe(audio_path: Path) -> str:
            results = model.transcribe(audio=str(audio_path), language='English')
            if isinstance(results, list) and results:
                first = results[0]
                return str(getattr(first, 'text', first) or '').strip()
            return str(getattr(results, 'text', results) or '').strip()

        print('[SpeakLab ASR] Qwen3ASRModel ready.', flush=True)
        return _transcribe
    except ImportError:
        pass

    # 2. Try faster-whisper
    try:
        from faster_whisper import WhisperModel

        dev = 'cuda' if 'cuda' in device else 'cpu'
        compute = 'float16' if dev == 'cuda' else 'int8'
        print(f'[SpeakLab ASR] Loading faster-whisper: {model_id} ({dev}, {compute})...', flush=True)
        fw = WhisperModel(model_id, device=dev, compute_type=compute)

        def _transcribe_fw(audio_path: Path) -> str:
            segments, _ = fw.transcribe(str(audio_path), language='en')
            return ' '.join(seg.text.strip() for seg in segments if seg.text).strip()

        print('[SpeakLab ASR] faster-whisper ready.', flush=True)
        return _transcribe_fw
    except ImportError:
        pass

    # 3. Fallback: HuggingFace transformers ASR pipeline
    try:
        import torch
        from transformers import pipeline

        torch_dtype = getattr(torch, dtype, torch.float16) if dtype != 'auto' else 'auto'
        print(f'[SpeakLab ASR] Loading transformers ASR pipeline: {model_id} ({device})...', flush=True)
        asr_pipe = pipeline('automatic-speech-recognition', model=model_id, device=device, torch_dtype=torch_dtype)

        def _transcribe_hf(audio_path: Path) -> str:
            out = asr_pipe(str(audio_path))
            return str(out.get('text') or '').strip() if isinstance(out, dict) else str(out).strip()

        print('[SpeakLab ASR] Transformers ASR pipeline ready.', flush=True)
        return _transcribe_hf
    except ImportError as exc:
        raise RuntimeError(
            '当前 Python 环境缺少本地 STT/ASR 推理依赖（未找到 qwen_asr、faster_whisper 或 transformers）。\n'
            '请安装 qwen-asr / faster-whisper，或在「设置与媒体 -> 本地启动配置 -> Python 环境路径」'
            '中指定已安装推理环境的 Python.exe，或切换为「自定义启动命令」。'
        ) from exc


def create_local_model_app(
    *,
    role: str,
    model_id: str,
    device: str = 'cuda:0',
    dtype: str = 'bfloat16',
    voice: str = 'default',
    mock: bool = False,
) -> FastAPI:
    app = FastAPI(title=f'SpeakLab Local {role.upper()} Server')
    synth_fn = _load_tts_backend(model_id, device, dtype, voice, mock) if role == 'tts' else None
    asr_fn = _load_asr_backend(model_id, device, dtype, mock) if role == 'asr' else None

    @app.get('/health')
    def health():
        return {'status': 'ok', 'role': role, 'model': model_id}

    @app.get('/v1/models')
    def list_models():
        return {'object': 'list', 'data': [{'id': model_id, 'object': 'model'}]}

    if role == 'tts':
        @app.post('/v1/audio/speech')
        def speech(req: SpeechSynthesisRequest):
            assert synth_fn is not None
            try:
                wav_bytes = synth_fn(req.input, req.voice, req.instruct, req.speed)
                return Response(content=wav_bytes, media_type='audio/wav')
            except Exception as exc:
                raise HTTPException(500, f'TTS 合成失败：{exc}') from exc
    else:
        @app.post('/v1/audio/transcriptions')
        async def transcriptions(
            file: UploadFile = File(...),
            model: str = Form(default=''),
            language: str = Form(default='en'),
        ):
            assert asr_fn is not None
            suffix = Path(file.filename or 'audio.webm').suffix or '.webm'
            data = await file.read()
            tmp_path: Path | None = None
            from ..core.paths import ensure_data_dirs

            tmp_dir = ensure_data_dirs()['speaklab_tmp']
            try:
                with tempfile.NamedTemporaryFile(dir=tmp_dir, delete=False, suffix=suffix) as tmp:
                    tmp.write(data)
                    tmp_path = Path(tmp.name)
                text = asr_fn(tmp_path)
                return {'text': text, 'model': model or model_id, 'language': language}
            except Exception as exc:
                raise HTTPException(500, f'ASR 识别失败：{exc}') from exc
            finally:
                if tmp_path and tmp_path.exists():
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass

        aligner_holder: dict[str, object] = {}
        aligner_lock = threading.Lock()

        def _get_aligner():
            if 'model' in aligner_holder:
                return aligner_holder['model']
            with aligner_lock:
                if 'model' in aligner_holder:
                    return aligner_holder['model']
                import torch
                try:
                    import nagisa  # noqa: F401
                except RuntimeError:
                    import types

                    sys.modules.setdefault('nagisa', types.ModuleType('nagisa'))
                from qwen_asr import Qwen3ForcedAligner

                from ..core.paths import get_data_dir

                default_local = get_data_dir() / 'models' / 'Qwen3-ForcedAligner-0.6B'
                aligner_id = os.environ.get('SPEAKLAB_ALIGNER_MODEL', '').strip() or (
                    str(default_local) if default_local.is_dir() else 'Qwen/Qwen3-ForcedAligner-0.6B'
                )
                torch_dtype = getattr(torch, dtype, torch.bfloat16) if dtype != 'auto' else 'auto'
                print(f'[SpeakLab Align] Loading Qwen3ForcedAligner: {aligner_id} ({device}, {dtype})...', flush=True)
                aligner = Qwen3ForcedAligner.from_pretrained(aligner_id, dtype=torch_dtype, device_map=device)
                aligner_holder['model'] = aligner
                print('[SpeakLab Align] Qwen3ForcedAligner ready.', flush=True)
                return aligner

        @app.post('/v1/audio/align')
        async def align_audio(
            file: UploadFile = File(...),
            text: str = Form(...),
            language: str = Form(default='English'),
        ):
            suffix = Path(file.filename or 'audio.wav').suffix or '.wav'
            data = await file.read()
            tmp_path: Path | None = None
            from ..core.paths import ensure_data_dirs

            tmp_dir = ensure_data_dirs()['speaklab_tmp']
            try:
                with tempfile.NamedTemporaryFile(dir=tmp_dir, delete=False, suffix=suffix) as tmp:
                    tmp.write(data)
                    tmp_path = Path(tmp.name)
                aligner = _get_aligner()
                results = aligner.align(audio=str(tmp_path), text=text, language=language)
                first = results[0] if isinstance(results, list) and results else results
                items = [
                    {
                        'text': str(getattr(item, 'text', '')),
                        'start_time': float(getattr(item, 'start_time', 0.0)),
                        'end_time': float(getattr(item, 'end_time', 0.0)),
                    }
                    for item in (first or [])
                ]
                return {'items': items}
            except Exception as exc:
                raise HTTPException(500, f'强制对齐失败：{exc}') from exc
            finally:
                if tmp_path and tmp_path.exists():
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass

    return app


def _start_parent_watchdog(
    server: uvicorn.Server,
    *,
    role: str,
    health_url: str,
    interval: float,
    miss_limit: int,
) -> threading.Event:
    """Poll the parent workbench health endpoint and exit gracefully if it disappears."""
    stop_event = threading.Event()
    opener = build_opener(ProxyHandler({}))

    def _watch() -> None:
        misses = 0
        while not stop_event.wait(interval):
            try:
                with opener.open(health_url, timeout=2.0) as resp:
                    if 200 <= getattr(resp, 'status', 200) < 300:
                        misses = 0
                        continue
            except Exception:
                pass
            misses += 1
            if misses >= miss_limit:
                print(
                    f'[SpeakLab {role.upper()}] 主服务连续 {misses} 次无响应，正在优雅退出...',
                    flush=True,
                )
                server.should_exit = True
                try:
                    signal.raise_signal(signal.SIGTERM)
                except Exception:
                    pass
                return

    threading.Thread(target=_watch, name=f'speaklab-{role}-watchdog', daemon=True).start()
    return stop_event


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='SpeakLab 本地 TTS/ASR 推理 HTTP 服务')
    parser.add_argument('--role', choices=['tts', 'asr'], required=True)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--model', required=True)
    parser.add_argument('--device', default='cuda:0')
    parser.add_argument('--dtype', default='bfloat16')
    parser.add_argument('--voice', default='default')
    parser.add_argument('--mock', action='store_true')
    parser.add_argument('--parent-health-url', default='')
    parser.add_argument('--parent-check-interval', type=float, default=5.0)
    parser.add_argument('--parent-miss-limit', type=int, default=3)
    args = parser.parse_args(argv)

    try:
        mock_mode = bool(args.mock or os.environ.get('SPEAKLAB_MOCK_LOCAL_SERVER') == '1')
        app = create_local_model_app(
            role=args.role,
            model_id=args.model,
            device=args.device,
            dtype=args.dtype,
            voice=args.voice,
            mock=mock_mode,
        )
    except Exception as exc:
        print(f'[SpeakLab {args.role.upper()}] 启动失败：\n{exc}', file=sys.stderr, flush=True)
        return 1

    config = uvicorn.Config(app, host=args.host, port=args.port, log_level='info')
    server = uvicorn.Server(config)
    stop_event: threading.Event | None = None
    if args.parent_health_url.strip():
        stop_event = _start_parent_watchdog(
            server,
            role=args.role,
            health_url=args.parent_health_url.strip(),
            interval=max(1.0, float(args.parent_check_interval)),
            miss_limit=max(1, int(args.parent_miss_limit)),
        )
    try:
        server.run()
    finally:
        if stop_event is not None:
            stop_event.set()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
