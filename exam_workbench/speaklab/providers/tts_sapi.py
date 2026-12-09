"""Windows-native offline SAPI5 word audio synthesizer (no external TTS server required)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

from .base import ProviderUnavailableError

_PS_WORKER_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voices = $synth.GetInstalledVoices()
$enVoice = $voices | Where-Object { $_.VoiceInfo.Culture.Name -like 'en-GB*' } | Select-Object -First 1
if (-not $enVoice) {
  $enVoice = $voices | Where-Object { $_.VoiceInfo.Culture.Name -like 'en*' } | Select-Object -First 1
}
$selectedVoice = ''
if ($enVoice) {
  $synth.SelectVoice($enVoice.VoiceInfo.Name)
  $selectedVoice = [string]$enVoice.VoiceInfo.Name
} else {
  $selectedVoice = [string]$synth.Voice.Name
}
$voiceList = @($voices | ForEach-Object {
  $vi = $_.VoiceInfo
  @{
    name = [string]$vi.Name
    culture = [string]$vi.Culture.Name
    gender = [string]$vi.Gender
  }
})
$synth.Rate = -1
$synth.Volume = 100
$readyJson = @{ ready = $true; voice = $selectedVoice; voices = $voiceList } | ConvertTo-Json -Compress -Depth 4
[Console]::Out.WriteLine($readyJson)
[Console]::Out.Flush()

while (($line = [Console]::In.ReadLine()) -ne $null) {
  if ([string]::IsNullOrWhiteSpace($line)) { continue }
  try {
    $req = $line | ConvertFrom-Json
    $text = [string]$req.text
    $outPath = [string]$req.out
    $reqVoice = [string]$req.voice
    if ([string]::IsNullOrWhiteSpace($text) -or [string]::IsNullOrWhiteSpace($outPath)) {
      [Console]::Out.WriteLine('{"ok":false,"error":"empty text or path"}')
      [Console]::Out.Flush()
      continue
    }
    if (-not [string]::IsNullOrWhiteSpace($reqVoice) -and $reqVoice -ne $selectedVoice) {
      $synth.SelectVoice($reqVoice)
      $selectedVoice = $reqVoice
    }
    $synth.SetOutputToWaveFile($outPath)
    $synth.Speak($text)
    $synth.SetOutputToNull()
    [Console]::Out.WriteLine('{"ok":true}')
  } catch {
    try { $synth.SetOutputToNull() } catch {}
    $msg = ($_.Exception.Message -replace '[\r\n]+', ' ')
    $errJson = @{ ok = $false; error = $msg } | ConvertTo-Json -Compress
    [Console]::Out.WriteLine($errJson)
  }
  [Console]::Out.Flush()
}
$synth.Dispose()
"""


class _WindowsSapiWorker:
    """Persistent PowerShell SAPI5 process so batch word synthesis avoids repeated startup overhead."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._script_path: Path | None = None
        self.voice_name: str = ''
        self.voices: list[dict] = []

    def _close_locked(self) -> None:
        proc = self._proc
        self._proc = None
        script_path = self._script_path
        self._script_path = None
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except OSError:
                pass
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if script_path is not None:
            try:
                script_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _ensure_started_locked(self) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        self._close_locked()
        from ...core.paths import ensure_data_dirs

        tmp_dir = ensure_data_dirs()['speaklab_tmp']
        fd, s_name = tempfile.mkstemp(dir=tmp_dir, prefix='speaklab_sapi_worker_', suffix='.ps1')
        os.close(fd)
        script_path = Path(s_name)
        script_path.write_text(_PS_WORKER_SCRIPT, encoding='utf-8-sig')
        self._script_path = script_path

        creationflags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        proc = subprocess.Popen(
            ['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(script_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding='utf-8',
            creationflags=creationflags,
        )
        assert proc.stdin is not None and proc.stdout is not None
        ready_line = proc.stdout.readline()
        if not ready_line or '"ready"' not in ready_line:
            err = ''
            try:
                err = (proc.stderr.read() if proc.stderr else '') or ''
            except Exception:
                pass
            proc.kill()
            raise ProviderUnavailableError(f'Windows 原生语音引擎启动失败：{err.strip() or "未收到就绪响应"}')
        try:
            ready_info = json.loads(ready_line)
            self.voice_name = str(ready_info.get('voice') or '')
            raw_voices = ready_info.get('voices')
            if isinstance(raw_voices, list):
                self.voices = [
                    {
                        'name': str(v.get('name') or ''),
                        'culture': str(v.get('culture') or ''),
                        'gender': str(v.get('gender') or ''),
                    }
                    for v in raw_voices
                    if isinstance(v, dict) and v.get('name')
                ]
        except Exception:
            self.voice_name = ''
            self.voices = []
        self._proc = proc
        return proc

    def get_voices(self) -> list[dict]:
        with self._lock:
            self._ensure_started_locked()
            return list(self.voices)

    def synthesize_to_file(self, text: str, out_path: Path, voice: str = '') -> None:
        payload = json.dumps({'text': text, 'out': str(out_path), 'voice': str(voice or '').strip()}, ensure_ascii=False)
        with self._lock:
            for attempt in range(2):
                proc = self._ensure_started_locked()
                assert proc.stdin is not None and proc.stdout is not None
                try:
                    proc.stdin.write(payload + '\n')
                    proc.stdin.flush()
                    resp_line = proc.stdout.readline()
                    if not resp_line:
                        raise RuntimeError('PowerShell SAPI worker closed unexpectedly')
                    resp = json.loads(resp_line)
                    if not resp.get('ok'):
                        raise ProviderUnavailableError(f"Windows 语音合成失败：{resp.get('error') or '未知错误'}")
                    return
                except ProviderUnavailableError:
                    raise
                except Exception as exc:
                    self._close_locked()
                    if attempt == 1:
                        raise ProviderUnavailableError(f'Windows 原生语音合成失败：{exc}') from exc


_WORKER = _WindowsSapiWorker()


def list_windows_sapi_voices() -> list[dict]:
    """Return installed Windows SAPI5 voices."""
    if sys.platform != 'win32':
        return []
    try:
        return _WORKER.get_voices()
    except Exception:
        return []


def synthesize_word_wav_windows(text: str, voice: str = '') -> bytes:
    """Synthesize an English word/phrase into WAV bytes using Windows native SAPI5."""
    if sys.platform != 'win32':
        raise ProviderUnavailableError('Windows 原生语音合成仅支持 Windows 系统')
    clean = str(text or '').strip()
    if not clean:
        raise ProviderUnavailableError('单词文本为空，无法合成音频')

    from ...core.paths import ensure_data_dirs

    tmp_dir = ensure_data_dirs()['speaklab_tmp']
    tmp_fd, tmp_name = tempfile.mkstemp(dir=tmp_dir, prefix='speaklab_sapi_', suffix='.wav')
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        _WORKER.synthesize_to_file(clean, tmp_path, voice=voice)
        data = tmp_path.read_bytes()
        if len(data) <= 44 or not data.startswith(b'RIFF'):
            raise ProviderUnavailableError('Windows 原生语音返回无效 WAV 数据')
        return data
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def shutdown_windows_sapi() -> None:
    """Stop persistent PowerShell SAPI worker and remove temporary script file."""
    with _WORKER._lock:
        _WORKER._close_locked()


def test_windows_sapi(voice: str = '') -> dict:
    """Verify Windows SAPI5 availability by synthesizing a short probe word."""
    t0 = time.perf_counter()
    try:
        wav_bytes = synthesize_word_wav_windows('hello', voice=voice)
        latency_ms = int(round((time.perf_counter() - t0) * 1000))
        return {
            'ok': True,
            'voice': voice or _WORKER.voice_name or 'Windows SAPI5',
            'voices': list(_WORKER.voices),
            'bytes': len(wav_bytes),
            'latency_ms': latency_ms,
        }
    except Exception as exc:
        return {
            'ok': False,
            'voice': '',
            'voices': [],
            'detail': str(exc),
        }
