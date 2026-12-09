"""Managed local HTTP inference process launcher and live monitor for SpeakLab TTS/ASR."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import threading
import time

from ..core.paths import PROJECT_ROOT, resolve_portable_path, to_portable_path
from .providers import is_loopback_url

ROOT_DIR = PROJECT_ROOT
VALID_TARGETS = ('tts', 'asr')


def _parse_command(raw_cmd: str) -> list[str]:
    parts = shlex.split(raw_cmd, posix=(os.name != 'nt'))
    cleaned: list[str] = []
    for token in parts:
        if os.name == 'nt' and len(token) >= 2 and token[0] == token[-1] and token[0] in ('"', "'"):
            token = token[1:-1]
        if token:
            cleaned.append(token)
    return cleaned


def _resolve_python(target: str, explicit_path: str) -> str:
    candidate = explicit_path.strip()
    if candidate:
        resolved = resolve_portable_path(candidate, base=ROOT_DIR)
        if resolved.is_file():
            return str(resolved)
        found = shutil.which(candidate)
        if found:
            return found
        raise ValueError(f'指定的 Python 可执行文件不存在：{candidate}')

    env_key = f'SPEAKLAB_{target.upper()}_PYTHON'
    env_val = os.environ.get(env_key, '').strip()
    if env_val:
        resolved_env = resolve_portable_path(env_val, base=ROOT_DIR)
        if resolved_env.is_file():
            return str(resolved_env)

    venv_candidates = (
        [ROOT_DIR / '.venv-speaklab' / 'Scripts' / 'python.exe', ROOT_DIR / '.venv-speaklab' / 'bin' / 'python']
        if target == 'tts'
        else [ROOT_DIR / '.venv-speaklab-asr' / 'Scripts' / 'python.exe', ROOT_DIR / '.venv-speaklab-asr' / 'bin' / 'python']
    )
    for cand in venv_candidates:
        if cand.is_file():
            return str(cand)

    return sys.executable


def _read_log_tail(log_path: Path, max_lines: int = 35) -> str:
    if not log_path.is_file():
        return ''
    try:
        text = log_path.read_text(encoding='utf-8', errors='replace')
        lines = text.splitlines()
        return '\n'.join(lines[-max_lines:])
    except OSError:
        return ''


def _kill_process_tree(popen: subprocess.Popen) -> None:
    if popen.poll() is not None:
        return
    if os.name == 'nt':
        try:
            subprocess.run(
                ['taskkill.exe', '/PID', str(popen.pid), '/T', '/F'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        except Exception:
            pass
    if popen.poll() is None:
        try:
            popen.terminate()
            popen.wait(timeout=3)
        except Exception:
            try:
                popen.kill()
            except Exception:
                pass


@dataclass
class _ManagedProcess:
    target: str
    popen: subprocess.Popen
    log_path: Path
    command_preview: str
    started_at: int
    port: int


class LocalModelProcessManager:
    """Starts, stops, and monitors local TTS/ASR inference HTTP servers."""

    def __init__(self, logs_dir: Path) -> None:
        self.logs_dir = logs_dir
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._procs: dict[str, _ManagedProcess] = {}
        self._last_errors: dict[str, str] = {}

    def _log_path(self, target: str) -> Path:
        return self.logs_dir / f'speaklab-{target}.log'

    def get_status(self, target: str, cfg: dict, health_info: dict) -> dict:
        if target not in VALID_TARGETS:
            raise ValueError(f'不支持的模型类型：{target}')
        provider = str(cfg.get('provider') or 'disabled')
        base_url = str(cfg.get('base_url') or '')
        is_local, _, port = is_loopback_url(base_url)
        log_path = self._log_path(target)

        with self._lock:
            proc = self._procs.get(target)
            exit_code = proc.popen.poll() if proc else None
            alive = proc is not None and exit_code is None
            pid = proc.popen.pid if alive and proc else None
            started_at = proc.started_at if proc else None
            command_preview = proc.command_preview if proc else ''
            last_error = self._last_errors.get(target, '')

        health_ok = bool(health_info.get('ok'))
        if provider == 'disabled':
            state = 'disabled'
        elif alive:
            state = 'running' if health_ok else 'starting'
        elif health_ok:
            state = 'running'
        elif proc is not None and exit_code not in (None, 0):
            state = 'error'
        elif last_error:
            state = 'error'
        else:
            state = 'stopped'

        return {
            'target': target,
            'provider': provider,
            'model': str(cfg.get('model') or ''),
            'base_url': base_url,
            'is_local': is_local,
            'port': port,
            'state': state,
            'managed': alive,
            'external': bool(health_ok and not alive),
            'pid': pid,
            'exit_code': exit_code,
            'started_at': started_at,
            'command_preview': command_preview,
            'health': health_info,
            'log_path': to_portable_path(log_path, base=ROOT_DIR),
            'log_tail': _read_log_tail(log_path),
            'error': last_error,
        }

    def start(self, target: str, cfg: dict, health_info: dict) -> dict:
        if target not in VALID_TARGETS:
            raise ValueError(f'不支持的模型类型：{target}')
        if cfg.get('provider') != 'http_compatible':
            raise ValueError('当前运行方式为禁用状态，请先切换为 HTTP API 模式并保存后再启动')

        base_url = str(cfg.get('base_url') or '')
        is_local, host, port = is_loopback_url(base_url)
        if not is_local or not port:
            raise ValueError('仅支持启动本机（127.0.0.1 / localhost）服务地址的本地模型')

        if health_info.get('ok'):
            status = self.get_status(target, cfg, health_info)
            status['already_running'] = True
            return status

        with self._lock:
            existing = self._procs.get(target)
            if existing and existing.popen.poll() is None:
                status = self.get_status(target, cfg, health_info)
                status['already_running'] = True
                return status

        launch_mode = str(cfg.get('launch_mode') or 'builtin')
        if launch_mode == 'custom':
            raw_cmd = str(cfg.get('custom_command') or '').strip()
            if not raw_cmd:
                raise ValueError('自定义启动模式下请先填写启动命令')
            cmd = _parse_command(raw_cmd)
            if not cmd:
                raise ValueError('自定义启动命令解析为空')
        else:
            py_exe = _resolve_python(target, str(cfg.get('python_path') or ''))
            raw_model_path = str(cfg.get('model_path') or '').strip()
            if raw_model_path:
                resolved_model = resolve_portable_path(raw_model_path, base=ROOT_DIR)
                model_arg = str(resolved_model) if resolved_model.exists() else raw_model_path
            else:
                model_arg = str(cfg.get('model') or '').strip()
            if not model_arg:
                model_arg = 'kokoro' if target == 'tts' else 'Qwen3-ASR-0.6B'
            cmd = [
                py_exe,
                '-u',
                '-m',
                'exam_workbench.speaklab.local_server',
                '--role',
                target,
                '--host',
                host or '127.0.0.1',
                '--port',
                str(port),
                '--model',
                model_arg,
                '--device',
                str(cfg.get('device') or 'cuda:0'),
                '--dtype',
                str(cfg.get('dtype') or 'bfloat16'),
            ]
            if target == 'tts':
                cmd.extend(['--voice', str(cfg.get('voice') or 'bf_emma')])
            parent_health_url = os.environ.get('EXAM_WORKBENCH_HEALTH_URL', '').strip()
            if parent_health_url:
                cmd.extend([
                    '--parent-health-url',
                    parent_health_url,
                    '--parent-check-interval',
                    '5',
                    '--parent-miss-limit',
                    '3',
                ])

        log_path = self._log_path(target)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env.setdefault('PYTHONIOENCODING', 'utf-8')
        env['PYTHONUNBUFFERED'] = '1'
        existing_pp = env.get('PYTHONPATH', '').strip()
        env['PYTHONPATH'] = f'{ROOT_DIR}{os.pathsep}{existing_pp}' if existing_pp else str(ROOT_DIR)

        creationflags = 0
        if os.name == 'nt':
            creationflags = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0) | getattr(subprocess, 'CREATE_NO_WINDOW', 0)

        log_handle = log_path.open('w', encoding='utf-8')
        try:
            popen = subprocess.Popen(
                cmd,
                cwd=str(ROOT_DIR),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )
        except OSError as exc:
            log_handle.close()
            with self._lock:
                self._last_errors[target] = f'启动进程失败：{exc}'
            raise ValueError(f'启动本地模型进程失败：{exc}') from exc
        finally:
            try:
                log_handle.close()
            except OSError:
                pass

        with self._lock:
            self._last_errors.pop(target, None)
            self._procs[target] = _ManagedProcess(
                target=target,
                popen=popen,
                log_path=log_path,
                command_preview=' '.join(cmd),
                started_at=int(time.time() * 1000),
                port=port,
            )

        status = self.get_status(target, cfg, health_info)
        status['already_running'] = False
        return status

    def stop(self, target: str) -> dict:
        if target not in VALID_TARGETS:
            raise ValueError(f'不支持的模型类型：{target}')
        with self._lock:
            proc = self._procs.get(target)
        if proc and proc.popen.poll() is None:
            _kill_process_tree(proc.popen)
            stopped_managed = True
        else:
            stopped_managed = False
        with self._lock:
            self._last_errors.pop(target, None)
            self._procs.pop(target, None)
        return {'target': target, 'stopped': stopped_managed}

    def shutdown(self) -> None:
        with self._lock:
            targets = list(self._procs.keys())
        for t in targets:
            try:
                self.stop(t)
            except Exception:
                pass
