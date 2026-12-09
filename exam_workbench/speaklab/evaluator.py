"""Three-dimensional pronunciation evaluator (accuracy, fluency, volume) with DP word alignment."""
from __future__ import annotations

import math
from pathlib import Path
import struct
import time
import wave

from .splitter import normalize_for_alignment


def align_words_dp(ref_tokens: list[tuple[str, str]], hyp_tokens: list[str]) -> list[dict]:
    """Levenshtein DP alignment between reference tokens and ASR hypothesis tokens."""
    n = len(ref_tokens)
    m = len(hyp_tokens)

    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        dp[i][0] = i
    for j in range(1, m + 1):
        dp[0][j] = j

    for i in range(1, n + 1):
        r_norm = ref_tokens[i - 1][1]
        for j in range(1, m + 1):
            cost = 0 if r_norm == hyp_tokens[j - 1] else 1
            dp[i][j] = min(
                dp[i - 1][j] + 1,      # deletion (missed)
                dp[i][j - 1] + 1,      # insertion (extra spoken word)
                dp[i - 1][j - 1] + cost,  # match or substitution (misread)
            )

    # Backtrack to label each reference word
    statuses = ['missed'] * n
    i, j = n, m
    while i > 0:
        r_norm = ref_tokens[i - 1][1]
        if j > 0 and r_norm == hyp_tokens[j - 1] and dp[i][j] == dp[i - 1][j - 1]:
            statuses[i - 1] = 'ok'
            i -= 1
            j -= 1
        elif j > 0 and dp[i][j] == dp[i - 1][j - 1] + 1:
            statuses[i - 1] = 'misread'
            i -= 1
            j -= 1
        elif dp[i][j] == dp[i - 1][j] + 1:
            statuses[i - 1] = 'missed'
            i -= 1
        else:
            j -= 1

    return [
        {
            'index': idx,
            'text': ref_tokens[idx][0],
            'normalized': ref_tokens[idx][1],
            'status': statuses[idx],
        }
        for idx in range(n)
    ]


def analyze_wav_metrics(audio_path: Path) -> dict[str, float]:
    """Compute duration, RMS dBFS, and silence pause count from WAV files (graceful fallback for non-WAV)."""
    default = {'duration_sec': 2.5, 'rms_dbfs': -18.0, 'pause_count': 0}
    if not audio_path.is_file():
        return default
    try:
        with wave.open(str(audio_path), 'rb') as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            framerate = wf.getframerate()
            n_frames = wf.getnframes()
            if framerate <= 0 or n_frames <= 0 or sampwidth != 2:
                return default
            raw = wf.readframes(n_frames)
    except Exception:
        # Non-WAV formats (e.g., browser WebM/Opus without ffmpeg) fall back to size-based duration estimate
        size_kb = max(1.0, audio_path.stat().st_size / 1024.0)
        return {'duration_sec': max(1.0, min(30.0, size_kb / 8.0)), 'rms_dbfs': -18.0, 'pause_count': 0}

    sample_count = len(raw) // 2
    if sample_count == 0:
        return default

    samples = struct.unpack(f'<{sample_count}h', raw)
    if n_channels > 1:
        samples = samples[::n_channels]

    duration_sec = len(samples) / float(framerate)
    frame_size = max(1, int(framerate * 0.05))  # 50ms windows
    window_rms: list[float] = []
    for start in range(0, len(samples), frame_size):
        chunk = samples[start:start + frame_size]
        if not chunk:
            continue
        sq = sum(s * s for s in chunk) / len(chunk)
        window_rms.append(math.sqrt(sq) / 32768.0)

    if not window_rms:
        return default

    active = [r for r in window_rms if r > 0.015]
    mean_rms = (sum(active) / len(active)) if active else (sum(window_rms) / len(window_rms))
    rms_dbfs = 20.0 * math.log10(max(mean_rms, 1e-5))

    # Count abnormal internal pauses (> 650ms = 13 consecutive 50ms quiet windows)
    pause_count = 0
    silent_run = 0
    seen_speech = False
    for r in window_rms:
        if r > 0.018:
            if seen_speech and silent_run >= 13:
                pause_count += 1
            seen_speech = True
            silent_run = 0
        else:
            if seen_speech:
                silent_run += 1

    return {
        'duration_sec': max(0.3, duration_sec),
        'rms_dbfs': round(rms_dbfs, 1),
        'pause_count': pause_count,
    }


def evaluate_recording(
    reference_en: str,
    transcript: str,
    audio_path: Path,
    *,
    client_duration_sec: float | None = None,
    client_avg_rms: float | None = None,
    client_pause_count: int | None = None,
) -> dict:
    """Compute 3D pronunciation score report (accuracy, fluency, volume) + Chinese feedback."""
    ref_tokens = normalize_for_alignment(reference_en)
    hyp_tokens = [norm for _, norm in normalize_for_alignment(transcript)]
    word_diffs = align_words_dp(ref_tokens, hyp_tokens)

    ok_count = sum(1 for d in word_diffs if d['status'] == 'ok')
    accuracy = round((ok_count / len(ref_tokens)) * 100) if ref_tokens else 0

    wav_metrics = analyze_wav_metrics(audio_path)
    duration_sec = client_duration_sec if (client_duration_sec and client_duration_sec > 0.3) else wav_metrics['duration_sec']
    pause_count = client_pause_count if client_pause_count is not None else int(wav_metrics['pause_count'])

    if client_avg_rms is not None and client_avg_rms >= 0:
        rms_dbfs = 20.0 * math.log10(max(client_avg_rms, 1e-5))
    else:
        rms_dbfs = wav_metrics['rms_dbfs']

    is_silent = (client_avg_rms is not None and client_avg_rms < 0.012) or rms_dbfs < -42.0
    if not hyp_tokens or is_silent:
        if not hyp_tokens:
            word_diffs = [{'index': i, 'text': raw, 'normalized': norm, 'status': 'missed'} for i, (raw, norm) in enumerate(ref_tokens)]
        advice = (
            '未检测到有效语音输入，请靠近麦克风并大声朗读后重试。'
            if is_silent
            else '未识别到有效英文朗读内容，请清晰朗读后重试。'
        )
        return {
            'total': 0,
            'accuracy': 0,
            'fluency': 0,
            'volume': 0 if is_silent else 35,
            'transcript': transcript,
            'advice': advice,
            'word_diffs': word_diffs,
            'timestamp': int(time.time() * 1000),
        }

    # Fluency: speech rate (WPM) + pause penalty
    wpm = (len(hyp_tokens) / max(0.4, duration_sec)) * 60.0 if hyp_tokens else 0.0
    fluency = 94.0
    if not hyp_tokens:
        fluency = 35.0
    else:
        if wpm < 85:
            fluency -= min(28.0, (85 - wpm) * 0.45)
        elif wpm > 180:
            fluency -= min(24.0, (wpm - 180) * 0.35)
        if pause_count > 1:
            fluency -= (pause_count - 1) * 9.0
    fluency_score = max(35, min(100, round(fluency)))

    # Volume: ideal speech around -24 dBFS to -10 dBFS
    if rms_dbfs < -38:
        volume_score = 45
    elif rms_dbfs < -28:
        volume_score = round(55 + (rms_dbfs + 38) * 2.0)
    elif rms_dbfs <= -8:
        volume_score = round(82 + min(16.0, (rms_dbfs + 28) * 0.8))
    else:
        volume_score = 84
    volume_score = max(35, min(100, volume_score))

    total = round(accuracy * 0.55 + fluency_score * 0.30 + volume_score * 0.15)

    missed = [d['normalized'] for d in word_diffs if d['status'] == 'missed']
    misread = [d['normalized'] for d in word_diffs if d['status'] == 'misread']
    tips: list[str] = []
    if missed:
        tips.append(f"漏读了 {'、'.join(missed[:3])}")
    if misread:
        tips.append(f"需注意 {'、'.join(misread[:3])} 的发音")
    if hyp_tokens and wpm > 180:
        tips.append('整体语速偏快，建议放慢并留出意群停顿')
    elif hyp_tokens and wpm < 85:
        tips.append('语速偏慢，可先听两遍示范再连贯跟读')
    if pause_count > 1:
        tips.append('句中停顿偏多，注意意群衔接')
    if volume_score < 68:
        tips.append('录音音量偏小，建议靠近麦克风朗读')
    if not tips:
        tips.append('发音清晰自然，语速与音量控制得很好')

    return {
        'total': total,
        'accuracy': accuracy,
        'fluency': fluency_score,
        'volume': volume_score,
        'transcript': transcript,
        'advice': '；'.join(tips) + '。',
        'word_diffs': word_diffs,
        'timestamp': int(time.time() * 1000),
    }
