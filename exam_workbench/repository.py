"""Two-layer OverlayRepository: read-only official baseline + user local override layer."""
from __future__ import annotations

import json
import re
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any

from .config import DATA_DIR, ensure_data_dirs, read_json, write_bytes_atomic, write_json
from .exam_parts import PART_KEYS, get_part_data, set_part_data, sha256_bytes, sort_answer_units

EXAM_ID_RE = re.compile(r'^cet[46]-20\d{2}-\d{2}-[123]$')
ANSWER_UNIT_RE = re.compile(r'^(writing|reading_[ab]|reading_c-\d+|translation)$')

DOMAIN_FILES = {
    'community_patches': 'community_patches.json',
    'feedback_status': 'feedback_status.json',
    'submissions_status': 'submissions_status.json',
    'system_roadmap': 'system_roadmap.json',
    'system_changelog': 'system_changelog.json',
    'system_feedback_status': 'system_feedback_status.json',
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


class OverlayRepository:
    """Thread-safe repository enforcing strict separation between official/ and local/ layers."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.paths = ensure_data_dirs(data_dir or DATA_DIR)
        self.data_dir = self.paths['data_dir']
        self.official_dir = self.paths['official']
        self.official_exams_dir = self.paths['official_exams']
        self.official_manifest_path = self.official_dir / 'manifest.json'
        self.local_overrides_dir = self.paths['local_overrides']
        self.local_answers_dir = self.paths['local_answers']
        self.local_config_dir = self.paths['local_config']
        self.lock = RLock()

    @staticmethod
    def _validate_exam_id(exam_id: str) -> str:
        eid = str(exam_id or '').strip()
        if not EXAM_ID_RE.fullmatch(eid):
            raise ValueError(f'试卷编号无效：{exam_id}')
        return eid

    # ------------------------------------------------------------------
    # Official baseline layer (read by all; written ONLY by SyncService)
    # ------------------------------------------------------------------
    def get_official_manifest(self) -> dict[str, Any] | None:
        with self.lock:
            if not self.official_manifest_path.is_file():
                return None
            return read_json(self.official_manifest_path)

    def write_official_manifest(self, manifest: dict[str, Any]) -> None:
        with self.lock:
            write_json(self.official_manifest_path, manifest)

    def list_official_exam_ids(self) -> list[str]:
        with self.lock:
            if not self.official_exams_dir.is_dir():
                return []
            return sorted(p.stem for p in self.official_exams_dir.glob('*.json') if EXAM_ID_RE.fullmatch(p.stem))

    def get_official_package(self, exam_id: str) -> dict[str, Any] | None:
        eid = self._validate_exam_id(exam_id)
        path = self.official_exams_dir / f'{eid}.json'
        with self.lock:
            if not path.is_file():
                return None
            return read_json(path)

    def write_official_package_bytes(self, exam_id: str, raw_bytes: bytes, expected_sha256: str | None = None) -> str:
        eid = self._validate_exam_id(exam_id)
        actual_sha = sha256_bytes(raw_bytes)
        if expected_sha256 and actual_sha != expected_sha256:
            raise ValueError(f'试卷 {eid} SHA256 校验失败：期望 {expected_sha256[:12]}，实际 {actual_sha[:12]}')
        parsed = json.loads(raw_bytes.decode('utf-8'))
        if not isinstance(parsed, dict) or not isinstance(parsed.get('official'), dict):
            raise ValueError(f'试卷 {eid} 官方包格式无效：缺少 official 对象')
        with self.lock:
            write_bytes_atomic(self.official_exams_dir / f'{eid}.json', raw_bytes)
        return actual_sha

    def delete_official_package(self, exam_id: str) -> bool:
        eid = self._validate_exam_id(exam_id)
        path = self.official_exams_dir / f'{eid}.json'
        with self.lock:
            if path.is_file():
                path.unlink(missing_ok=True)
                return True
            return False

    def get_official_domain(self, domain: str) -> dict[str, Any]:
        filename = DOMAIN_FILES.get(domain)
        if not filename:
            raise ValueError(f'未知的官方领域快照：{domain}')
        path = self.official_dir / filename
        with self.lock:
            if not path.is_file():
                return {'release_id': None, 'updated_at': None, 'items': []}
            try:
                data = read_json(path)
                return data if isinstance(data, dict) else {'items': []}
            except Exception:
                return {'items': []}

    def write_official_domain_bytes(self, domain: str, raw_bytes: bytes, expected_sha256: str | None = None) -> str:
        filename = DOMAIN_FILES.get(domain)
        if not filename:
            raise ValueError(f'未知的官方领域快照：{domain}')
        actual_sha = sha256_bytes(raw_bytes)
        if expected_sha256 and actual_sha != expected_sha256:
            raise ValueError(f'领域快照 {domain} SHA256 校验失败')
        json.loads(raw_bytes.decode('utf-8'))
        with self.lock:
            write_bytes_atomic(self.official_dir / filename, raw_bytes)
        return actual_sha

    def save_official_domain(self, domain: str, data: dict[str, Any]) -> str:
        raw_bytes = json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')
        return self.write_official_domain_bytes(domain, raw_bytes)

    # ------------------------------------------------------------------
    # Local override layer (user edits & applied community patches)
    # ------------------------------------------------------------------
    def list_overrides(self) -> dict[str, dict[str, Any]]:
        with self.lock:
            out: dict[str, dict[str, Any]] = {}
            if not self.local_overrides_dir.is_dir():
                return out
            for fp in sorted(self.local_overrides_dir.glob('*.json')):
                if not EXAM_ID_RE.fullmatch(fp.stem):
                    continue
                try:
                    rec = read_json(fp)
                    if isinstance(rec, dict):
                        out[fp.stem] = rec
                except Exception:
                    continue
            return out

    def get_override(self, exam_id: str) -> dict[str, Any] | None:
        eid = self._validate_exam_id(exam_id)
        fp = self.local_overrides_dir / f'{eid}.json'
        with self.lock:
            if not fp.is_file():
                return None
            return read_json(fp)

    @staticmethod
    def _validate_unit_id(unit_id: str) -> str:
        uid = str(unit_id or '').strip()
        if not ANSWER_UNIT_RE.fullmatch(uid):
            raise ValueError(f'答案单元编号无效：{unit_id}')
        return uid

    def list_local_answers(self, exam_id: str) -> dict[str, dict[str, Any]]:
        eid = self._validate_exam_id(exam_id)
        folder = self.local_answers_dir / eid
        with self.lock:
            out: dict[str, dict[str, Any]] = {}
            if not folder.is_dir():
                return out
            for fp in sorted(folder.glob('*.json')):
                if not ANSWER_UNIT_RE.fullmatch(fp.stem):
                    continue
                try:
                    doc = read_json(fp)
                    if isinstance(doc, dict):
                        out[fp.stem] = doc
                except Exception:
                    continue
            return {uid: out[uid] for uid in sort_answer_units(out.keys())}

    def list_all_local_answer_exam_ids(self) -> list[str]:
        with self.lock:
            if not self.local_answers_dir.is_dir():
                return []
            ids: list[str] = []
            for d in sorted(self.local_answers_dir.iterdir()):
                if not d.is_dir() or not EXAM_ID_RE.fullmatch(d.name):
                    continue
                if any(ANSWER_UNIT_RE.fullmatch(p.stem) for p in d.glob('*.json')):
                    ids.append(d.name)
            return ids

    def get_local_answer(self, exam_id: str, unit_id: str) -> dict[str, Any] | None:
        eid = self._validate_exam_id(exam_id)
        uid = self._validate_unit_id(unit_id)
        fp = self.local_answers_dir / eid / f'{uid}.json'
        with self.lock:
            if not fp.is_file():
                return None
            return read_json(fp)

    def save_local_answer(self, exam_id: str, unit_id: str, doc: dict[str, Any]) -> None:
        eid = self._validate_exam_id(exam_id)
        uid = self._validate_unit_id(unit_id)
        fp = self.local_answers_dir / eid / f'{uid}.json'
        with self.lock:
            fp.parent.mkdir(parents=True, exist_ok=True)
            write_json(fp, doc)

    def delete_local_answer(self, exam_id: str, unit_id: str) -> bool:
        eid = self._validate_exam_id(exam_id)
        uid = self._validate_unit_id(unit_id)
        fp = self.local_answers_dir / eid / f'{uid}.json'
        with self.lock:
            if fp.is_file():
                fp.unlink(missing_ok=True)
                return True
            return False

    def save_override(self, exam_id: str, record: dict[str, Any]) -> dict[str, Any]:
        eid = self._validate_exam_id(exam_id)
        now = _utc_now()
        to_save = deepcopy(record)
        to_save['exam_id'] = eid
        to_save.setdefault('created_at', now)
        to_save['updated_at'] = now
        parts_data = to_save.get('parts_data') or {}
        to_save['modified_parts'] = [p for p in PART_KEYS if p in parts_data]
        with self.lock:
            write_json(self.local_overrides_dir / f'{eid}.json', to_save)
        return to_save

    def delete_override(self, exam_id: str) -> bool:
        eid = self._validate_exam_id(exam_id)
        fp = self.local_overrides_dir / f'{eid}.json'
        with self.lock:
            if fp.is_file():
                fp.unlink(missing_ok=True)
                return True
            return False

    # ------------------------------------------------------------------
    # Merged Effective View (local override > official baseline)
    # ------------------------------------------------------------------
    def _build_effective_record(
        self,
        exam_id: str,
        official_pkg: dict[str, Any] | None,
        override: dict[str, Any] | None,
    ) -> dict[str, Any]:
        if official_pkg is None and override is None:
            raise ValueError(f'试卷不存在：{exam_id}')

        meta = deepcopy((official_pkg or {}).get('metadata') or (override or {}).get('metadata') or {})
        meta.setdefault('id', exam_id)
        if 'level' not in meta:
            m = re.match(r'^(cet[46])-(\d{4})-(\d{2})-([123])$', exam_id)
            if m:
                lv, yr, mo, st = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4))
                meta.update(level=lv, year=yr, month=mo, set_number=st)
                meta.setdefault('title', f"{yr}.{mo:02d} {'四级' if lv == 'cet4' else '六级'} · 第 {st} 套")
        meta.setdefault('page_start', 1)
        meta.setdefault('page_end', None)

        official_data = deepcopy((official_pkg or {}).get('official') or {})
        effective_data = deepcopy(official_data)
        official_rev = int((official_pkg or {}).get('revision') or 0)
        official_version = str((official_pkg or {}).get('version') or (f'v{official_rev}.0' if official_rev else ''))
        updated_at = (official_pkg or {}).get('updated_at')

        local_modified = False
        local_source = 'official'
        applied_patch_id = None
        modified_parts: list[str] = []
        sync_status = 'up_to_date'
        conflict_parts: list[str] = []
        base_revision = official_rev
        base_version = official_version
        pending_official_revision = None
        ignored_official_revision = None

        if override and (
            override.get('parts_data')
            or override.get('sync_status') == 'conflict'
            or override.get('conflict_parts')
            or override.get('conflict_answer_units')
        ):
            parts_data = override.get('parts_data') or {}
            for p in PART_KEYS:
                if p in parts_data:
                    set_part_data(effective_data, p, parts_data[p])
            modified_parts = [p for p in PART_KEYS if p in parts_data]
            local_modified = len(modified_parts) > 0
            local_source = override.get('source_type') or 'user_edit'
            applied_patch_id = override.get('applied_patch_id')
            base_revision = int(override.get('base_revision') or 0)
            base_version = str(override.get('base_version') or (f'v{base_revision}.0' if base_revision else ''))
            conflict_parts = list(override.get('conflict_parts') or [])
            pending_official_revision = override.get('pending_official_revision')
            ignored_official_revision = override.get('ignored_official_revision')
            if override.get('updated_at'):
                updated_at = override['updated_at']
            if conflict_parts or override.get('conflict_answer_units') or override.get('sync_status') == 'conflict':
                sync_status = 'conflict'
            elif local_modified:
                sync_status = 'local_ahead'
        elif official_pkg is None:
            sync_status = 'orphaned_local'

        return {
            'exam_id': exam_id,
            'exam_uid': str((official_pkg or {}).get('exam_uid') or ''),
            'metadata': meta,
            'official_data': official_data,
            'effective_data': effective_data,
            'omission_specs': deepcopy((official_pkg or {}).get('omission_specs') or []),
            'official_answers': deepcopy((official_pkg or {}).get('answers') or {}),
            'assets': deepcopy((official_pkg or {}).get('assets') or {}),
            'changelog': (official_pkg or {}).get('changelog') or '',
            'official_revision': official_rev,
            'official_version': official_version,
            'base_revision': base_revision,
            'base_version': base_version,
            'updated_at': updated_at,
            'local_modified': local_modified,
            'local_source': local_source,
            'applied_patch_id': applied_patch_id,
            'modified_parts': modified_parts,
            'sync_status': sync_status,
            'conflict_parts': conflict_parts,
            'conflict_answer_units': list((override or {}).get('conflict_answer_units') or []),
            'pending_official_revision': pending_official_revision,
            'ignored_official_revision': ignored_official_revision,
            'override': deepcopy(override),
        }

    def get_effective_exam(self, exam_id: str) -> dict[str, Any]:
        eid = self._validate_exam_id(exam_id)
        return self._build_effective_record(
            eid,
            self.get_official_package(eid),
            self.get_override(eid),
        )

    def list_effective_exams(self) -> list[dict[str, Any]]:
        official_ids = set(self.list_official_exam_ids())
        overrides = self.list_overrides()
        all_ids = sorted(official_ids | set(overrides.keys()))
        results: list[dict[str, Any]] = []
        for eid in all_ids:
            pkg = self.get_official_package(eid) if eid in official_ids else None
            ov = overrides.get(eid)
            if pkg is None and not (ov and ov.get('parts_data')):
                continue
            results.append(self._build_effective_record(eid, pkg, ov))
        return results

    def has_local_answers(self, exam_id: str) -> bool:
        folder = self.local_answers_dir / exam_id
        return folder.is_dir() and any(folder.glob('*.json'))

    def count_open_feedback_by_exam(self) -> dict[str, int]:
        doc = self.get_official_domain('feedback_status')
        counts: dict[str, int] = {}
        for item in doc.get('items') or []:
            if not isinstance(item, dict):
                continue
            if item.get('status') in ('pending', 'in_progress'):
                eid = item.get('exam_id')
                if eid:
                    counts[eid] = counts.get(eid, 0) + 1
        return counts

    def count_available_patches_by_exam(self) -> dict[str, int]:
        doc = self.get_official_domain('community_patches')
        counts: dict[str, int] = {}
        for item in doc.get('items') or []:
            if not isinstance(item, dict):
                continue
            if item.get('status') in ('available', 'active', 'compatible', 'conflict', 'pending'):
                eid = item.get('exam_id')
                if eid:
                    counts[eid] = counts.get(eid, 0) + 1
        return counts

    def prune_local_index_against_official(
        self,
        domain: str,
        index_path: Path,
        *,
        keep_predicate: Any = None,
    ) -> int:
        """Remove local index entries whose id is absent from the synced official domain."""
        if domain not in DOMAIN_FILES:
            return 0
        official_file = self.official_dir / DOMAIN_FILES[domain]
        if not official_file.is_file() or not index_path.is_file():
            return 0
        with self.lock:
            try:
                rows = read_json(index_path)
            except Exception:
                return 0
            if not isinstance(rows, list) or not rows:
                return 0
            official_doc = self.get_official_domain(domain)
            official_ids = {
                str(item.get('id'))
                for item in (official_doc.get('items') or [])
                if isinstance(item, dict) and item.get('id')
            }
            kept: list[Any] = []
            removed = 0
            for entry in rows:
                if not isinstance(entry, dict):
                    continue
                if keep_predicate is not None and keep_predicate(entry):
                    kept.append(entry)
                elif str(entry.get('id') or '') in official_ids:
                    kept.append(entry)
                else:
                    removed += 1
            if removed > 0:
                write_json(index_path, kept)
            return removed

    def reconcile_synced_domains(self, synced_domains: list[str]) -> dict[str, int]:
        """Prune local feedback/submission/system-feedback records missing from GitHub official snapshots."""
        pruned: dict[str, int] = {}
        domain_targets: dict[str, tuple[Path, Any]] = {
            'feedback_status': (self.paths['local_feedback'] / 'index.json', None),
            'submissions_status': (self.paths['local_submissions'] / 'index.json', None),
            'system_feedback_status': (
                self.paths['local_system_feedback'] / 'index.json',
                lambda it: it.get('delivery_status') == 'queued',
            ),
        }
        for domain in synced_domains:
            target = domain_targets.get(domain)
            if target is None:
                continue
            index_path, predicate = target
            count = self.prune_local_index_against_official(domain, index_path, keep_predicate=predicate)
            if count:
                pruned[domain] = count
        return pruned

    def sync_official_domains(self, transport: Any, domains: list[str]) -> dict[str, Any]:
        """Fetch official domain JSON files from transport, persist them, and reconcile local records."""
        synced: list[str] = []
        errors: list[str] = []
        for domain in domains:
            filename = DOMAIN_FILES.get(domain)
            if not filename:
                continue
            try:
                raw = transport.read_release_bytes(filename)
                self.write_official_domain_bytes(domain, raw)
                synced.append(domain)
            except FileNotFoundError:
                continue
            except Exception as exc:
                errors.append(f'{domain}: {exc}')
        pruned = self.reconcile_synced_domains(synced) if synced else {}
        return {'synced_domains': synced, 'pruned': pruned, 'errors': errors}
