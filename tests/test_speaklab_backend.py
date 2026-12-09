"""Unit and API tests for the SpeakLab backend module."""
from __future__ import annotations

import io
from pathlib import Path
import struct
import wave

from fastapi import FastAPI
from fastapi.testclient import TestClient

from exam_workbench.speaklab import install_speaklab
from exam_workbench.speaklab.providers.base import ASRProvider, ASRResult, TTSProvider
from exam_workbench.speaklab.service import SpeakLabService
from exam_workbench.speaklab.splitter import parse_imported_text, split_english_sentences


def _make_wav_bytes(duration_sec: float = 1.0, amplitude: int = 8000, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    n_samples = int(duration_sec * rate)
    with wave.open(buf, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(struct.pack(f'<{n_samples}h', *([amplitude] * n_samples)))
    return buf.getvalue()


class FakeTTSProvider(TTSProvider):
    def __init__(self) -> None:
        self.calls: list[str] = []

    def synthesize(self, text: str) -> bytes:
        self.calls.append(text)
        return _make_wav_bytes(0.2, 4000)

    def health_check(self) -> dict:
        return {'ok': True, 'provider': 'fake_tts', 'model': 'Qwen3-TTS-1.7B'}


class FakeASRProvider(ASRProvider):
    def __init__(self, transcript: str) -> None:
        self.transcript = transcript
        self.calls: int = 0

    def transcribe(self, audio_path: Path) -> ASRResult:
        self.calls += 1
        return ASRResult(text=self.transcript)

    def health_check(self) -> dict:
        return {'ok': True, 'provider': 'fake_asr', 'model': 'Qwen3-ASR-0.6B'}


def test_smart_sentence_splitter_abbreviations_and_quotes():
    text = 'Dr. Smith arrived at 3:30 p.m. He said, "Wait... are you ready?" Yes! Mr. Lee smiled.'
    sents = split_english_sentences(text)
    assert sents == [
        'Dr. Smith arrived at 3:30 p.m.',
        'He said, "Wait... are you ready?"',
        'Yes!',
        'Mr. Lee smiled.',
    ]


def test_parse_bilingual_alternating_import():
    raw = 'Good morning, Dr. Lee.\n早上好，李教授。\nLet us begin.\n让我们开始吧。'
    pairs = parse_imported_text(raw)
    assert len(pairs) == 2
    assert pairs[0] == {'en': 'Good morning, Dr. Lee.', 'zh': '早上好，李教授。'}
    assert pairs[1] == {'en': 'Let us begin.', 'zh': '让我们开始吧。'}


def test_speaklab_api_full_lifecycle(tmp_path: Path):
    fake_tts = FakeTTSProvider()
    fake_asr = FakeASRProvider('the best way to predict future is create it')
    service = SpeakLabService(data_dir=tmp_path, tts_provider=fake_tts, asr_provider=fake_asr)

    app = FastAPI()
    install_speaklab(app, data_dir=tmp_path, service=service)
    client = TestClient(app)

    # 1. Sample speeches bootstrapped automatically
    res = client.get('/api/speaklab/speeches')
    assert res.status_code == 200
    assert len(res.json()['items']) >= 2

    # 2. Import bilingual speech
    imp = client.post(
        '/api/speaklab/speeches/import',
        json={
            'title': '测试演讲',
            'text': 'The best way to predict the future is to create it.\n预测未来最好的方法就是创造它。\nThank you.\n谢谢大家。',
        },
    )
    assert imp.status_code == 200
    speech = imp.json()
    sid = speech['id']
    assert len(speech['sentences']) == 2
    s1_id = speech['sentences'][0]['id']

    # 3. TTS generation & caching
    tts1 = client.get(f'/api/speaklab/speeches/{sid}/sentences/{s1_id}/tts')
    assert tts1.status_code == 200
    assert len(fake_tts.calls) == 1
    tts2 = client.get(f'/api/speaklab/speeches/{sid}/sentences/{s1_id}/tts')
    assert tts2.status_code == 200
    assert len(fake_tts.calls) == 1  # served from disk cache

    # 4. Word lookup & audio caching (no vocab book)
    word_res = client.post('/api/speaklab/words/lookup', json={'word': 'predict', 'context_sentence': speech['sentences'][0]['en']})
    assert word_res.status_code == 200
    word_data = word_res.json()
    assert word_data['lemma'] == 'predict'
    assert word_data['ipa'] == '/prɪˈdɪkt/'
    word_audio = client.get(word_data['audio_url'])
    assert word_audio.status_code == 200
    assert (tmp_path / 'local' / 'speaklab' / 'words' / 'dict_cache.json').is_file()

    # 5. Evaluate recording -> temp audio only, NOT saved until confirmed
    wav_bytes = _make_wav_bytes(1.6, 7000)
    ev = client.post(
        f'/api/speaklab/speeches/{sid}/sentences/{s1_id}/evaluate',
        params={'filename': 'rec.wav'},
        content=wav_bytes,
        headers={'Content-Type': 'audio/wav'},
    )
    assert ev.status_code == 200
    ev_data = ev.json()
    assert ev_data['asr_source'] == 'qwen3_asr'
    assert ev_data['report']['accuracy'] > 0
    assert any(w['status'] == 'missed' for w in ev_data['report']['word_diffs'])
    temp_id = ev_data['temp_audio_id']

    # Temp audio playable, saved recording still 404 before confirmation
    assert client.get(f'/api/speaklab/temp-audio/{temp_id}').status_code == 200
    assert client.get(f'/api/speaklab/speeches/{sid}/sentences/{s1_id}/recording').status_code == 404

    # Confirm save -> moves temp audio into local/speaklab/audio/recordings/
    conf = client.post(
        f'/api/speaklab/speeches/{sid}/sentences/{s1_id}/recordings/confirm',
        json={'temp_audio_id': temp_id},
    )
    assert conf.status_code == 200
    assert client.get(f'/api/speaklab/speeches/{sid}/sentences/{s1_id}/recording').status_code == 200
    assert client.get(f'/api/speaklab/temp-audio/{temp_id}').status_code == 404

    # 6. Discard flow (non-mandatory save)
    ev2 = client.post(
        f'/api/speaklab/speeches/{sid}/sentences/{s1_id}/evaluate',
        params={'filename': 'rec2.wav'},
        content=wav_bytes,
        headers={'Content-Type': 'audio/wav'},
    )
    temp_id2 = ev2.json()['temp_audio_id']
    disc = client.delete(f'/api/speaklab/temp-audio/{temp_id2}')
    assert disc.status_code == 200
    assert disc.json()['discarded'] is True

    # 7. Pluggable model config switching (0.6B -> 1.7B) & API key sanitization
    put_cfg = client.put(
        '/api/speaklab/models/config',
        json={
            'asr': {'provider': 'http_compatible', 'model': 'Qwen3-ASR-1.7B', 'base_url': 'http://127.0.0.1:8782', 'api_key': 'secret-key'},
        },
    )
    assert put_cfg.status_code == 200
    cfg = put_cfg.json()
    assert cfg['asr']['model'] == 'Qwen3-ASR-1.7B'
    assert cfg['asr']['has_key'] is True
    assert 'api_key' not in cfg['asr']


def test_speaklab_catalog_reorder_replace_and_batch_audio(tmp_path: Path):
    fake_tts = FakeTTSProvider()
    fake_asr = FakeASRProvider('hello world')
    service = SpeakLabService(data_dir=tmp_path, tts_provider=fake_tts, asr_provider=fake_asr)

    app = FastAPI()
    install_speaklab(app, data_dir=tmp_path, service=service)
    client = TestClient(app)

    # 1. Create a new speech and verify it prepends cleanly in catalog order
    created = client.post(
        '/api/speaklab/speeches/import',
        json={'title': '新建文章', 'text': 'Hello world. This is SpeakLab.'},
    ).json()
    sid = created['id']

    items = client.get('/api/speaklab/speeches').json()['items']
    assert items[0]['id'] == sid
    assert len(items) >= 3

    # 2. Reorder speeches and verify persistence
    reversed_ids = list(reversed([item['id'] for item in items]))
    reordered = client.put('/api/speaklab/speeches/reorder', json={'speech_ids': reversed_ids})
    assert reordered.status_code == 200
    assert [x['id'] for x in reordered.json()['items']] == reversed_ids
    assert [x['id'] for x in client.get('/api/speaklab/speeches').json()['items']] == reversed_ids

    # 3. Replace sentences cleanly keeps the same speech_id
    replaced = client.put(
        f'/api/speaklab/speeches/{sid}/replace-sentences',
        json={'title': '新建文章-已编辑', 'text': 'Predict the future.\n预测未来。'},
    )
    assert replaced.status_code == 200
    rep_doc = replaced.json()
    assert rep_doc['id'] == sid
    assert rep_doc['title'] == '新建文章-已编辑'
    assert len(rep_doc['sentences']) == 1

    # 4. Generate sentence TTS & word audio via JSON endpoints
    sent_id = rep_doc['sentences'][0]['id']
    gen_tts = client.post(f'/api/speaklab/speeches/{sid}/sentences/{sent_id}/tts/generate')
    assert gen_tts.status_code == 200
    assert gen_tts.json()['ready'] is True
    assert client.get(f'/api/speaklab/speeches/{sid}').json()['sentences'][0]['has_tts_audio'] is True

    gen_word = client.post('/api/speaklab/words/audio/predict/generate')
    assert gen_word.status_code == 200
    assert gen_word.json()['ready'] is True
    word_lookup = client.post('/api/speaklab/words/lookup', json={'word': 'predict', 'context_sentence': 'Predict the future.'}).json()
    assert word_lookup['has_audio'] is True

    # 5. Delete speech removes it from catalog
    deleted = client.delete(f'/api/speaklab/speeches/{sid}')
    assert deleted.status_code == 200
    assert all(x['id'] != sid for x in client.get('/api/speaklab/speeches').json()['items'])

    # 6. Force regeneration + audio metadata + unconfigured translation safety on another speech
    sample_id = items[1]['id']
    sample_doc = client.get(f'/api/speaklab/speeches/{sample_id}').json()
    sample_s1 = sample_doc['sentences'][0]['id']

    prev_tts_calls = len(fake_tts.calls)
    forced_tts = client.post(f'/api/speaklab/speeches/{sample_id}/sentences/{sample_s1}/tts/generate?force=true')
    assert forced_tts.status_code == 200
    assert forced_tts.json()['size_bytes'] > 0
    assert forced_tts.json()['duration_sec'] > 0
    assert len(fake_tts.calls) == prev_tts_calls + 1

    forced_word = client.post('/api/speaklab/words/audio/predict/generate?force=true')
    assert forced_word.status_code == 200
    assert forced_word.json()['size_bytes'] > 0
    assert len(fake_tts.calls) == prev_tts_calls + 2

    re_sent = client.post(f'/api/speaklab/speeches/{sample_id}/sentences/{sample_s1}/retranslate')
    assert re_sent.status_code == 200
    assert re_sent.json()['source'] == 'unconfigured'

    re_doc = client.post(f'/api/speaklab/speeches/{sample_id}/retranslate')
    assert re_doc.status_code == 200
    assert re_doc.json()['source'] == 'unconfigured'


def test_speaklab_merge_split_archive_and_key_sentence(tmp_path: Path):
    fake_tts = FakeTTSProvider()
    fake_asr = FakeASRProvider('hello world')
    service = SpeakLabService(data_dir=tmp_path, tts_provider=fake_tts, asr_provider=fake_asr)

    app = FastAPI()
    install_speaklab(app, data_dir=tmp_path, service=service)
    client = TestClient(app)

    doc = client.post(
        '/api/speaklab/speeches/import',
        json={
            'title': '归档恢复测试',
            'text': 'Hello world.\n你好世界。\nLet us go.\n我们走吧。',
        },
    ).json()
    sid = doc['id']
    s1_id = doc['sentences'][0]['id']
    s2_id = doc['sentences'][1]['id']

    # Generate TTS for both original sentences
    assert client.post(f'/api/speaklab/speeches/{sid}/sentences/{s1_id}/tts/generate').status_code == 200
    assert client.post(f'/api/speaklab/speeches/{sid}/sentences/{s2_id}/tts/generate').status_code == 200
    tts_calls_before_merge = len(fake_tts.calls)

    # Toggle key sentence on S1
    toggled = client.post(f'/api/speaklab/speeches/{sid}/sentences/{s1_id}/toggle-key')
    assert toggled.status_code == 200
    assert toggled.json()['sentences'][0]['is_key'] is True

    # Merge S1 + S2 -> merged sentence must require fresh translation & TTS (empty zh, has_tts_audio=False)
    merged = client.post(f'/api/speaklab/speeches/{sid}/sentences/{s1_id}/merge-next')
    assert merged.status_code == 200
    m_doc = merged.json()
    assert len(m_doc['sentences']) == 1
    assert m_doc['sentences'][0]['en'] == 'Hello world. Let us go.'
    assert m_doc['sentences'][0]['zh'] == ''
    assert m_doc['sentences'][0]['has_tts_audio'] is False

    # Missing-mode retranslate on a doc with empty zh vs full doc
    noop_re = client.post(f'/api/speaklab/speeches/{sid}/retranslate', json={'mode': 'missing'})
    assert noop_re.status_code == 200
    assert noop_re.json()['source'] == 'unconfigured'

    # Split back at boundary between 'Hello world.' and 'Let us go.' -> must restore original zh & TTS without calling TTS again!
    split_pos = len('Hello world.')
    split_res = client.post(f'/api/speaklab/speeches/{sid}/sentences/{s1_id}/split', json={'char_pos': split_pos})
    assert split_res.status_code == 200
    restored_doc = split_res.json()
    assert len(restored_doc['sentences']) == 2
    assert restored_doc['sentences'][0]['en'] == 'Hello world.'
    assert restored_doc['sentences'][0]['zh'] == '你好世界。'
    assert restored_doc['sentences'][0]['has_tts_audio'] is True
    assert restored_doc['sentences'][0]['is_key'] is True
    assert restored_doc['sentences'][1]['en'] == 'Let us go.'
    assert restored_doc['sentences'][1]['zh'] == '我们走吧。'
    assert restored_doc['sentences'][1]['has_tts_audio'] is True
    assert len(fake_tts.calls) == tts_calls_before_merge

    # Missing-mode retranslate when all zh already populated -> noop without LLM call
    full_re = client.post(f'/api/speaklab/speeches/{sid}/retranslate', json={'mode': 'missing'})
    assert full_re.status_code == 200
    assert full_re.json()['source'] == 'noop'


def test_speaklab_local_model_process_monitor_and_start_stop(tmp_path: Path, monkeypatch):
    import socket
    import sys
    import time

    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        free_port = probe.getsockname()[1]

    monkeypatch.setenv('SPEAKLAB_MOCK_LOCAL_SERVER', '1')
    service = SpeakLabService(data_dir=tmp_path)
    app = FastAPI()
    install_speaklab(app, data_dir=tmp_path, service=service)
    client = TestClient(app)

    try:
        # Configure TTS on free localhost port using current python executable
        cfg_res = client.put(
            '/api/speaklab/models/config',
            json={
                'tts': {
                    'provider': 'http_compatible',
                    'model': 'Qwen3-TTS-1.7B',
                    'base_url': f'http://127.0.0.1:{free_port}',
                    'python_path': sys.executable,
                },
                'asr': {
                    'provider': 'http_compatible',
                    'model': 'Qwen3-ASR-0.6B',
                    'base_url': 'https://api.example.com',
                },
            },
        )
        assert cfg_res.status_code == 200

        # Non-loopback remote endpoint cannot be launched locally
        remote_err = client.post('/api/speaklab/models/asr/start')
        assert remote_err.status_code == 422

        # Initial status is stopped
        st0 = client.get('/api/speaklab/models/status').json()
        assert st0['tts']['state'] == 'stopped'
        assert st0['tts']['is_local'] is True
        assert st0['asr']['is_local'] is False

        # Start local mock TTS server and wait for health readiness
        started = client.post('/api/speaklab/models/tts/start')
        assert started.status_code == 200
        assert started.json()['managed'] is True
        assert started.json()['pid'] is not None

        deadline = time.time() + 12.0
        final_status = None
        while time.time() < deadline:
            cur = client.get('/api/speaklab/models/status').json()['tts']
            if cur['state'] == 'running':
                final_status = cur
                break
            time.sleep(0.25)

        assert final_status is not None
        assert final_status['managed'] is True
        assert final_status['health']['ok'] is True

        # Stop managed server
        stopped = client.post('/api/speaklab/models/tts/stop')
        assert stopped.status_code == 200
        assert stopped.json()['stopped'] is True
        assert stopped.json()['status']['managed'] is False
    finally:
        service.shutdown()
