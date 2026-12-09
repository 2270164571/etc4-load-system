"""SpeakLab business service orchestrating speeches, TTS cache, word lookup, and scoring."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import time
from typing import Any
from urllib.parse import quote
import uuid

from ..core.config_store import WorkbenchConfigStore
from .evaluator import evaluate_recording
from .lemmatizer import resolve_cached_word_entry as _resolve_cached_word_entry_base, word_cache_candidates as _word_cache_candidates_base
from .local_runner import LocalModelProcessManager
from .providers import (
    ASRProvider,
    TTSProvider,
    build_asr_provider,
    build_tts_provider,
    default_models_config,
    sanitize_models_config,
    validate_models_config,
)
from .providers.base import ProviderUnavailableError
from .providers.tts_sapi import (
    list_windows_sapi_voices,
    shutdown_windows_sapi,
    synthesize_word_wav_windows,
    test_windows_sapi,
)
from .providers.text_llm import (
    lookup_word_fallback,
    lookup_word_with_llm,
    translate_batch_with_llm,
    translate_sentence_with_llm,
)
from .splitter import parse_imported_text, plan_tts_chunks
from .store import SpeakLabStore
from .wav_utils import align_word_tokens as _align_word_tokens, slice_wav_bytes as _slice_wav_bytes, wav_duration_ms as _wav_duration_ms


def _word_cache_candidates(surface_word: str) -> list[str]:
    fb = lookup_word_fallback(surface_word.strip().lower())['lemma'] if surface_word.strip() else ''
    return _word_cache_candidates_base(surface_word, fb)


def _resolve_cached_word_entry(cache: dict, surface_word: str) -> dict | None:
    fb = lookup_word_fallback(surface_word.strip().lower())['lemma'] if surface_word.strip() else ''
    return _resolve_cached_word_entry_base(cache, surface_word, fb)


class SpeakLabService:
    def __init__(
        self,
        data_dir: Path | None = None,
        *,
        tts_provider: TTSProvider | None = None,
        asr_provider: ASRProvider | None = None,
        config_store: WorkbenchConfigStore | None = None,
    ) -> None:
        self.store = SpeakLabStore(data_dir=data_dir)
        self.config_store = config_store or WorkbenchConfigStore(self.store.config_dir)
        self._custom_tts = tts_provider
        self._custom_asr = asr_provider
        self.process_manager = LocalModelProcessManager(self.store.paths['logs'])
        self._tts_batch_progress: dict[str, dict] = {}

    # ---- Model Config (Pluggable Providers) ----

    def _raw_models_config(self) -> dict:
        saved = self.config_store.read_speaklab_models()
        if isinstance(saved, dict):
            try:
                return validate_models_config(saved)
            except Exception:
                pass
        return default_models_config()

    def get_models_config(self) -> dict:
        return sanitize_models_config(self._raw_models_config())

    def save_models_config(self, payload: dict) -> dict:
        existing = self._raw_models_config()
        merged = {
            'tts': {**existing['tts'], **(payload.get('tts') or {})},
            'asr': {**existing['asr'], **(payload.get('asr') or {})},
            'llm_advice_enabled': payload.get('llm_advice_enabled', existing.get('llm_advice_enabled', False)),
        }
        # Preserve existing API keys unless explicitly replaced or cleared
        for key in ('tts', 'asr'):
            sec_in = payload.get(key) or {}
            if sec_in.get('clear_key'):
                merged[key]['api_key'] = ''
            elif not sec_in.get('api_key'):
                merged[key]['api_key'] = existing[key].get('api_key', '')
            merged[key].pop('clear_key', None)

        validated = validate_models_config(merged)
        saved = self.config_store.write_speaklab_models(validated)
        return sanitize_models_config(saved)

    def _tts(self, *, mode_override: str | None = None) -> TTSProvider:
        if self._custom_tts is not None:
            return self._custom_tts
        return build_tts_provider(self._raw_models_config(), mode_override=mode_override)

    def _asr(self) -> ASRProvider:
        if self._custom_asr is not None:
            return self._custom_asr
        return build_asr_provider(self._raw_models_config())

    def test_windows_tts(self) -> dict:
        win_voice = str((self._raw_models_config().get('tts') or {}).get('windows_voice') or '')
        return test_windows_sapi(voice=win_voice)

    def list_windows_voices(self) -> list[dict]:
        return list_windows_sapi_voices()

    def get_windows_voice_sample_file(self, voice: str = '') -> Path:
        import hashlib

        clean_voice = str(voice or '').strip()
        digest = hashlib.sha1((clean_voice or 'default').encode('utf-8')).hexdigest()[:12]
        samples_dir = self.store.paths['local_speaklab_voice_samples']
        samples_dir.mkdir(parents=True, exist_ok=True)
        target = samples_dir / f'sapi_{digest}.wav'
        if target.is_file() and target.stat().st_size > 44:
            return target
        wav_bytes = synthesize_word_wav_windows(
            'Hello, this is a Windows offline voice preview for SpeakLab.',
            voice=clean_voice,
        )
        tmp = target.with_suffix('.wav.tmp')
        tmp.write_bytes(wav_bytes)
        tmp.replace(target)
        return target

    def test_models(self) -> dict:
        return {
            'tts': self._tts().health_check(),
            'asr': self._asr().health_check(),
        }

    def preview_tts_voice(self, voice: str = '', text: str = '') -> bytes:
        cfg = self._raw_models_config()
        tts_cfg = {**cfg['tts']}
        if voice.strip():
            tts_cfg['voice'] = voice.strip()
        provider = build_tts_provider({'tts': tts_cfg})
        sample_text = text.strip() or "Hello! Welcome to SpeakLab. Let's practice English speaking together."
        return provider.synthesize(sample_text)

    def get_models_status(self) -> dict:
        cfg = self._raw_models_config()
        return {
            'tts': self.process_manager.get_status('tts', cfg['tts'], self._tts().health_check()),
            'asr': self.process_manager.get_status('asr', cfg['asr'], self._asr().health_check()),
        }

    def start_local_model(self, target: str) -> dict:
        cfg = self._raw_models_config()
        if target not in ('tts', 'asr'):
            raise ValueError(f'不支持的模型类型：{target}')
        health = self._tts().health_check() if target == 'tts' else self._asr().health_check()
        return self.process_manager.start(target, cfg[target], health)

    def stop_local_model(self, target: str) -> dict:
        res = self.process_manager.stop(target)
        cfg = self._raw_models_config()
        health = self._tts().health_check() if target == 'tts' else self._asr().health_check()
        return {
            **res,
            'status': self.process_manager.get_status(target, cfg[target], health),
        }

    def shutdown(self) -> None:
        self.process_manager.shutdown()
        shutdown_windows_sapi()

    # ---- Speeches ----

    def _inspect_wav(self, path: Path) -> tuple[int | None, float | None]:
        if not path.is_file():
            return None, None
        size_bytes = path.stat().st_size
        duration_sec: float | None = None
        try:
            with wave.open(str(path), 'rb') as wf:
                rate = wf.getframerate()
                frames = wf.getnframes()
                if rate > 0:
                    duration_sec = round(frames / float(rate), 2)
        except Exception:
            pass
        return size_bytes, duration_sec

    def _archive_key(self, text: str) -> str:
        return ' '.join(text.strip().split())

    def _archive_sentence(self, doc: dict, sent: dict) -> None:
        en = str(sent.get('en') or '').strip()
        if not en:
            return
        key = self._archive_key(en)
        archives = doc.setdefault('sentence_archives', {})
        existing = archives.get(key) if isinstance(archives, dict) else None
        zh = str(sent.get('zh') or '').strip()
        prev_zh = str(existing.get('zh') or '').strip() if isinstance(existing, dict) else ''
        final_zh = zh or prev_zh
        archives[key] = {
            'en': en,
            'zh': final_zh,
            'is_key': bool(sent.get('is_key') or (isinstance(existing, dict) and existing.get('is_key'))),
            'updated_at': int(time.time() * 1000),
        }

    def _restore_archived_entry(self, doc: dict, en: str) -> dict | None:
        archives = doc.get('sentence_archives')
        if not isinstance(archives, dict):
            return None
        entry = archives.get(self._archive_key(en))
        return entry if isinstance(entry, dict) else None

    def _enrich_doc(self, doc: dict) -> dict:
        sid = doc['id']
        for s in doc.get('sentences') or []:
            s['is_key'] = bool(s.get('is_key', False))
            if s.get('has_saved_audio'):
                s['saved_audio_url'] = f"/api/speaklab/speeches/{sid}/sentences/{s['id']}/recording"
            en = str(s.get('en') or '')
            if en:
                tts_path = self.store.resolve_existing_sentence_tts(sid, s['id'], en)
                has_tts = tts_path is not None and tts_path.is_file()
                s['has_tts_audio'] = has_tts
                if has_tts and tts_path is not None:
                    size_bytes, dur = self._inspect_wav(tts_path)
                    s['tts_size_bytes'] = size_bytes
                    s['tts_duration_sec'] = dur
                else:
                    s['tts_size_bytes'] = None
                    s['tts_duration_sec'] = None
            else:
                s['has_tts_audio'] = False
                s['tts_size_bytes'] = None
                s['tts_duration_sec'] = None
        return doc

    def list_speeches(self) -> list[dict]:
        return self.store.list_speeches()

    def reorder_speeches(self, speech_ids: list[str]) -> list[dict]:
        return self.store.reorder_speeches(speech_ids)

    def preview_split(self, raw_text: str) -> list[dict[str, str]]:
        pairs = parse_imported_text(raw_text)
        if not pairs:
            raise ValueError('文稿内容为空，无法切分句子')
        return pairs

    def get_speech(self, speech_id: str) -> dict:
        return self._enrich_doc(self.store.get_speech(speech_id))

    def import_speech(self, title: str, raw_text: str) -> dict:
        pairs = parse_imported_text(raw_text)
        if not pairs:
            raise ValueError('文稿内容为空，无法切分句子')
        now = int(time.time() * 1000)
        speech_id = f'speech-{now}-{uuid.uuid4().hex[:6]}'
        doc = {
            'id': speech_id,
            'title': title.strip() or f'演讲稿 {len(self.store.list_speeches()) + 1}',
            'created_at': now,
            'updated_at': now,
            'sentences': [
                {
                    'id': f's{idx + 1}',
                    'en': pair['en'],
                    'zh': pair['zh'],
                    'paragraph_idx': pair.get('paragraph_idx'),
                    'best_score': None,
                    'attempts': 0,
                    'has_saved_audio': False,
                }
                for idx, pair in enumerate(pairs)
            ],
        }
        return self._enrich_doc(self.store.save_speech(doc, prepend_order=True))

    def replace_speech_sentences(self, speech_id: str, title: str, raw_text: str) -> dict:
        doc = self.store.get_speech(speech_id)
        pairs = parse_imported_text(raw_text)
        if not pairs:
            raise ValueError('文稿内容为空，无法切分句子')
        cleaned_title = title.strip()
        if cleaned_title:
            doc['title'] = cleaned_title
        doc['sentences'] = [
            {
                'id': f's{idx + 1}-{uuid.uuid4().hex[:4]}',
                'en': pair['en'],
                'zh': pair['zh'],
                'paragraph_idx': pair.get('paragraph_idx'),
                'best_score': None,
                'attempts': 0,
                'has_saved_audio': False,
            }
            for idx, pair in enumerate(pairs)
        ]
        return self._enrich_doc(self.store.save_speech(doc))

    def rename_speech(self, speech_id: str, title: str) -> dict:
        cleaned = title.strip()
        if not cleaned:
            raise ValueError('文稿标题不能为空')
        doc = self.store.get_speech(speech_id)
        doc['title'] = cleaned
        return self._enrich_doc(self.store.save_speech(doc))

    def delete_speech(self, speech_id: str) -> None:
        self.store.delete_speech(speech_id)

    # ---- Sentence Editing ----

    def _find_sentence(self, doc: dict, sentence_id: str) -> tuple[int, dict]:
        for idx, s in enumerate(doc.get('sentences') or []):
            if s.get('id') == sentence_id:
                return idx, s
        raise KeyError(f'句子不存在：{sentence_id}')

    def update_sentence(self, speech_id: str, sentence_id: str, en: str, zh: str) -> dict:
        doc = self.store.get_speech(speech_id)
        _, sent = self._find_sentence(doc, sentence_id)
        cleaned_en = en.strip()
        if not cleaned_en:
            raise ValueError('英文句子不能为空')
        sent['en'] = cleaned_en
        sent['zh'] = zh.strip()
        return self._enrich_doc(self.store.save_speech(doc))

    def toggle_key_sentence(self, speech_id: str, sentence_id: str) -> dict:
        doc = self.store.get_speech(speech_id)
        _, sent = self._find_sentence(doc, sentence_id)
        sent['is_key'] = not bool(sent.get('is_key', False))
        self._archive_sentence(doc, sent)
        return self._enrich_doc(self.store.save_speech(doc))

    def merge_sentence_next(self, speech_id: str, sentence_id: str) -> dict:
        doc = self.store.get_speech(speech_id)
        idx, cur = self._find_sentence(doc, sentence_id)
        sents = doc['sentences']
        if idx >= len(sents) - 1:
            raise ValueError('已是最后一句，无法与下一句合并')
        nxt = sents[idx + 1]
        # Preserve original sentences' translation and audio in archive before changing
        self._archive_sentence(doc, cur)
        self._archive_sentence(doc, nxt)

        merged_en = f"{cur['en']} {nxt['en']}".strip()
        restored = self._restore_archived_entry(doc, merged_en)
        cur['en'] = merged_en
        cur['zh'] = str(restored.get('zh') or '') if restored else ''
        cur['is_key'] = bool(restored.get('is_key', False)) if restored else False
        cur['best_score'] = None
        cur['attempts'] = 0
        cur['has_saved_audio'] = False
        cur.pop('saved_audio_url', None)
        cur.pop('saved_audio_relpath', None)
        cur.pop('last_report', None)

        # Reuse parent chunk audio if both sentences belong to the same synthesized chunk
        chunk_id = cur.get('tts_chunk_id')
        if chunk_id and chunk_id == nxt.get('tts_chunk_id'):
            chunk_path = self.store.tts_chunk_path(speech_id, str(chunk_id))
            start_ms = int(cur.get('tts_start_ms') or 0)
            end_ms = int(nxt.get('tts_end_ms') or 0)
            if chunk_path.is_file() and end_ms > start_ms:
                sliced = _slice_wav_bytes(chunk_path.read_bytes(), start_ms, end_ms)
                self.store.write_sentence_tts(speech_id, cur['id'], merged_en, sliced)
                cur['tts_end_ms'] = end_ms
                cur['tts_word_timings'] = list(cur.get('tts_word_timings') or []) + list(
                    nxt.get('tts_word_timings') or []
                )
            else:
                cur.pop('tts_chunk_id', None)
                cur.pop('tts_start_ms', None)
                cur.pop('tts_end_ms', None)
                cur.pop('tts_word_timings', None)
        else:
            cur.pop('tts_chunk_id', None)
            cur.pop('tts_start_ms', None)
            cur.pop('tts_end_ms', None)
            cur.pop('tts_word_timings', None)

        sents.pop(idx + 1)
        return self._enrich_doc(self.store.save_speech(doc))

    def split_sentence(self, speech_id: str, sentence_id: str, char_pos: int) -> dict:
        doc = self.store.get_speech(speech_id)
        idx, cur = self._find_sentence(doc, sentence_id)
        en = cur['en']
        pos = max(1, min(len(en) - 1, char_pos))
        left = en[:pos].strip()
        right = en[pos:].strip()
        if not left or not right:
            raise ValueError('拆分位置无效')

        # Preserve original sentence's translation and audio in archive before splitting
        self._archive_sentence(doc, cur)

        left_archived = self._restore_archived_entry(doc, left)
        right_archived = self._restore_archived_entry(doc, right)

        cur['en'] = left
        cur['zh'] = str(left_archived.get('zh') or '') if left_archived else ''
        cur['is_key'] = bool(left_archived.get('is_key', False)) if left_archived else False
        cur['best_score'] = None
        cur['attempts'] = 0
        cur['has_saved_audio'] = False
        cur.pop('saved_audio_url', None)
        cur.pop('saved_audio_relpath', None)
        cur.pop('last_report', None)

        new_sent = {
            'id': f"s-{uuid.uuid4().hex[:8]}",
            'en': right,
            'zh': str(right_archived.get('zh') or '') if right_archived else '',
            'paragraph_idx': cur.get('paragraph_idx'),
            'is_key': bool(right_archived.get('is_key', False)) if right_archived else False,
            'best_score': None,
            'attempts': 0,
            'has_saved_audio': False,
        }

        # Reuse parent chunk audio + word timings when splitting a chunk-aligned sentence
        chunk_id = cur.get('tts_chunk_id')
        timings = list(cur.get('tts_word_timings') or [])
        left_wc = len(_align_word_tokens(left))
        if chunk_id and timings and 0 < left_wc < len(timings):
            chunk_path = self.store.tts_chunk_path(speech_id, str(chunk_id))
            if chunk_path.is_file():
                left_timings = timings[:left_wc]
                right_timings = timings[left_wc:]
                split_ms = int(round((float(left_timings[-1]['end_time']) + float(right_timings[0]['start_time'])) * 500.0))
                left_start = int(cur.get('tts_start_ms') or 0)
                right_end = int(cur.get('tts_end_ms') or split_ms)
                if left_start < split_ms < right_end:
                    chunk_bytes = chunk_path.read_bytes()
                    self.store.write_sentence_tts(
                        speech_id, cur['id'], left, _slice_wav_bytes(chunk_bytes, left_start, split_ms)
                    )
                    self.store.write_sentence_tts(
                        speech_id, new_sent['id'], right, _slice_wav_bytes(chunk_bytes, split_ms, right_end)
                    )
                    cur['tts_end_ms'] = split_ms
                    cur['tts_word_timings'] = left_timings
                    new_sent['tts_chunk_id'] = chunk_id
                    new_sent['tts_start_ms'] = split_ms
                    new_sent['tts_end_ms'] = right_end
                    new_sent['tts_word_timings'] = right_timings
                else:
                    for key in ('tts_chunk_id', 'tts_start_ms', 'tts_end_ms', 'tts_word_timings'):
                        cur.pop(key, None)
            else:
                for key in ('tts_chunk_id', 'tts_start_ms', 'tts_end_ms', 'tts_word_timings'):
                    cur.pop(key, None)
        else:
            for key in ('tts_chunk_id', 'tts_start_ms', 'tts_end_ms', 'tts_word_timings'):
                cur.pop(key, None)

        doc['sentences'].insert(idx + 1, new_sent)
        return self._enrich_doc(self.store.save_speech(doc))

    def delete_sentence(self, speech_id: str, sentence_id: str) -> dict:
        doc = self.store.get_speech(speech_id)
        sents = doc.get('sentences') or []
        if len(sents) <= 1:
            raise ValueError('至少保留一句，不能删除最后一句')
        idx, _ = self._find_sentence(doc, sentence_id)
        sents.pop(idx)
        return self._enrich_doc(self.store.save_speech(doc))

    # ---- Translation (Single Sentence & Whole Speech) ----

    def retranslate_sentence(self, speech_id: str, sentence_id: str) -> dict:
        doc = self.store.get_speech(speech_id)
        idx, sent = self._find_sentence(doc, sentence_id)
        sents = doc.get('sentences') or []
        prev_en = sents[idx - 1]['en'] if idx > 0 else ''
        next_en = sents[idx + 1]['en'] if idx + 1 < len(sents) else ''
        ctx = ' | '.join(x for x in (prev_en, next_en) if x)
        zh, source, message = translate_sentence_with_llm(sent['en'], ctx, self.store.config_dir)
        if zh:
            sent['zh'] = zh
            doc = self.store.save_speech(doc)
        return {
            'doc': self._enrich_doc(doc),
            'sentence_id': sentence_id,
            'zh': sent.get('zh', ''),
            'source': source,
            'message': message,
        }

    def retranslate_speech(self, speech_id: str, mode: str = 'all') -> dict:
        doc = self.store.get_speech(speech_id)
        sents = doc.get('sentences') or []
        targets = (
            [s for s in sents if not str(s.get('zh') or '').strip()]
            if mode == 'missing'
            else sents
        )
        if not targets:
            return {
                'doc': self._enrich_doc(doc),
                'translated_count': 0,
                'source': 'noop',
                'message': '全文所有句子均已有翻译，无需继续生成',
            }
        zh_map, source, message = translate_batch_with_llm(targets, self.store.config_dir)
        updated_count = 0
        if zh_map:
            for s in sents:
                if s['id'] in zh_map:
                    s['zh'] = zh_map[s['id']]
                    self._archive_sentence(doc, s)
                    updated_count += 1
            if updated_count:
                doc = self.store.save_speech(doc)
        return {
            'doc': self._enrich_doc(doc),
            'translated_count': updated_count,
            'source': source,
            'message': message,
        }

    # ---- TTS Audio (Qwen3-TTS 1.7B with local cache) ----

    def get_sentence_tts_file(self, speech_id: str, sentence_id: str, *, force: bool = False) -> Path:
        doc = self.store.get_speech(speech_id)
        _, sent = self._find_sentence(doc, sentence_id)
        text = sent['en']
        if not force:
            cached = self.store.resolve_existing_sentence_tts(speech_id, sentence_id, text)
            if cached and cached.is_file():
                return cached
        tts_cfg = self._raw_models_config().get('tts') or {}
        sentence_mode = str(tts_cfg.get('sentence_mode') or 'local')
        win_voice = str(tts_cfg.get('windows_voice') or '')
        if sentence_mode == 'windows_sapi':
            audio_bytes = synthesize_word_wav_windows(text, voice=win_voice)
        else:
            audio_bytes = self._tts(mode_override=sentence_mode).synthesize(text)
        return self.store.write_sentence_tts(speech_id, sentence_id, text, audio_bytes)

    def ensure_sentence_tts(self, speech_id: str, sentence_id: str, *, force: bool = False) -> dict:
        path = self.get_sentence_tts_file(speech_id, sentence_id, force=force)
        size_bytes, dur = self._inspect_wav(path)
        return {
            'ready': True,
            'audio_url': f'/api/speaklab/speeches/{speech_id}/sentences/{sentence_id}/tts',
            'size_bytes': size_bytes,
            'duration_sec': dur,
        }

    def get_tts_batch_progress(self, speech_id: str) -> dict:
        state = self._tts_batch_progress.get(speech_id)
        if not state:
            return {'active': False, 'pct': 0, 'done_chunks': 0, 'total_chunks': 0}
        if not state.get('active'):
            return {
                'active': False,
                'pct': 100 if state.get('total_words', 0) > 0 else 0,
                'done_chunks': state.get('done_chunks', 0),
                'total_chunks': state.get('total_chunks', 0),
            }
        total_words = max(1, int(state.get('total_words') or 1))
        done_words = int(state.get('done_words') or 0)
        cur_words = int(state.get('current_chunk_words') or 0)
        elapsed = max(0.0, time.monotonic() - float(state.get('chunk_started_at') or time.monotonic()))
        # Local Qwen3-TTS-1.7B averages ~0.75s/word; cap intra-chunk estimate at 92% of current chunk
        est_chunk_sec = max(6.0, cur_words * 0.75)
        intra_words = cur_words * min(0.92, elapsed / est_chunk_sec)
        pct = int(round(min(97.0, ((done_words + intra_words) / total_words) * 100.0)))
        return {
            'active': True,
            'pct': max(1, pct),
            'done_chunks': int(state.get('done_chunks') or 0),
            'total_chunks': int(state.get('total_chunks') or 0),
        }

    def generate_speech_tts_batch(self, speech_id: str, *, mode: str = 'missing') -> dict:
        """Synthesize whole article (Kokoro) or 60-150 word chunks (other models) and split into per-sentence WAVs via forced alignment."""
        doc = self.store.get_speech(speech_id)
        sents = doc.get('sentences') or []
        if not sents:
            return {'doc': self._enrich_doc(doc), 'ready_count': 0, 'skipped_count': 0, 'fallback_count': 0, 'chunk_count': 0}

        tts_cfg = self._raw_models_config().get('tts') or {}
        sentence_mode = str(tts_cfg.get('sentence_mode') or 'local')
        tts = self._tts(mode_override=sentence_mode)
        asr = self._asr()
        model_name = str(getattr(tts, 'model', None) or tts_cfg.get('model') or '').strip().lower()
        # Windows SAPI synthesizes per-sentence directly; Kokoro synthesizes whole article; others chunk 60-150 words.
        if sentence_mode == 'windows_sapi':
            chunks = [[s] for s in sents]
        else:
            use_chunked = 'kokoro' not in model_name
            chunks = plan_tts_chunks(sents, min_words=60, max_words=150) if use_chunked else [sents]
        ready_count = 0
        skipped_count = 0
        fallback_count = 0
        chunk_count = 0
        doc_dirty = False

        pending_chunks: list[tuple[list[dict], int]] = []
        for chunk in chunks:
            if mode == 'missing' and all(
                (p := self.store.resolve_existing_sentence_tts(speech_id, s['id'], s['en'])) is not None and p.is_file()
                for s in chunk
            ):
                skipped_count += len(chunk)
                continue
            cw = max(1, sum(len(str(s.get('en') or '').split()) for s in chunk))
            pending_chunks.append((chunk, cw))

        total_pending_words = sum(cw for _, cw in pending_chunks)
        created_iso = datetime.now(timezone.utc).isoformat()
        self._tts_batch_progress[speech_id] = {
            'speech_id': speech_id,
            'speech_title': str(doc.get('title') or speech_id),
            'active': bool(pending_chunks),
            'status': 'running' if pending_chunks else 'completed',
            'created_at': created_iso,
            'finished_at': None if pending_chunks else created_iso,
            'error': None,
            'cleared_at': None,
            'done_words': 0,
            'total_words': total_pending_words,
            'done_chunks': 0,
            'total_chunks': len(pending_chunks),
            'current_chunk_words': pending_chunks[0][1] if pending_chunks else 0,
            'chunk_started_at': time.monotonic(),
        }

        try:
            for chunk_idx, (chunk, chunk_words) in enumerate(pending_chunks):
                self._tts_batch_progress[speech_id]['current_chunk_words'] = chunk_words
                self._tts_batch_progress[speech_id]['chunk_started_at'] = time.monotonic()
                chunk_count += 1
                if len(chunk) == 1:
                    sent = chunk[0]
                    try:
                        if sentence_mode == 'windows_sapi':
                            audio_bytes = synthesize_word_wav_windows(sent['en'], voice=str(tts_cfg.get('windows_voice') or ''))
                        else:
                            audio_bytes = tts.synthesize(sent['en'])
                        self.store.write_sentence_tts(speech_id, sent['id'], sent['en'], audio_bytes)
                        ready_count += 1
                    except ProviderUnavailableError:
                        fallback_count += 1
                else:
                    chunk_text = ' '.join(str(s.get('en') or '').strip() for s in chunk if str(s.get('en') or '').strip())
                    try:
                        chunk_bytes = tts.synthesize(chunk_text)
                    except ProviderUnavailableError:
                        fallback_count += len(chunk)
                        self._tts_batch_progress[speech_id]['done_words'] += chunk_words
                        self._tts_batch_progress[speech_id]['done_chunks'] = chunk_idx + 1
                        continue

                    aligned_items: list[dict] = []
                    if hasattr(asr, 'align_bytes'):
                        try:
                            aligned_items = asr.align_bytes(chunk_bytes, chunk_text, language='English')
                        except Exception:
                            aligned_items = []

                    sent_word_counts = [len(_align_word_tokens(s['en'])) for s in chunk]
                    total_expected = sum(sent_word_counts)
                    if aligned_items and len(aligned_items) == total_expected and total_expected > 0:
                        chunk_id = f'chunk-{uuid.uuid4().hex[:10]}'
                        self.store.write_tts_chunk(speech_id, chunk_id, chunk_bytes)
                        total_ms = _wav_duration_ms(chunk_bytes)

                        # Extract raw [start_ms, end_ms] per sentence
                        raw_ranges: list[tuple[int, int, list[dict]]] = []
                        offset = 0
                        for s, wc in zip(chunk, sent_word_counts):
                            s_items = aligned_items[offset : offset + wc]
                            offset += wc
                            if s_items:
                                s_start = int(round(float(s_items[0]['start_time']) * 1000.0))
                                s_end = int(round(float(s_items[-1]['end_time']) * 1000.0))
                            else:
                                s_start = 0
                                s_end = total_ms
                            raw_ranges.append((s_start, s_end, s_items))

                        # Use midpoints between adjacent sentences so boundaries never clip speech
                        for i, (s, (s_start, s_end, s_items)) in enumerate(zip(chunk, raw_ranges)):
                            start_ms = 0 if i == 0 else min(s_start, (raw_ranges[i - 1][1] + s_start) // 2)
                            end_ms = total_ms if i == len(chunk) - 1 else max(s_end, (s_end + raw_ranges[i + 1][0]) // 2)
                            start_ms = max(0, min(start_ms, total_ms - 1))
                            end_ms = max(start_ms + 50, min(end_ms, total_ms))
                            sliced = _slice_wav_bytes(chunk_bytes, start_ms, end_ms)
                            self.store.write_sentence_tts(speech_id, s['id'], s['en'], sliced)
                            s['tts_chunk_id'] = chunk_id
                            s['tts_start_ms'] = start_ms
                            s['tts_end_ms'] = end_ms
                            s['tts_word_timings'] = s_items
                            ready_count += 1
                            doc_dirty = True
                    else:
                        # Fallback to per-sentence synthesis if aligner is unavailable or mismatched
                        for s in chunk:
                            if mode == 'missing':
                                cached = self.store.resolve_existing_sentence_tts(speech_id, s['id'], s['en'])
                                if cached and cached.is_file():
                                    skipped_count += 1
                                    continue
                            try:
                                audio_bytes = tts.synthesize(s['en'])
                                self.store.write_sentence_tts(speech_id, s['id'], s['en'], audio_bytes)
                                ready_count += 1
                            except ProviderUnavailableError:
                                fallback_count += 1

                self._tts_batch_progress[speech_id]['done_words'] += chunk_words
                self._tts_batch_progress[speech_id]['done_chunks'] = chunk_idx + 1
        except Exception as exc:
            self._tts_batch_progress[speech_id]['status'] = 'failed'
            self._tts_batch_progress[speech_id]['error'] = str(exc)
            raise
        finally:
            self._tts_batch_progress[speech_id]['active'] = False
            self._tts_batch_progress[speech_id]['done_words'] = total_pending_words
            self._tts_batch_progress[speech_id]['done_chunks'] = len(pending_chunks)
            if self._tts_batch_progress[speech_id].get('status') == 'running':
                self._tts_batch_progress[speech_id]['status'] = 'completed'
            self._tts_batch_progress[speech_id]['finished_at'] = datetime.now(timezone.utc).isoformat()

        if doc_dirty:
            doc = self.store.save_speech(doc)

        return {
            'doc': self._enrich_doc(doc),
            'ready_count': ready_count,
            'skipped_count': skipped_count,
            'fallback_count': fallback_count,
            'chunk_count': chunk_count,
        }

    def list_tts_tasks(self) -> list[dict]:
        items: list[dict] = []
        for speech_id, state in list(self._tts_batch_progress.items()):
            if state.get('cleared_at'):
                continue
            prog = self.get_tts_batch_progress(speech_id)
            items.append({
                'id': speech_id,
                'speech_id': speech_id,
                'speech_title': state.get('speech_title') or speech_id,
                'status': 'running' if state.get('active') else (state.get('status') or 'completed'),
                'pct': prog['pct'],
                'done_chunks': state.get('done_chunks', 0),
                'total_chunks': state.get('total_chunks', 0),
                'created_at': state.get('created_at'),
                'finished_at': state.get('finished_at'),
                'error': state.get('error'),
            })
        return sorted(items, key=lambda item: item.get('created_at') or '', reverse=True)

    def clear_tts_tasks(self, task_id: str | None = None) -> dict:
        cleared: list[str] = []
        for speech_id, state in list(self._tts_batch_progress.items()):
            if task_id is not None and speech_id != task_id:
                continue
            if state.get('active'):
                if task_id is not None:
                    raise ValueError('任务仍在处理中，请等待结束后清除记录')
                continue
            if state.get('cleared_at'):
                continue
            state['cleared_at'] = datetime.now(timezone.utc).isoformat()
            cleared.append(speech_id)
        if task_id is not None and task_id not in self._tts_batch_progress:
            raise ValueError('口语合成任务不存在')
        return {'cleared': len(cleared), 'cleared_ids': cleared}

    # ---- Word Lookup & Word Audio Cache (No Vocab Book) ----

    @staticmethod
    def _build_word_context(doc: dict | None, context_sentence: str, raw_word: str) -> str:
        cur = context_sentence.strip()
        if not doc:
            return cur
        sents = doc.get('sentences') or []
        match_idx = -1
        for i, s in enumerate(sents):
            en = str(s.get('en') or '').strip()
            if cur and en == cur:
                match_idx = i
                break
        if match_idx < 0 and raw_word:
            low = raw_word.lower()
            for i, s in enumerate(sents):
                if low in str(s.get('en') or '').lower():
                    match_idx = i
                    break
        if match_idx < 0:
            return cur
        parts: list[str] = []
        if match_idx > 0:
            parts.append(f"[前句] {str(sents[match_idx - 1].get('en') or '').strip()}")
        parts.append(f"[本句] {str(sents[match_idx].get('en') or '').strip()}")
        if match_idx + 1 < len(sents):
            parts.append(f"[后句] {str(sents[match_idx + 1].get('en') or '').strip()}")
        return ' '.join(parts)

    def lookup_word(self, raw_word: str, context_sentence: str = '', *, force: bool = False, speech_id: str = '') -> dict:
        base = lookup_word_fallback(raw_word)
        surface_key = base['word'].lower()
        lemma = base['lemma']
        doc = self.store.get_speech(speech_id) if speech_id else None
        cached = None
        if not force:
            if doc is not None:
                cached = _resolve_cached_word_entry(self.store.load_speech_word_cache(doc), raw_word)
            else:
                cached = self.store.get_word_cache(surface_key) or self.store.get_word_cache(lemma)
        if cached and any(
            '可配置工作台文本大模型' in str(d.get('meaning') or '')
            for d in (cached.get('definitions') or [])
            if isinstance(d, dict)
        ):
            cached = None
        source = 'cache'
        if cached:
            entry = cached
        else:
            rich_ctx = self._build_word_context(doc, context_sentence, raw_word)
            generated, source = lookup_word_with_llm(raw_word, rich_ctx, self.store.config_dir)
            lemma = generated['lemma'] or lemma
            payload = {
                'lemma': lemma,
                'ipa': generated['ipa'],
                'contextual_meaning': generated.get('contextual_meaning'),
                'word_meanings': generated.get('word_meanings') or [],
                'definitions': generated['definitions'],
            }
            if source == 'fallback':
                entry = payload
            elif doc is not None:
                entry = self.store.put_speech_word_cache(doc, surface_key, payload)
            else:
                entry = self.store.put_word_cache(surface_key, payload)
        audio_info = self._get_shared_word_audio_info(base['word'])
        return {
            'word': base['word'],
            'lemma': entry['lemma'],
            'ipa': entry['ipa'],
            'contextual_meaning': entry.get('contextual_meaning'),
            'word_meanings': entry.get('word_meanings') or [],
            'definitions': entry['definitions'],
            'source': source,
            **audio_info,
        }

    def get_speech_words_cache(self, speech_id: str) -> dict:
        """Return all cached word definitions for a speech from its speech_id cache file."""
        doc = self.store.get_speech(speech_id)
        cache = self.store.load_speech_word_cache(doc)
        audio_index = self.store.load_words_audio_index()

        items: dict[str, dict] = {}
        seen: set[str] = set()
        for sent in doc.get('sentences') or []:
            for clean in _align_word_tokens(str(sent.get('en') or '')):
                key = clean.lower()
                if not key or key in seen or not any(ch.isalpha() for ch in clean):
                    continue
                seen.add(key)
                entry = _resolve_cached_word_entry(cache, clean)
                if not isinstance(entry, dict):
                    continue
                defs = list(entry.get('definitions') or [])
                lemma = lookup_word_fallback(clean)['lemma']
                entry_lemma = str(entry.get('lemma') or lemma)
                audio_info = self._get_shared_word_audio_info(clean, audio_index)
                items[key] = {
                    'word': clean,
                    'lemma': entry_lemma,
                    'ipa': str(entry.get('ipa') or ''),
                    'contextual_meaning': entry.get('contextual_meaning'),
                    'word_meanings': list(entry.get('word_meanings') or []),
                    'definitions': defs,
                    'source': 'cache',
                    **audio_info,
                }
        return {'speech_id': speech_id, 'items': items}

    def _get_shared_word_audio_info(
        self,
        word: str,
        index: dict[str, dict] | None = None,
    ) -> dict:
        try:
            key = self.store.normalize_word_audio_key(word)
            path = self.store.word_audio_path(key)
        except ValueError:
            return {
                'has_audio': False,
                'audio_size_bytes': None,
                'audio_duration_sec': None,
                'audio_url': '',
            }
        if not path.is_file() or path.stat().st_size <= 0:
            return {
                'has_audio': False,
                'audio_size_bytes': None,
                'audio_duration_sec': None,
                'audio_url': '',
            }
        meta = index.get(key) if isinstance(index, dict) else None
        if isinstance(meta, dict) and meta.get('size_bytes'):
            size_bytes = int(meta['size_bytes'])
            dur = meta.get('duration_sec')
        else:
            size_bytes, dur = self._inspect_wav(path)
            self.store.put_word_audio_meta(key, size_bytes, dur)
        return {
            'has_audio': True,
            'audio_size_bytes': size_bytes,
            'audio_duration_sec': dur,
            'audio_url': f'/api/speaklab/words/audio/{quote(key)}',
        }

    def get_words_audio_status(self, words: list[str]) -> dict:
        index = self.store.load_words_audio_index()
        items: dict[str, dict] = {}
        for raw in words:
            try:
                key = self.store.normalize_word_audio_key(raw)
            except ValueError:
                continue
            if key in items:
                continue
            items[key] = self._get_shared_word_audio_info(key, index)
        return {'items': items}

    def get_word_audio_file(self, word: str, *, force: bool = False) -> Path:
        key = self.store.normalize_word_audio_key(word)
        cached = self.store.word_audio_path(key)
        if not force and cached.is_file() and cached.stat().st_size > 0:
            return cached
        tts_cfg = self._raw_models_config().get('tts') or {}
        word_mode = str(tts_cfg.get('word_mode') or 'windows_sapi')
        win_voice = str(tts_cfg.get('windows_voice') or '')
        if word_mode == 'windows_sapi':
            audio_bytes = synthesize_word_wav_windows(key, voice=win_voice)
        else:
            audio_bytes = self._tts(mode_override=word_mode).synthesize(key)
        path = self.store.write_word_audio(key, audio_bytes)
        size_bytes, dur = self._inspect_wav(path)
        self.store.put_word_audio_meta(key, size_bytes, dur)
        return path

    def ensure_word_audio(self, word: str, *, force: bool = False) -> dict:
        key = self.store.normalize_word_audio_key(word)
        path = self.get_word_audio_file(key, force=force)
        size_bytes, dur = self._inspect_wav(path)
        self.store.put_word_audio_meta(key, size_bytes, dur)
        return {
            'ready': True,
            'word': key,
            'lemma': key,
            'audio_url': f'/api/speaklab/words/audio/{quote(key)}',
            'size_bytes': size_bytes,
            'duration_sec': dur,
        }

    # ---- Recording Evaluation & Non-Mandatory Save ----

    def evaluate_sentence_recording(
        self,
        speech_id: str,
        sentence_id: str,
        audio_bytes: bytes,
        *,
        filename: str = 'recording.webm',
        client_transcript: str = '',
        client_duration_sec: float | None = None,
        client_avg_rms: float | None = None,
        client_pause_count: int | None = None,
    ) -> dict:
        doc = self.store.get_speech(speech_id)
        _, sent = self._find_sentence(doc, sentence_id)
        suffix = Path(filename).suffix.lower() or '.webm'
        temp_id, temp_path = self.store.save_temp_audio(audio_bytes, suffix=suffix)

        asr_source = 'qwen3_asr'
        try:
            asr_res = self._asr().transcribe(temp_path)
            transcript = asr_res.text
        except ProviderUnavailableError:
            asr_source = 'client_fallback'
            transcript = client_transcript.strip()

        report = evaluate_recording(
            sent['en'],
            transcript,
            temp_path,
            client_duration_sec=client_duration_sec,
            client_avg_rms=client_avg_rms,
            client_pause_count=client_pause_count,
        )

        return {
            'report': report,
            'asr_source': asr_source,
            'temp_audio_id': temp_id,
            'temp_audio_url': f'/api/speaklab/temp-audio/{temp_id}',
            'sentence': sent,
        }

    def confirm_recording(
        self,
        speech_id: str,
        sentence_id: str,
        temp_audio_id: str,
        report: dict[str, Any] | None = None,
    ) -> dict:
        doc = self.store.get_speech(speech_id)
        _, sent = self._find_sentence(doc, sentence_id)
        dest = self.store.confirm_temp_audio(speech_id, sentence_id, temp_audio_id)
        sent['has_saved_audio'] = True
        sent['saved_audio_relpath'] = str(dest.relative_to(self.store.root)).replace('\\', '/')
        if isinstance(report, dict) and report:
            sent['attempts'] = int(sent.get('attempts') or 0) + 1
            prev_best = sent.get('best_score')
            total = report.get('total')
            if total is not None:
                sent['best_score'] = total if prev_best is None else max(prev_best, total)
            sent['last_report'] = report
        self.store.save_speech(doc)
        return {
            'saved': True,
            'saved_audio_url': f'/api/speaklab/speeches/{speech_id}/sentences/{sentence_id}/recording',
        }

    def discard_temp_audio(self, temp_audio_id: str) -> dict:
        removed = self.store.delete_temp_audio(temp_audio_id)
        return {'discarded': removed}

    def get_temp_audio_file(self, temp_audio_id: str) -> Path:
        path = self.store.find_temp_audio(temp_audio_id)
        if not path:
            raise KeyError('临时口语音频不存在或已过期')
        return path

    def get_saved_recording_file(self, speech_id: str, sentence_id: str) -> Path:
        path = self.store.find_saved_recording(speech_id, sentence_id)
        if not path:
            raise KeyError('该句尚未保存口语音频')
        return path
