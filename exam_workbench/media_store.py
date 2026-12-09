"""Dual-layer MediaStore: resolves exam_pdf, answer_pdf, audio, and writing figures safely."""
from __future__ import annotations

import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any

import fitz

from .config import DATA_DIR, ROOT, ensure_data_dirs, read_json, write_bytes_atomic, write_json
from .exam_parts import sha256_bytes

AUDIO_MEDIA_TYPES = {
    '.mp3': 'audio/mpeg',
    '.m4a': 'audio/mp4',
    '.aac': 'audio/aac',
    '.wav': 'audio/wav',
    '.ogg': 'audio/ogg',
    '.flac': 'audio/flac',
}

MEDIA_TYPE_ALLOWED_EXTS = {
    'exam_pdf': {'.pdf'},
    'answer_pdf': {'.pdf'},
    'audio': set(AUDIO_MEDIA_TYPES.keys()),
}

MEDIA_TYPE_MAX_BYTES = {
    'exam_pdf': 100 * 1024 * 1024,
    'answer_pdf': 100 * 1024 * 1024,
    'audio': 150 * 1024 * 1024,
}

OFFICIAL_MEDIA_TYPES = ('exam_pdf', 'answer_pdf', 'audio')
OFFICIAL_MEDIA_SUBDIRS = {
    'exam_pdf': 'exam_pdfs',
    'answer_pdf': 'answer_pdfs',
    'audio': 'audio',
    'figure': 'figures',
}

EXAM_ID_RE = re.compile(r'^cet[46]-20\d{2}-\d{2}-[123]$')


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


class MediaStore:
    """Resolves media with precedence: local/media > official/media > graceful missing."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.paths = ensure_data_dirs(data_dir or DATA_DIR)
        self.data_dir = self.paths['data_dir']
        self.official_media_dir = self.paths['official_media']
        self.local_media_dir = self.paths['local_media']
        self.local_files_dir = self.paths['local_media_files']
        self.official_index_path = self.official_media_dir / 'index.json'
        self.local_index_path = self.local_media_dir / 'index.json'
        self.lock = RLock()

    def _read_index(self, path: Path) -> dict[str, dict[str, Any]]:
        if not path.is_file():
            return {}
        try:
            data = read_json(path)
            exams = data.get('exams') if isinstance(data, dict) else {}
            return exams if isinstance(exams, dict) else {}
        except Exception:
            return {}

    def _write_index(self, path: Path, exams: dict[str, dict[str, Any]]) -> None:
        write_json(path, {'version': 1, 'updated_at': _utc_now(), 'exams': exams})

    def _safe_resolve(self, base_dir: Path, rel_path: str) -> Path | None:
        if not rel_path:
            return None
        cleaned = str(rel_path).replace('\\', '/').lstrip('/')
        if '..' in cleaned.split('/'):
            return None
        candidate = (base_dir / cleaned).resolve()
        if candidate.is_relative_to(base_dir.resolve()) and candidate.is_file():
            return candidate
        return None

    def read_local_index(self) -> dict[str, dict[str, Any]]:
        with self.lock:
            return self._read_index(self.local_index_path)

    def list_local_media(self, exam_id: str) -> dict[str, dict[str, Any]]:
        """Return metadata dict of locally imported media for `exam_id` keyed by media_type."""
        with self.lock:
            local_idx = self._read_index(self.local_index_path)
            entry = local_idx.get(exam_id)
            if not isinstance(entry, dict):
                return {}
            out: dict[str, dict[str, Any]] = {}
            for mtype in MEDIA_TYPE_ALLOWED_EXTS:
                rec = entry.get(mtype)
                if not isinstance(rec, dict):
                    continue
                fp = self._safe_resolve(self.local_media_dir, rec.get('rel_path', ''))
                if fp is not None:
                    out[mtype] = dict(rec)
            return out

    def resolve_media(
        self,
        exam_id: str,
        media_type: str,
        official_assets: dict[str, Any] | None = None,
    ) -> tuple[Path, str, dict[str, Any]] | None:
        """Return (absolute_path, layer['local'|'official'], meta) or None if not mounted."""
        if media_type not in MEDIA_TYPE_ALLOWED_EXTS:
            return None
        with self.lock:
            local_idx = self._read_index(self.local_index_path)
            local_rec = (local_idx.get(exam_id) or {}).get(media_type)
            if isinstance(local_rec, dict):
                fp = self._safe_resolve(self.local_media_dir, local_rec.get('rel_path', ''))
                if fp is not None:
                    return fp, 'local', local_rec

            official_idx = self._read_index(self.official_index_path)
            off_rec = (official_idx.get(exam_id) or {}).get(media_type)
            if isinstance(off_rec, dict):
                fp = self._safe_resolve(self.official_media_dir, off_rec.get('rel_path', ''))
                if fp is not None:
                    return fp, 'official', off_rec

            # Also inspect official_assets rel_path if provided in official exam package
            if isinstance(official_assets, dict):
                asset_key = 'pdf' if media_type == 'exam_pdf' else media_type
                asset_meta = official_assets.get(asset_key) or official_assets.get(media_type)
                if isinstance(asset_meta, dict) and asset_meta.get('rel_path'):
                    fp = self._safe_resolve(self.official_media_dir, asset_meta['rel_path'])
                    if fp is not None:
                        return fp, 'official', asset_meta
        return None

    def audio_metadata(self, exam_id: str, official_assets: dict[str, Any] | None = None) -> dict[str, Any] | None:
        resolved = self.resolve_media(exam_id, 'audio', official_assets)
        if not resolved:
            return None
        path, layer, meta = resolved
        return {
            'url': f'/api/exams/{exam_id}/audio',
            'filename': meta.get('original_filename') or path.name,
            'size': path.stat().st_size,
            'shared_with': meta.get('shared_with') or [],
            'source_layer': layer,
        }

    def media_flags(self, exam_id: str, official_assets: dict[str, Any] | None = None) -> dict[str, bool]:
        return {
            'has_exam_pdf': self.resolve_media(exam_id, 'exam_pdf', official_assets) is not None,
            'has_answer_pdf': self.resolve_media(exam_id, 'answer_pdf', official_assets) is not None,
            'has_audio': self.resolve_media(exam_id, 'audio', official_assets) is not None,
        }

    def resolve_figure(self, figure: dict[str, Any]) -> Path:
        raw = str((figure or {}).get('image_path') or '').replace('\\', '/').lstrip('/')
        if not raw or '..' in raw.split('/'):
            raise ValueError('试卷图表路径无效')
        # 1. Check inside workbench_data/local/media and workbench_data/official/media
        for base in (self.local_media_dir, self.official_media_dir, self.paths['official_figures'], self.data_dir):
            cand = (base / raw).resolve()
            if cand.is_relative_to(base.resolve()) and cand.suffix.lower() == '.png' and cand.is_file():
                return cand
            cand_name = (base / Path(raw).name).resolve()
            if cand_name.is_relative_to(base.resolve()) and cand_name.suffix.lower() == '.png' and cand_name.is_file():
                return cand_name
        # 2. Safe read-only fallback for legacy assets under ROOT/output
        legacy = (ROOT / raw).resolve()
        legacy_output = (ROOT / 'output').resolve()
        if legacy.is_relative_to(legacy_output) and legacy.suffix.lower() == '.png' and legacy.is_file():
            return legacy
        raise ValueError('试卷图表不存在')

    def import_local_media(
        self,
        exam_id: str,
        media_type: str,
        filename: str,
        content: bytes,
    ) -> dict[str, Any]:
        if not EXAM_ID_RE.fullmatch(exam_id):
            raise ValueError(f'试卷编号无效：{exam_id}')
        if media_type not in MEDIA_TYPE_ALLOWED_EXTS:
            raise ValueError(f'不支持的媒体类型：{media_type}')
        ext = Path(filename or '').suffix.lower()
        if ext not in MEDIA_TYPE_ALLOWED_EXTS[media_type]:
            allowed = ', '.join(sorted(MEDIA_TYPE_ALLOWED_EXTS[media_type]))
            raise ValueError(f'文件格式不支持（{ext or "无后缀"}），允许：{allowed}')
        if not content:
            raise ValueError('上传文件为空')
        if len(content) > MEDIA_TYPE_MAX_BYTES[media_type]:
            limit_mb = MEDIA_TYPE_MAX_BYTES[media_type] // (1024 * 1024)
            raise ValueError(f'文件超过大小上限（{limit_mb} MB）')
        if media_type in ('exam_pdf', 'answer_pdf'):
            # Verify PDF opens cleanly
            try:
                with fitz.open(stream=content, filetype='pdf') as doc:
                    page_count = len(doc)
                    if page_count < 1:
                        raise ValueError('PDF 页数为 0')
            except Exception as exc:
                raise ValueError(f'PDF 文件损坏或无法解析：{exc}') from exc

        digest = sha256_bytes(content)
        stored_name = f'{exam_id}-{media_type}-{digest[:10]}{ext}'
        rel_path = f'files/{stored_name}'
        target = self.local_media_dir / rel_path
        with self.lock:
            write_bytes_atomic(target, content)
            idx = self._read_index(self.local_index_path)
            exam_entry = idx.setdefault(exam_id, {})
            meta = {
                'rel_path': rel_path,
                'original_filename': Path(filename).name,
                'sha256': digest,
                'size': len(content),
                'imported_at': _utc_now(),
            }
            exam_entry[media_type] = meta
            self._write_index(self.local_index_path, idx)
        return {'exam_id': exam_id, 'media_type': media_type, 'source_layer': 'local', **meta}

    def delete_local_media(self, exam_id: str, media_type: str) -> bool:
        if media_type not in MEDIA_TYPE_ALLOWED_EXTS:
            raise ValueError(f'不支持的媒体类型：{media_type}')
        with self.lock:
            idx = self._read_index(self.local_index_path)
            exam_entry = idx.get(exam_id)
            if not isinstance(exam_entry, dict) or media_type not in exam_entry:
                return False
            rec = exam_entry.pop(media_type)
            if not exam_entry:
                idx.pop(exam_id, None)
            self._write_index(self.local_index_path, idx)
            fp = self._safe_resolve(self.local_media_dir, (rec or {}).get('rel_path', ''))
            if fp is not None:
                fp.unlink(missing_ok=True)
            return True

    def import_media_pack(self, folder_path: str | Path) -> dict[str, Any]:
        """Batch-import local media files from an external resource pack directory."""
        pack_dir = Path(folder_path)
        if not pack_dir.is_absolute():
            pack_dir = (ROOT / pack_dir).resolve()
        else:
            pack_dir = pack_dir.resolve()
        if not pack_dir.is_dir():
            raise ValueError(f'资源包目录不存在：{pack_dir}')

        imported = 0
        skipped = 0
        errors: list[str] = []

        # 1. If pack has index.json with {exams: {exam_id: {file | exam_pdf | answer_pdf | audio}}}
        idx_path = pack_dir / 'index.json'
        if idx_path.is_file():
            try:
                raw = read_json(idx_path)
                exams_map = raw.get('exams') if isinstance(raw, dict) else {}
                for eid, entry in (exams_map or {}).items():
                    if not EXAM_ID_RE.fullmatch(str(eid)) or not isinstance(entry, dict):
                        continue
                    # Support legacy audio index format: {"file": "...mp3"}
                    if 'file' in entry and isinstance(entry['file'], str):
                        src = (pack_dir / entry['file']).resolve()
                        if src.is_relative_to(pack_dir) and src.is_file():
                            try:
                                self.import_local_media(eid, 'audio', src.name, src.read_bytes())
                                imported += 1
                            except Exception as exc:
                                errors.append(f'{eid}/audio: {exc}')
                    for mtype in ('exam_pdf', 'answer_pdf', 'audio'):
                        mval = entry.get(mtype)
                        rel = mval.get('rel_path') if isinstance(mval, dict) else (mval if isinstance(mval, str) else None)
                        if not rel:
                            continue
                        src = (pack_dir / rel).resolve()
                        if src.is_relative_to(pack_dir) and src.is_file():
                            try:
                                self.import_local_media(eid, mtype, src.name, src.read_bytes())
                                imported += 1
                            except Exception as exc:
                                errors.append(f'{eid}/{mtype}: {exc}')
                return {'imported': imported, 'skipped': skipped, 'errors': errors}
            except Exception as exc:
                errors.append(f'读取 index.json 失败：{exc}')

        # 2. Convention-based scan: files named <exam_id>.mp3 / <exam_id>-exam.pdf / <exam_id>-answer.pdf / <exam_id>.pdf
        for fp in sorted(pack_dir.rglob('*')):
            if not fp.is_file():
                continue
            ext = fp.suffix.lower()
            m = re.match(r'^(cet[46]-20\d{2}-\d{2}-[123])(?:[-_](exam|answer|audio))?', fp.stem, re.I)
            if not m:
                skipped += 1
                continue
            eid = m.group(1).lower()
            hint = (m.group(2) or '').lower()
            mtype = None
            if ext in AUDIO_MEDIA_TYPES:
                mtype = 'audio'
            elif ext == '.pdf':
                mtype = 'answer_pdf' if hint == 'answer' or '答案' in fp.name else 'exam_pdf'
            if not mtype:
                skipped += 1
                continue
            try:
                self.import_local_media(eid, mtype, fp.name, fp.read_bytes())
                imported += 1
            except Exception as exc:
                errors.append(f'{fp.name}: {exc}')
        return {'imported': imported, 'skipped': skipped, 'errors': errors}

    def has_official_index(self) -> bool:
        return self.official_index_path.is_file()

    def read_official_index(self) -> dict[str, dict[str, Any]]:
        with self.lock:
            return self._read_index(self.official_index_path)

    def write_official_index(self, exams: dict[str, dict[str, Any]]) -> None:
        with self.lock:
            self._write_index(self.official_index_path, exams)

    def official_media_target(self, media_type: str, upstream_rel_path: str) -> tuple[str, Path]:
        subdir = OFFICIAL_MEDIA_SUBDIRS.get(media_type)
        if not subdir:
            raise ValueError(f'不支持的官方媒体类型：{media_type}')
        name = Path(str(upstream_rel_path or '').replace('\\', '/')).name
        if not name or name in ('.', '..'):
            raise ValueError(f'非法的官方媒体文件名：{upstream_rel_path}')
        rel = f'{subdir}/{name}'
        target = (self.official_media_dir / rel).resolve()
        if not target.is_relative_to(self.official_media_dir.resolve()):
            raise ValueError('非法的官方媒体路径')
        return rel, target

    def is_official_media_synced(
        self,
        exam_id: str,
        media_type: str,
        *,
        expected_sha256: str | None = None,
        expected_size: int | None = None,
        index: dict[str, dict[str, Any]] | None = None,
    ) -> bool:
        idx = index if index is not None else self.read_official_index()
        rec = (idx.get(exam_id) or {}).get(media_type)
        if not isinstance(rec, dict):
            return False
        fp = self._safe_resolve(self.official_media_dir, str(rec.get('rel_path') or ''))
        if fp is None:
            return False
        if expected_sha256 and rec.get('sha256') != expected_sha256:
            return False
        if expected_size and expected_size > 0 and fp.stat().st_size != expected_size:
            return False
        return True

    def find_synced_official_file(
        self,
        target_rel: str,
        *,
        expected_sha256: str | None = None,
        expected_size: int | None = None,
        index: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        """Return existing synced metadata if another exam already synced the exact same physical file."""
        fp = self._safe_resolve(self.official_media_dir, target_rel)
        if fp is None:
            return None
        actual_size = fp.stat().st_size
        if expected_size and expected_size > 0 and actual_size != expected_size:
            return None
        idx = index if index is not None else self.read_official_index()
        for entry in idx.values():
            if not isinstance(entry, dict):
                continue
            for rec in entry.values():
                if not isinstance(rec, dict) or rec.get('rel_path') != target_rel:
                    continue
                if expected_sha256 and rec.get('sha256') != expected_sha256:
                    continue
                return dict(rec)
        return None

    def prune_unreferenced_official_media(self, index: dict[str, dict[str, Any]]) -> int:
        """Remove physical files in official/media/{exam_pdfs,answer_pdfs,audio} no longer referenced by index."""
        referenced: set[str] = set()
        for entry in index.values():
            if not isinstance(entry, dict):
                continue
            for rec in entry.values():
                if isinstance(rec, dict) and rec.get('rel_path'):
                    referenced.add(str(rec['rel_path']).replace('\\', '/').lstrip('/'))

        removed = 0
        with self.lock:
            for subdir in ('exam_pdfs', 'answer_pdfs', 'audio'):
                folder = self.official_media_dir / subdir
                if not folder.is_dir():
                    continue
                for fp in sorted(folder.rglob('*')):
                    if not fp.is_file():
                        continue
                    if fp.name.endswith('.tmp'):
                        fp.unlink(missing_ok=True)
                        continue
                    rel = fp.relative_to(self.official_media_dir).as_posix()
                    if rel not in referenced:
                        fp.unlink(missing_ok=True)
                        removed += 1
        return removed

    def save_official_media_file(self, exam_id: str, media_type: str, rel_path: str, content: bytes, original_filename: str = '') -> None:
        cleaned = str(rel_path).replace('\\', '/').lstrip('/')
        target = (self.official_media_dir / cleaned).resolve()
        if not target.is_relative_to(self.official_media_dir.resolve()):
            raise ValueError('非法的官方媒体路径')
        with self.lock:
            write_bytes_atomic(target, content)
            idx = self._read_index(self.official_index_path)
            entry = idx.setdefault(exam_id, {})
            entry[media_type] = {
                'rel_path': cleaned,
                'original_filename': original_filename or Path(cleaned).name,
                'sha256': sha256_bytes(content),
                'size': len(content),
                'synced_at': _utc_now(),
            }
            self._write_index(self.official_index_path, idx)

    def summary(self, exam_ids: list[str]) -> dict[str, Any]:
        total = len(exam_ids)
        counts = {'exam_pdf': 0, 'answer_pdf': 0, 'audio': 0}
        local_counts = {'exam_pdf': 0, 'answer_pdf': 0, 'audio': 0}
        official_counts = {'exam_pdf': 0, 'answer_pdf': 0, 'audio': 0}
        for eid in exam_ids:
            for mtype in ('exam_pdf', 'answer_pdf', 'audio'):
                res = self.resolve_media(eid, mtype)
                if res:
                    counts[mtype] += 1
                    if res[1] == 'local':
                        local_counts[mtype] += 1
                    else:
                        official_counts[mtype] += 1

        def _dir_size(folder: Path) -> int:
            if not folder.is_dir():
                return 0
            return sum(p.stat().st_size for p in folder.rglob('*') if p.is_file())

        return {
            'total_exams': total,
            'coverage': counts,
            'official_coverage': official_counts,
            'local_overrides': local_counts,
            'disk_bytes': {
                'local_media': _dir_size(self.local_media_dir),
                'official_media': _dir_size(self.official_media_dir),
            },
        }

    @staticmethod
    def pdf_info(path: Path) -> dict[str, Any]:
        with fitz.open(path) as doc:
            return {
                'pages': [
                    {'number': idx + 1, 'width': float(page.rect.width), 'height': float(page.rect.height)}
                    for idx, page in enumerate(doc)
                ]
            }

    @staticmethod
    def pdf_page_png(path: Path, page_number: int, scale: float = 2.0) -> bytes:
        with fitz.open(path) as doc:
            if page_number < 1 or page_number > len(doc):
                raise ValueError('PDF 页码不存在')
            pix = doc[page_number - 1].get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            return pix.tobytes('png')


def migrate_legacy_assets(data_dir: Path | None = None, legacy_root: Path | None = None) -> dict[str, Any]:
    """Optional one-time helper to import legacy audio & local AI answers from output/library/."""
    base = (data_dir or DATA_DIR).resolve()
    src_root = (legacy_root or (ROOT / 'output' / 'library')).resolve()
    media = MediaStore(base)
    paths = ensure_data_dirs(base)
    stats = {'audio_imported': 0, 'answers_imported': 0, 'errors': []}

    # 1. Legacy audio
    audio_dir = src_root / 'audio'
    if audio_dir.is_dir() and (audio_dir / 'index.json').is_file():
        res = media.import_media_pack(audio_dir)
        stats['audio_imported'] = res['imported']
        stats['errors'].extend(res['errors'])

    # 2. Legacy generated answers
    old_docs = src_root / 'answers' / 'documents'
    if old_docs.is_dir():
        for exam_dir in sorted(old_docs.iterdir()):
            if not exam_dir.is_dir() or not EXAM_ID_RE.fullmatch(exam_dir.name):
                continue
            target_dir = paths['local_answers'] / exam_dir.name
            target_dir.mkdir(parents=True, exist_ok=True)
            for doc_file in sorted(exam_dir.glob('*.json')):
                dst = target_dir / doc_file.name
                if not dst.exists():
                    shutil.copy2(doc_file, dst)
                    stats['answers_imported'] += 1
    return stats
