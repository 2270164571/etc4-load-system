"""Local file-based storage for SpeakLab under workbench_data/local/speaklab and runtime/speaklab_tmp."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import shutil
import sys
import time
import uuid

from ..config import DATA_DIR, ensure_data_dirs, read_json, write_bytes_atomic, write_json


def _safe_id(value: str) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9_-]+', '-', value).strip('-')
    if not cleaned:
        raise ValueError('无效的标识符')
    return cleaned


def _sample_speeches() -> list[dict]:
    now = int(time.time() * 1000)
    return [
        {
            'id': 'sample-interview',
            'title': '英文面试自我介绍（经典模板）',
            'created_at': now - 86400000,
            'updated_at': now - 3600000,
            'sentences': [
                {'id': 's1', 'en': 'Good morning, everyone, and thank you for giving me this opportunity.', 'zh': '大家早上好，感谢给我这次面试机会。', 'best_score': 88, 'attempts': 3, 'has_saved_audio': False},
                {'id': 's2', 'en': 'My name is Alex, and I am graduating with a degree in Computer Science.', 'zh': '我叫 Alex，即将毕业于计算机科学专业。', 'best_score': 82, 'attempts': 2, 'has_saved_audio': False},
                {'id': 's3', 'en': 'Over the past three years, I have focused on building practical software tools.', 'zh': '过去三年里，我一直专注于开发实用的软件工具。', 'best_score': 71, 'attempts': 2, 'has_saved_audio': False},
                {'id': 's4', 'en': 'What excites me most is turning complex problems into simple, human-friendly workflows.', 'zh': '最让我兴奋的是把复杂问题转化为简洁、人性化的工作流。', 'best_score': 68, 'attempts': 1, 'has_saved_audio': False},
                {'id': 's5', 'en': 'I believe consistent practice and clear communication are the keys to great teamwork.', 'zh': '我相信持续的练习与清晰的沟通是优秀团队合作的关键。', 'best_score': None, 'attempts': 0, 'has_saved_audio': False},
                {'id': 's6', 'en': 'I look forward to bringing both my technical skills and my passion to your team.', 'zh': '期待能把我的技术能力与热情带入贵团队。', 'best_score': None, 'attempts': 0, 'has_saved_audio': False},
            ],
        },
        {
            'id': 'sample-keynote',
            'title': '英文演讲：The Power of Small Steps',
            'created_at': now - 172800000,
            'updated_at': now - 7200000,
            'sentences': [
                {'id': 'k1', 'en': 'The best way to predict the future is to create it.', 'zh': '预测未来最好的方法，就是亲手创造它。', 'best_score': 91, 'attempts': 4, 'has_saved_audio': False},
                {'id': 'k2', 'en': 'Many people wait for a dramatic moment of inspiration before they begin.', 'zh': '许多人在开始之前，总在等待一个戏剧性的灵感时刻。', 'best_score': 74, 'attempts': 1, 'has_saved_audio': False},
                {'id': 'k3', 'en': 'Yet real progress rarely arrives all at once.', 'zh': '然而，真正的进步很少会一蹴而就。', 'best_score': None, 'attempts': 0, 'has_saved_audio': False},
                {'id': 'k4', 'en': 'It is shaped by quiet, consistent effort repeated day after day.', 'zh': '它是由日复一日、安静而坚定的努力塑造出来的。', 'best_score': None, 'attempts': 0, 'has_saved_audio': False},
                {'id': 'k5', 'en': 'When you articulate your ideas clearly, you also sharpen your perspective.', 'zh': '当你清晰地表达想法时，你也在打磨自己的洞察力。', 'best_score': None, 'attempts': 0, 'has_saved_audio': False},
                {'id': 'k6', 'en': 'Start small, stay curious, and let resilience carry you forward.', 'zh': '从小处着手，保持好奇，让韧性带你不断前行。', 'best_score': None, 'attempts': 0, 'has_saved_audio': False},
            ],
        },
    ]


class SpeakLabStore:
    def __init__(self, data_dir: Path | None = None) -> None:
        self.paths = ensure_data_dirs(data_dir or DATA_DIR)
        self.root = self.paths['local_speaklab']
        self.speeches_dir = self.paths['local_speaklab_speeches']
        self.words_dir = self.paths['local_speaklab_words']
        self.words_audio_dir = self.paths['local_speaklab_words_audio']
        self.tts_dir = self.paths['local_speaklab_tts']
        self.recordings_dir = self.paths['local_speaklab_recordings']
        self.tmp_dir = self.paths['speaklab_tmp']
        self.config_dir = self.paths['local_config']

        self.index_path = self.root / 'index.json'
        self.order_path = self.root / 'order.json'
        self.dict_cache_path = self.words_dir / 'dict_cache.json'
        self.models_config_path = self.config_dir / 'speaklab_models.json'

        self.cleanup_expired_temp_audio()
        self._bootstrap_samples_if_empty()

    def _seed_data_dir(self) -> Path | None:
        local_seed = Path(__file__).resolve().parent / 'seed_data'
        if (local_seed / 'index.json').is_file() or (local_seed / 'speeches').is_dir():
            return local_seed
        meipass = getattr(sys, '_MEIPASS', '')
        if meipass:
            frozen_seed = Path(meipass) / 'exam_workbench' / 'speaklab' / 'seed_data'
            if (frozen_seed / 'index.json').is_file() or (frozen_seed / 'speeches').is_dir():
                return frozen_seed
        return None

    def _bootstrap_samples_if_empty(self) -> None:
        if self.index_path.is_file():
            return
        seed_dir = self._seed_data_dir()
        if seed_dir is not None:
            shutil.copytree(seed_dir, self.root, dirs_exist_ok=True)
            self._rebuild_index()
            return
        samples = _sample_speeches()
        for doc in samples:
            write_json(self.speeches_dir / f"{doc['id']}.json", doc)
        self._rebuild_index()

    def _summary_of(self, doc: dict) -> dict:
        sents = doc.get('sentences') or []
        practiced = [
            s
            for s in sents
            if s.get('has_saved_audio') and (s.get('attempts') or 0) > 0 and s.get('best_score') is not None
        ]
        avg = round(sum(s['best_score'] for s in practiced) / len(practiced)) if practiced else 0
        return {
            'id': doc['id'],
            'title': doc['title'],
            'sentence_count': len(sents),
            'practiced_count': len(practiced),
            'avg_score': avg,
            'created_at': doc.get('created_at', 0),
            'updated_at': doc.get('updated_at', 0),
        }

    def get_order(self) -> list[str]:
        if not self.order_path.is_file():
            return []
        try:
            data = read_json(self.order_path)
            ids = data.get('ids') if isinstance(data, dict) else []
            return [str(x) for x in ids if isinstance(x, str)]
        except Exception:
            return []

    def save_order(self, speech_ids: list[str]) -> list[str]:
        seen: set[str] = set()
        cleaned: list[str] = []
        for sid in speech_ids:
            safe = _safe_id(sid)
            if safe not in seen and (self.speeches_dir / f'{safe}.json').is_file():
                seen.add(safe)
                cleaned.append(safe)
        write_json(self.order_path, {'ids': cleaned})
        return cleaned

    def _rebuild_index(self) -> list[dict]:
        order_ids = self.get_order()
        order_rank = {sid: idx for idx, sid in enumerate(order_ids)}
        items: list[dict] = []
        for path in sorted(self.speeches_dir.glob('*.json')):
            try:
                doc = read_json(path)
                if isinstance(doc, dict) and doc.get('id'):
                    items.append(self._summary_of(doc))
            except Exception:
                continue
        if order_rank:
            items.sort(
                key=lambda x: (
                    0 if x['id'] in order_rank else 1,
                    order_rank.get(x['id'], 0),
                    -x.get('updated_at', 0),
                )
            )
        else:
            items.sort(key=lambda x: x.get('updated_at', 0), reverse=True)
        write_json(self.index_path, {'items': items})
        write_json(self.order_path, {'ids': [item['id'] for item in items]})
        return items

    # ---- Speeches CRUD ----

    def list_speeches(self) -> list[dict]:
        if not self.index_path.is_file():
            return self._rebuild_index()
        data = read_json(self.index_path)
        return data.get('items', [])

    def get_speech(self, speech_id: str) -> dict:
        sid = _safe_id(speech_id)
        path = self.speeches_dir / f'{sid}.json'
        if not path.is_file():
            raise KeyError(f'文稿不存在：{sid}')
        return read_json(path)

    def save_speech(self, doc: dict, *, prepend_order: bool = False) -> dict:
        sid = _safe_id(doc['id'])
        doc['id'] = sid
        doc['updated_at'] = int(time.time() * 1000)
        write_json(self.speeches_dir / f'{sid}.json', doc)
        if prepend_order:
            existing = [x for x in self.get_order() if x != sid]
            write_json(self.order_path, {'ids': [sid, *existing]})
        self._rebuild_index()
        return doc

    def reorder_speeches(self, speech_ids: list[str]) -> list[dict]:
        current_items = self.list_speeches()
        current_ids = [item['id'] for item in current_items]
        seen: set[str] = set()
        merged: list[str] = []
        for raw_id in speech_ids:
            sid = _safe_id(raw_id)
            if sid not in seen and (self.speeches_dir / f'{sid}.json').is_file():
                seen.add(sid)
                merged.append(sid)
        for sid in current_ids:
            if sid not in seen and (self.speeches_dir / f'{sid}.json').is_file():
                seen.add(sid)
                merged.append(sid)
        write_json(self.order_path, {'ids': merged})
        return self._rebuild_index()

    def delete_speech(self, speech_id: str) -> None:
        sid = _safe_id(speech_id)
        path = self.speeches_dir / f'{sid}.json'
        if not path.is_file():
            raise KeyError(f'文稿不存在：{sid}')
        path.unlink(missing_ok=True)
        self.speech_word_cache_path(sid).unlink(missing_ok=True)
        shutil.rmtree(self.tts_dir / sid, ignore_errors=True)
        shutil.rmtree(self.recordings_dir / sid, ignore_errors=True)
        remaining = [x for x in self.get_order() if x != sid]
        if remaining:
            write_json(self.order_path, {'ids': remaining})
        self._rebuild_index()

    # ---- TTS Cache ----

    def sentence_tts_path(self, speech_id: str, sentence_id: str, text: str) -> Path:
        sid = _safe_id(speech_id)
        sent_id = _safe_id(sentence_id)
        digest = hashlib.sha256(text.strip().encode('utf-8')).hexdigest()[:8]
        return self.tts_dir / sid / f'{sent_id}_{digest}.wav'

    def sentence_text_tts_path(self, speech_id: str, text: str) -> Path:
        sid = _safe_id(speech_id)
        normalized = ' '.join(text.strip().split())
        digest = hashlib.sha256(normalized.encode('utf-8')).hexdigest()[:16]
        return self.tts_dir / sid / 'by_text' / f'{digest}.wav'

    def resolve_existing_sentence_tts(self, speech_id: str, sentence_id: str, text: str) -> Path | None:
        direct = self.sentence_tts_path(speech_id, sentence_id, text)
        if direct.is_file():
            return direct
        by_text = self.sentence_text_tts_path(speech_id, text)
        if by_text.is_file():
            return by_text
        return None

    def write_sentence_tts(self, speech_id: str, sentence_id: str, text: str, content: bytes) -> Path:
        target = self.sentence_tts_path(speech_id, sentence_id, text)
        write_bytes_atomic(target, content)
        archive_target = self.sentence_text_tts_path(speech_id, text)
        write_bytes_atomic(archive_target, content)
        return target

    def tts_chunk_path(self, speech_id: str, chunk_id: str) -> Path:
        sid = _safe_id(speech_id)
        cid = _safe_id(chunk_id)
        return self.tts_dir / sid / 'chunks' / f'{cid}.wav'

    def write_tts_chunk(self, speech_id: str, chunk_id: str, content: bytes) -> Path:
        target = self.tts_chunk_path(speech_id, chunk_id)
        write_bytes_atomic(target, content)
        return target

    # ---- Word Cache (per-article by speech_id — no vocab book) ----

    def speech_word_cache_path(self, doc_or_id: dict | str) -> Path:
        raw_id = doc_or_id['id'] if isinstance(doc_or_id, dict) else doc_or_id
        return self.words_dir / f'{_safe_id(str(raw_id))}.json'

    def load_speech_word_cache(self, doc: dict) -> dict:
        path = self.speech_word_cache_path(doc)
        if not path.is_file():
            return {}
        data = read_json(path)
        return data if isinstance(data, dict) else {}

    def get_speech_word_cache(self, doc: dict, lemma: str) -> dict | None:
        cache = self.load_speech_word_cache(doc)
        return cache.get(lemma.lower())

    def put_speech_word_cache(self, doc: dict, lemma: str, entry: dict) -> dict:
        path = self.speech_word_cache_path(doc)
        cache = self.load_speech_word_cache(doc)
        key = lemma.lower()
        cache[key] = {**entry, 'updated_at': int(time.time() * 1000)}
        write_json(path, cache)
        return cache[key]

    def get_word_cache(self, lemma: str) -> dict | None:
        if not self.dict_cache_path.is_file():
            return None
        cache = read_json(self.dict_cache_path)
        return cache.get(lemma.lower())

    def put_word_cache(self, lemma: str, entry: dict) -> dict:
        cache = read_json(self.dict_cache_path) if self.dict_cache_path.is_file() else {}
        key = lemma.lower()
        cache[key] = {**entry, 'updated_at': int(time.time() * 1000)}
        write_json(self.dict_cache_path, cache)
        return cache[key]

    @property
    def words_audio_index_path(self) -> Path:
        return self.words_audio_dir / 'index.json'

    @staticmethod
    def normalize_word_audio_key(word: str) -> str:
        cleaned = re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$", '', str(word or '').strip()).lower()
        if not cleaned:
            raise ValueError('无效的单词音频标识')
        return cleaned

    def word_audio_path(self, word: str) -> Path:
        key = self.normalize_word_audio_key(word)
        encoded = key.replace("'", '_apos_')
        safe = _safe_id(encoded)
        return self.words_audio_dir / f'{safe}.wav'

    def load_words_audio_index(self) -> dict[str, dict]:
        if not self.words_audio_index_path.is_file():
            return {}
        data = read_json(self.words_audio_index_path)
        return data if isinstance(data, dict) else {}

    def put_word_audio_meta(self, word: str, size_bytes: int, duration_sec: float | None) -> dict:
        key = self.normalize_word_audio_key(word)
        index = self.load_words_audio_index()
        entry = {
            'word': key,
            'size_bytes': int(size_bytes),
            'duration_sec': duration_sec,
            'updated_at': int(time.time() * 1000),
        }
        index[key] = entry
        write_json(self.words_audio_index_path, index)
        return entry

    def write_word_audio(self, word: str, content: bytes) -> Path:
        target = self.word_audio_path(word)
        write_bytes_atomic(target, content)
        return target

    # ---- Temporary & Confirmed User Recordings ----

    def save_temp_audio(self, content: bytes, suffix: str = '.webm') -> tuple[str, Path]:
        self.cleanup_expired_temp_audio()
        ext = suffix if suffix in ('.webm', '.wav', '.ogg', '.mp3', '.m4a') else '.webm'
        temp_id = f'tmp-{uuid.uuid4().hex[:12]}'
        path = self.tmp_dir / f'{temp_id}{ext}'
        write_bytes_atomic(path, content)
        return temp_id, path

    def find_temp_audio(self, temp_id: str) -> Path | None:
        safe = _safe_id(temp_id)
        for p in self.tmp_dir.glob(f'{safe}.*'):
            if p.is_file():
                return p
        return None

    def delete_temp_audio(self, temp_id: str) -> bool:
        path = self.find_temp_audio(temp_id)
        if path and path.is_file():
            path.unlink(missing_ok=True)
            return True
        return False

    def confirm_temp_audio(self, speech_id: str, sentence_id: str, temp_id: str) -> Path:
        src = self.find_temp_audio(temp_id)
        if not src or not src.is_file():
            raise KeyError('临时口语音频已过期或不存在')
        sid = _safe_id(speech_id)
        sent_id = _safe_id(sentence_id)
        dest_dir = self.recordings_dir / sid
        dest_dir.mkdir(parents=True, exist_ok=True)
        # Remove previous saved recording for this sentence if extension differs
        for old in dest_dir.glob(f'{sent_id}.*'):
            old.unlink(missing_ok=True)
        dest = dest_dir / f'{sent_id}{src.suffix}'
        shutil.move(str(src), str(dest))
        return dest

    def find_saved_recording(self, speech_id: str, sentence_id: str) -> Path | None:
        sid = _safe_id(speech_id)
        sent_id = _safe_id(sentence_id)
        dest_dir = self.recordings_dir / sid
        if not dest_dir.is_dir():
            return None
        for p in dest_dir.glob(f'{sent_id}.*'):
            if p.is_file():
                return p
        return None

    def cleanup_expired_temp_audio(self, ttl_seconds: int = 1800) -> int:
        now = time.time()
        removed = 0
        for p in self.tmp_dir.glob('tmp-*.*'):
            try:
                if now - p.stat().st_mtime > ttl_seconds:
                    p.unlink(missing_ok=True)
                    removed += 1
            except OSError:
                continue
        return removed
