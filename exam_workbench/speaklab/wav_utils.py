"""WAV PCM header inspection, slicing, and alignment token utilities for SpeakLab."""
from __future__ import annotations

import io
import re
import wave


def wav_duration_ms(wav_bytes: bytes) -> int:
    with wave.open(io.BytesIO(wav_bytes), 'rb') as wf:
        rate = wf.getframerate() or 24000
        return int(round(wf.getnframes() * 1000.0 / rate))


def slice_wav_bytes(wav_bytes: bytes, start_ms: int, end_ms: int) -> bytes:
    with wave.open(io.BytesIO(wav_bytes), 'rb') as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate() or 24000
        nframes = wf.getnframes()
        start_f = max(0, min(nframes, int(round(start_ms * framerate / 1000.0))))
        end_f = max(start_f + 1, min(nframes, int(round(end_ms * framerate / 1000.0))))
        wf.setpos(start_f)
        frames = wf.readframes(max(1, end_f - start_f))
    out = io.BytesIO()
    with wave.open(out, 'wb') as out_wf:
        out_wf.setnchannels(channels)
        out_wf.setsampwidth(sampwidth)
        out_wf.setframerate(framerate)
        out_wf.writeframes(frames)
    return out.getvalue()


def align_word_tokens(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)?", str(text or ''))
