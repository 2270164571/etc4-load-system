"""Stage 2: Official release version sync, SHA256 verification, 3-state merge & conflict resolution."""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock, RLock
from typing import Any

from .config import read_json, write_json
from .exam_parts import (
    ANSWER_UNIT_ORDER,
    MEDIA_TYPE_LABELS,
    PART_KEYS,
    PART_LABELS,
    answer_comparable_result,
    answer_unit_label,
    diff_answer_units,
    diff_exam_media,
    diff_exam_parts,
    diff_part_fields,
    get_part_data,
    sanitize_exam_content,
    set_part_data,
    sort_answer_units,
    validate_part_structure,
)
from .media_store import OFFICIAL_MEDIA_TYPES, MediaStore
from .preview import layout_blocks
from .repository import DOMAIN_FILES, OverlayRepository
from .transport import SyncConfigStore, SyncTransport, build_configured_transport

logger = logging.getLogger(__name__)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


class SyncService:
    """Manages downstream sync from admin releases into official/ with safe local conflict handling."""

    def __init__(
        self,
        repo: OverlayRepository,
        config_store: SyncConfigStore,
        media: MediaStore,
        catalogue,
        telemetry=None,
    ) -> None:
        self.repo = repo
        self.config_store = config_store
        self.media = media
        self.catalogue = catalogue
        self.telemetry = telemetry
        self.state_path = repo.local_config_dir / 'sync_state.json'
        self.lock = RLock()
        self._progress: dict[str, Any] = {
            'running': False,
            'phase': 'idle',
            'total_files': 0,
            'completed_files': 0,
            'total_bytes': 0,
            'completed_bytes': 0,
            'current_file': '',
        }

    def get_transport(self) -> SyncTransport:
        return build_configured_transport(self.config_store)

    def _read_state(self) -> dict[str, Any]:
        if not self.state_path.is_file():
            return {}
        try:
            data = read_json(self.state_path)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_state(self, updates: dict[str, Any]) -> dict[str, Any]:
        cur = self._read_state()
        cur.update(updates)
        write_json(self.state_path, cur)
        return cur

    def get_status(self) -> dict[str, Any]:
        manifest = self.repo.get_official_manifest() or {}
        state = self._read_state()
        settings = self.config_store.get_sync_settings()
        overrides = self.repo.list_overrides()
        conflicts = [
            eid
            for eid, ov in overrides.items()
            if ov.get('sync_status') == 'conflict'
            or bool(ov.get('conflict_parts'))
            or bool(ov.get('conflict_answer_units'))
        ]
        local_modified = [eid for eid, ov in overrides.items() if bool(ov.get('parts_data'))]
        local_changes = self._collect_local_changes(overrides)
        local_answer_exams = [item for item in local_changes if item['modified_answer_units']]
        local_answer_units_total = sum(len(item['modified_answer_units']) for item in local_answer_exams)
        local_media_exams = [item for item in local_changes if item['modified_media']]
        return {
            'mode': settings.get('mode', 'local_dir'),
            'auto_check_on_startup': bool(settings.get('auto_check_on_startup', True)),
            'official_release_id': manifest.get('release_id'),
            'official_release_version': manifest.get('release_version') or (f"v{manifest['release_major']}" if manifest.get('release_major') else None),
            'official_release_major': manifest.get('release_major'),
            'official_published_at': manifest.get('published_at'),
            'official_exam_count': len(self.repo.list_official_exam_ids()),
            'local_modified_count': len(local_modified),
            'local_answer_exam_count': len(local_answer_exams),
            'local_answer_unit_count': local_answer_units_total,
            'local_media_exam_count': len(local_media_exams),
            'local_changes': local_changes,
            'conflict_count': len(conflicts),
            'conflict_exam_ids': sorted(conflicts),
            'last_check_at': state.get('last_check_at'),
            'last_sync_at': state.get('last_sync_at'),
            'last_check_summary': state.get('last_check_summary'),
            'last_pull_summary': state.get('last_pull_summary'),
            'last_patch_notices': state.get('last_patch_notices') or [],
            'sync_progress': dict(self._progress),
        }

    @staticmethod
    def _clip_diff_value(val: Any, max_len: int = 220) -> Any:
        if val is None or isinstance(val, (bool, int, float)):
            return val
        if isinstance(val, str):
            return val if len(val) <= max_len else val[:max_len] + '…'
        encoded = json.dumps(val, ensure_ascii=False)
        return val if len(encoded) <= max_len else encoded[:max_len] + '…'

    @classmethod
    def _compact_fields(cls, fields: list[dict[str, Any]], limit: int = 16) -> list[dict[str, Any]]:
        return [
            {
                'path': str(f.get('path') or ''),
                'before': cls._clip_diff_value(f.get('before')),
                'after': cls._clip_diff_value(f.get('after')),
            }
            for f in (fields or [])[:limit]
        ]

    @classmethod
    def _compact_part_diffs(cls, diffs: list[dict[str, Any]], *, include_values: bool = False) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for d in diffs:
            before_val = d.get('before')
            after_val = d.get('after')
            if before_val is None and after_val is not None:
                ctype = 'added'
            elif before_val is not None and after_val is None:
                ctype = 'removed'
            else:
                ctype = 'modified'
            item: dict[str, Any] = {
                'part': d['part'],
                'label': d['label'],
                'change_type': ctype,
                'change_count': d['change_count'],
                'summary': f"{d['label']}修改 {d['change_count']} 处字段",
                'fields': cls._compact_fields(d.get('fields') or []),
            }
            if include_values and ctype == 'modified':
                item['before'] = before_val
                item['after'] = after_val
            out.append(item)
        return out

    @classmethod
    def _compact_answer_diffs(cls, diffs: list[dict[str, Any]], *, include_values: bool = False) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for d in diffs:
            ctype = d.get('change_type', 'modified')
            item: dict[str, Any] = {
                'unit_id': d['unit_id'],
                'label': d['label'],
                'change_type': ctype,
                'change_count': d['change_count'],
                'summary': d.get('summary') or f"{d['label']}修改 {d['change_count']} 处字段",
                'fields': cls._compact_fields(d.get('fields') or []),
            }
            if include_values and ctype == 'modified':
                item['before'] = d.get('before')
                item['after'] = d.get('after')
            out.append(item)
        return out

    @staticmethod
    def _diff_exam_media(
        before_assets: dict[str, Any] | None,
        after_assets: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        return diff_exam_media(before_assets, after_assets)

    def _collect_local_changes(self, overrides: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        local_media_idx = self.media.read_local_index()
        official_media_idx = self.media.read_official_index()
        exam_ids = sorted(set(overrides.keys()) | set(self.repo.list_all_local_answer_exam_ids()) | set(local_media_idx.keys()))
        items: list[dict[str, Any]] = []
        for eid in exam_ids:
            ov = overrides.get(eid) or {}
            parts_data = ov.get('parts_data') or {}
            local_answers = self.repo.list_local_answers(eid)
            local_media_entry = local_media_idx.get(eid) or {}
            if not parts_data and not local_answers and not local_media_entry:
                continue
            pkg = self.repo.get_official_package(eid) or {}
            official_data = pkg.get('official') or {}
            official_answers = pkg.get('answers') or {}
            title = (pkg.get('metadata') or {}).get('title') or (ov.get('metadata') or {}).get('title') or eid

            part_diffs: list[dict[str, Any]] = []
            if parts_data:
                eff_doc = deepcopy(official_data)
                for p, val in parts_data.items():
                    if p in PART_KEYS:
                        if p.startswith('reading_'):
                            eff_doc.setdefault('reading', {})['section_' + p[-1]] = deepcopy(val)
                        else:
                            eff_doc[p] = deepcopy(val)
                part_diffs = self._compact_part_diffs(diff_exam_parts(official_data, eff_doc), include_values=True)
                for pd in part_diffs:
                    if pd.get('change_type') == 'modified':
                        b_part = pd.get('before')
                        a_part = pd.get('after')
                        base_part_doc = set_part_data({}, pd['part'], deepcopy(b_part)) if b_part is not None else {}
                        part_doc = set_part_data({}, pd['part'], deepcopy(a_part)) if a_part is not None else {}
                        pd['base_preview'] = {'title': '', 'layout_blocks': layout_blocks(base_part_doc, eid)}
                        pd['preview'] = {'title': '', 'layout_blocks': layout_blocks(part_doc, eid)}

            # For sparse local answers overlay, compare only units present in local/answers/{eid}/
            scoped_official_answers = {uid: official_answers[uid] for uid in local_answers if uid in official_answers}
            raw_ans_diffs = diff_answer_units(scoped_official_answers, local_answers, ignore_source_meta=True)
            ans_diffs = self._compact_answer_diffs(raw_ans_diffs, include_values=True)

            off_media_entry = official_media_idx.get(eid) or (pkg.get('assets') or {})
            scoped_off_media = {m: off_media_entry[m] for m in local_media_entry if m in off_media_entry}
            media_diffs = self._diff_exam_media(scoped_off_media, local_media_entry)

            if not part_diffs and not ans_diffs and not media_diffs:
                continue
            mod_parts = [d['part'] for d in part_diffs]
            mod_ans = [d['unit_id'] for d in ans_diffs]
            mod_media = [d['media_type'] for d in media_diffs]
            items.append({
                'exam_id': eid,
                'title': title,
                'sync_status': ov.get('sync_status') or ('conflict' if ov.get('conflict_answer_units') else 'local_ahead'),
                'modified_parts': mod_parts,
                'modified_part_labels': [PART_LABELS.get(p, p) for p in mod_parts],
                'part_diffs': part_diffs,
                'modified_answer_units': mod_ans,
                'modified_answer_labels': [answer_unit_label(u) for u in mod_ans],
                'answer_diffs': ans_diffs,
                'modified_media': mod_media,
                'modified_media_labels': [d['label'] for d in media_diffs],
                'media_diffs': media_diffs,
                'updated_at': ov.get('updated_at'),
            })
        return items

    def _inspect_media_diff(self, upstream_exams: dict[str, dict[str, Any]]) -> dict[str, Any]:
        """Compare upstream manifest media assets against local official/media/index.json."""
        official_idx = self.media.read_official_index()
        pending_unique: dict[tuple[str, str], int] = {}
        pending_by_type: dict[str, dict[tuple[str, str], int]] = {m: {} for m in OFFICIAL_MEDIA_TYPES}
        added_count = 0
        updated_count = 0
        removed_count = 0
        by_type_counts: dict[str, dict[str, int]] = {
            m: {'added_count': 0, 'updated_count': 0, 'removed_count': 0}
            for m in OFFICIAL_MEDIA_TYPES
        }
        changed_exam_ids: set[str] = set()

        for eid, u in sorted(upstream_exams.items()):
            assets = u.get('assets') or {}
            local_entry = official_idx.get(eid) or {}
            for mtype in OFFICIAL_MEDIA_TYPES:
                meta = assets.get(mtype)
                if isinstance(meta, dict) and meta.get('rel_path'):
                    rel = str(meta['rel_path']).replace('\\', '/').lstrip('/')
                    sha = str(meta.get('sha256') or '') or None
                    size = int(meta.get('size') or 0)
                    if self.media.is_official_media_synced(
                        eid, mtype, expected_sha256=sha, expected_size=size, index=official_idx
                    ):
                        continue
                    target_rel, _ = self.media.official_media_target(mtype, rel)
                    # If another exam already synced the exact same file locally, no download is needed
                    if self.media.find_synced_official_file(
                        target_rel, expected_sha256=sha, expected_size=size, index=official_idx
                    ):
                        continue
                    key = (target_rel, sha or rel)
                    if key not in pending_unique:
                        pending_unique[key] = size
                        if mtype in local_entry:
                            updated_count += 1
                        else:
                            added_count += 1
                    if key not in pending_by_type[mtype]:
                        pending_by_type[mtype][key] = size
                        if mtype in local_entry:
                            by_type_counts[mtype]['updated_count'] += 1
                        else:
                            by_type_counts[mtype]['added_count'] += 1
                    changed_exam_ids.add(eid)
                elif mtype in local_entry:
                    removed_count += 1
                    by_type_counts[mtype]['removed_count'] += 1
                    changed_exam_ids.add(eid)

        for eid, local_entry in official_idx.items():
            if eid not in upstream_exams and isinstance(local_entry, dict):
                for mtype in OFFICIAL_MEDIA_TYPES:
                    if mtype in local_entry:
                        removed_count += 1
                        by_type_counts[mtype]['removed_count'] += 1

        by_type_summary = {
            m: {
                'pending_count': len(pending_by_type[m]),
                'pending_bytes': sum(pending_by_type[m].values()),
                'added_count': by_type_counts[m]['added_count'],
                'updated_count': by_type_counts[m]['updated_count'],
                'removed_count': by_type_counts[m]['removed_count'],
            }
            for m in OFFICIAL_MEDIA_TYPES
        }

        return {
            'pending_count': len(pending_unique),
            'pending_bytes': sum(pending_unique.values()),
            'added_count': added_count,
            'updated_count': updated_count,
            'removed_count': removed_count,
            'by_type': by_type_summary,
            'changed_exam_ids': sorted(changed_exam_ids),
        }

    @staticmethod
    def _is_exam_uid_replaced(
        local_entry: dict[str, Any] | None,
        upstream_entry: dict[str, Any] | None,
    ) -> bool:
        if not isinstance(local_entry, dict) or not isinstance(upstream_entry, dict):
            return False
        l_uid = str(local_entry.get('exam_uid') or '').strip()
        u_uid = str(upstream_entry.get('exam_uid') or '').strip()
        if l_uid and u_uid:
            return l_uid != u_uid
        if u_uid and not l_uid:
            changelog = str(upstream_entry.get('changelog') or '')
            if upstream_entry.get('replaced') or '删除重建' in changelog:
                return True
        return False

    @classmethod
    def _exam_body_changed(cls, local_entry: dict[str, Any], upstream_entry: dict[str, Any]) -> bool:
        if cls._is_exam_uid_replaced(local_entry, upstream_entry):
            return True
        l_body = local_entry.get('body_sha256')
        u_body = upstream_entry.get('body_sha256')
        if l_body and u_body:
            return l_body != u_body or local_entry.get('revision') != upstream_entry.get('revision')
        return (
            local_entry.get('content_sha256') != upstream_entry.get('content_sha256')
            or local_entry.get('revision') != upstream_entry.get('revision')
        )

    def check_update(self, *, emit_telemetry: bool = True, include_diffs: bool = False) -> dict[str, Any]:
        transport = self.get_transport()
        upstream = transport.read_release_json('manifest.json')
        local = self.repo.get_official_manifest() or {}
        overrides = self.repo.list_overrides()

        local_exams = {e['exam_id']: e for e in (local.get('exams') or []) if isinstance(e, dict) and e.get('exam_id')}
        upstream_exams = {e['exam_id']: e for e in (upstream.get('exams') or []) if isinstance(e, dict) and e.get('exam_id')}

        added: list[dict[str, Any]] = []
        modified: list[dict[str, Any]] = []
        deleted: list[dict[str, Any]] = []

        prefetched_upstream_pkgs: dict[str, dict[str, Any] | None] = {}
        if include_diffs:
            changed_patches = [
                (eid, u.get('patch_rel_path') or f'patches/{eid}.json')
                for eid, u in sorted(upstream_exams.items())
                if eid in local_exams and self._exam_body_changed(local_exams[eid], u)
            ]
            if len(changed_patches) == 1:
                eid, patch_rel = changed_patches[0]
                try:
                    prefetched_upstream_pkgs[eid] = transport.read_release_json(patch_rel)
                except Exception:
                    prefetched_upstream_pkgs[eid] = None
            elif len(changed_patches) > 1:
                def _fetch_diff_pkg(item: tuple[str, str]) -> tuple[str, dict[str, Any] | None]:
                    item_eid, item_rel = item
                    try:
                        return item_eid, transport.read_release_json(item_rel)
                    except Exception:
                        return item_eid, None

                with ThreadPoolExecutor(max_workers=min(8, len(changed_patches)), thread_name_prefix='wb-diff-fetch') as pool:
                    for item_eid, pkg in pool.map(_fetch_diff_pkg, changed_patches):
                        prefetched_upstream_pkgs[item_eid] = pkg

        for eid, u in sorted(upstream_exams.items()):
            l = local_exams.get(eid)
            if l is None:
                ans_units = list((u.get('assets') or {}).get('answers_units') or u.get('changed_answer_units') or [])
                added.append({
                    'exam_id': eid,
                    'exam_uid': u.get('exam_uid') or None,
                    'title': u.get('title') or eid,
                    'revision': u.get('revision', 0),
                    'version': u.get('version') or f"v{u.get('revision', 1)}.0",
                    'changelog': u.get('changelog') or '',
                    'changed_parts': u.get('changed_parts') or [],
                    'changed_part_labels': [PART_LABELS.get(p, p) for p in (u.get('changed_parts') or [])],
                    'changed_answer_units': ans_units,
                    'changed_answer_labels': [answer_unit_label(uid) for uid in ans_units],
                    'answer_changelog': u.get('answer_changelog') or '',
                })
                continue
            if self._exam_body_changed(l, u):
                is_replaced = self._is_exam_uid_replaced(l, u)
                u_uid = str(u.get('exam_uid') or '').strip()
                ov = overrides.get(eid)
                ov_parts = list((ov or {}).get('modified_parts') or [])
                u_parts = list(u.get('changed_parts') or [])
                u_ans_units = list(u.get('changed_answer_units') or [])
                u_ans_changelog = str(u.get('answer_changelog') or '')

                part_diffs: list[dict[str, Any]] = []
                answer_diffs: list[dict[str, Any]] = []
                patch_rel = u.get('patch_rel_path') or f'patches/{eid}.json'
                local_pkg: dict[str, Any] | None = None
                upstream_pkg: dict[str, Any] | None = None
                if include_diffs:
                    local_pkg = self.repo.get_official_package(eid)
                    upstream_pkg = prefetched_upstream_pkgs.get(eid)

                    if isinstance(local_pkg, dict) and isinstance(upstream_pkg, dict):
                        if not is_replaced and self._is_exam_uid_replaced(local_pkg, upstream_pkg):
                            is_replaced = True
                        raw_part_diffs = diff_exam_parts(local_pkg.get('official') or {}, upstream_pkg.get('official') or {})
                        part_diffs = self._compact_part_diffs(raw_part_diffs)
                        if not u_parts and raw_part_diffs:
                            u_parts = [d['part'] for d in raw_part_diffs]

                        raw_ans_diffs = diff_answer_units(local_pkg.get('answers') or {}, upstream_pkg.get('answers') or {})
                        answer_diffs = self._compact_answer_diffs(raw_ans_diffs)
                        if raw_ans_diffs:
                            u_ans_units = [d['unit_id'] for d in raw_ans_diffs]
                            if not u_ans_changelog:
                                u_ans_changelog = '；'.join(d['summary'] for d in answer_diffs)

                local_answers = self.repo.list_local_answers(eid)
                ignored_rev = (ov or {}).get('ignored_official_revision')
                ignored_uid = str((ov or {}).get('ignored_official_exam_uid') or '').strip()
                ignored_ans_rev = (ov or {}).get('ignored_answer_official_revision')
                ignored_ans_uid = str((ov or {}).get('ignored_answer_official_exam_uid') or '').strip()
                ignore_parts_matches = (
                    not is_replaced
                    and ignored_rev == u.get('revision')
                    and (not ignored_uid or not u_uid or ignored_uid == u_uid)
                )
                ignore_ans_matches = (
                    not is_replaced
                    and ignored_ans_rev == u.get('revision')
                    and (not ignored_ans_uid or not u_uid or ignored_ans_uid == u_uid)
                )
                will_part_conflict = bool(
                    ov_parts
                    and not ignore_parts_matches
                    and (is_replaced or not u_parts or bool(set(ov_parts) & set(u_parts)))
                )
                will_answer_conflict = False
                if local_answers and not ignore_ans_matches:
                    if is_replaced:
                        if isinstance(upstream_pkg, dict):
                            up_answers = upstream_pkg.get('answers') or {}
                            for uid, loc_doc in local_answers.items():
                                loc_val = answer_comparable_result(loc_doc, ignore_source_meta=True)
                                up_val = answer_comparable_result(up_answers.get(uid), ignore_source_meta=True)
                                if uid not in up_answers or loc_val != up_val:
                                    will_answer_conflict = True
                                    break
                        else:
                            will_answer_conflict = True
                    elif u_ans_units:
                        if isinstance(upstream_pkg, dict):
                            up_answers = upstream_pkg.get('answers') or {}
                            old_answers = (local_pkg or {}).get('answers') or {}
                            for uid in u_ans_units:
                                if uid not in local_answers:
                                    continue
                                loc_val = answer_comparable_result(local_answers[uid], ignore_source_meta=True)
                                up_val = answer_comparable_result(up_answers.get(uid), ignore_source_meta=True)
                                old_val = answer_comparable_result(old_answers.get(uid), ignore_source_meta=True)
                                if loc_val != up_val and (uid not in old_answers or loc_val != old_val):
                                    will_answer_conflict = True
                                    break
                        else:
                            will_answer_conflict = bool(set(local_answers.keys()) & set(u_ans_units))

                will_conflict = will_part_conflict or will_answer_conflict
                modified.append({
                    'exam_id': eid,
                    'exam_uid': u_uid or None,
                    'local_exam_uid': str(l.get('exam_uid') or '').strip() or None,
                    'upstream_exam_uid': u_uid or None,
                    'replaced': is_replaced,
                    'title': u.get('title') or eid,
                    'local_revision': l.get('revision', 0),
                    'upstream_revision': u.get('revision', 0),
                    'local_version': l.get('version') or f"v{l.get('revision', 0)}.0",
                    'upstream_version': u.get('version') or f"v{u.get('revision', 0)}.0",
                    'changelog': u.get('changelog') or '',
                    'changed_parts': u_parts,
                    'changed_part_labels': [PART_LABELS.get(p, p) for p in u_parts],
                    'part_diffs': part_diffs,
                    'changed_answer_units': u_ans_units,
                    'changed_answer_labels': [answer_unit_label(uid) for uid in u_ans_units],
                    'answer_changelog': u_ans_changelog,
                    'answer_diffs': answer_diffs,
                    'local_modified': bool(ov_parts),
                    'local_answer_modified': bool(local_answers),
                    'will_part_conflict': will_part_conflict,
                    'will_answer_conflict': will_answer_conflict,
                    'will_conflict': will_conflict,
                    'has_body_change': True,
                    'diffs_loaded': bool(include_diffs),
                    'patch_rel_path': patch_rel,
                })

        for eid, l in sorted(local_exams.items()):
            if eid not in upstream_exams:
                deleted.append({
                    'exam_id': eid,
                    'title': l.get('title') or eid,
                    'local_revision': l.get('revision', 0),
                    'local_version': l.get('version') or f"v{l.get('revision', 0)}.0",
                    'local_modified': bool((overrides.get(eid) or {}).get('parts_data')),
                })

        local_domains = local.get('domains') or {}
        upstream_domains = upstream.get('domains') or {}
        domains_changed = [
            name
            for name in DOMAIN_FILES
            if (upstream_domains.get(name) or {}).get('sha256')
            and (upstream_domains.get(name) or {}).get('sha256') != (local_domains.get(name) or {}).get('sha256')
        ]

        local_rel_ver = local.get('release_version') or (f"v{local['release_major']}" if local.get('release_major') else None)
        upstream_rel_ver = upstream.get('release_version') or (f"v{upstream['release_major']}" if upstream.get('release_major') else None)
        media_diff = self._inspect_media_diff(upstream_exams)
        official_idx = self.media.read_official_index()
        modified_ids = {item['exam_id'] for item in modified}
        for item in added:
            u = upstream_exams.get(item['exam_id']) or {}
            m_diffs = self._diff_exam_media({}, u.get('assets'))
            item['changed_media'] = [d['media_type'] for d in m_diffs]
            item['changed_media_labels'] = [d['label'] for d in m_diffs]
        for item in modified:
            eid = item['exam_id']
            l_entry = local_exams.get(eid) or {}
            u_entry = upstream_exams.get(eid) or {}
            l_assets = l_entry.get('assets') or official_idx.get(eid) or {}
            m_diffs = self._diff_exam_media(l_assets, u_entry.get('assets'))
            item['changed_media'] = [d['media_type'] for d in m_diffs]
            item['changed_media_labels'] = [d['label'] for d in m_diffs]
            item['media_changelog'] = '；'.join(d['summary'] for d in m_diffs)
            item['media_diffs'] = m_diffs
        for eid in media_diff['changed_exam_ids']:
            if eid in modified_ids or eid not in local_exams or eid not in upstream_exams:
                continue
            l_entry = local_exams[eid]
            u_entry = upstream_exams[eid]
            l_assets = l_entry.get('assets') or official_idx.get(eid) or {}
            m_diffs = self._diff_exam_media(l_assets, u_entry.get('assets'))
            if not m_diffs:
                continue
            modified.append({
                'exam_id': eid,
                'exam_uid': str(u_entry.get('exam_uid') or '').strip() or None,
                'local_exam_uid': str(l_entry.get('exam_uid') or '').strip() or None,
                'upstream_exam_uid': str(u_entry.get('exam_uid') or '').strip() or None,
                'replaced': False,
                'title': u_entry.get('title') or eid,
                'local_revision': l_entry.get('revision', 0),
                'upstream_revision': u_entry.get('revision', 0),
                'local_version': l_entry.get('version') or f"v{l_entry.get('revision', 0)}.0",
                'upstream_version': u_entry.get('version') or f"v{u_entry.get('revision', 0)}.0",
                'changelog': u_entry.get('changelog') or '',
                'changed_parts': [],
                'changed_part_labels': [],
                'part_diffs': [],
                'changed_answer_units': [],
                'changed_answer_labels': [],
                'answer_changelog': '',
                'answer_diffs': [],
                'changed_media': [d['media_type'] for d in m_diffs],
                'changed_media_labels': [d['label'] for d in m_diffs],
                'media_changelog': '；'.join(d['summary'] for d in m_diffs),
                'media_diffs': m_diffs,
                'local_modified': bool((overrides.get(eid) or {}).get('modified_parts')),
                'local_answer_modified': bool(self.repo.list_local_answers(eid)),
                'will_part_conflict': False,
                'will_answer_conflict': False,
                'will_conflict': False,
                'has_body_change': False,
                'diffs_loaded': True,
            })

        has_updates = bool(
            added
            or modified
            or deleted
            or domains_changed
            or media_diff['pending_count'] > 0
            or media_diff['removed_count'] > 0
            or upstream.get('release_id') != local.get('release_id')
            or upstream_rel_ver != local_rel_ver
        )
        summary = {
            'has_updates': has_updates,
            'local_release_id': local.get('release_id'),
            'local_release_version': local_rel_ver,
            'upstream_release_id': upstream.get('release_id'),
            'upstream_release_version': upstream_rel_ver,
            'upstream_published_at': upstream.get('published_at'),
            'upstream_note': upstream.get('note') or '',
            'added_count': len(added),
            'modified_count': len(modified),
            'replaced_count': sum(1 for item in modified if item.get('replaced')),
            'deleted_count': len(deleted),
            'media_pending_count': media_diff['pending_count'],
            'media_pending_bytes': media_diff['pending_bytes'],
            'media_added_count': media_diff['added_count'],
            'media_updated_count': media_diff['updated_count'],
            'media_removed_count': media_diff['removed_count'],
            'media_pending_by_type': media_diff['by_type'],
            'media_changed_exam_ids': media_diff['changed_exam_ids'],
            'domains_changed': domains_changed,
            'added': added,
            'modified': modified,
            'deleted': deleted,
            'checked_at': _utc_now(),
        }
        self._save_state({'last_check_at': summary['checked_at'], 'last_check_summary': summary})
        if emit_telemetry and self.telemetry is not None:
            self.telemetry.record_event('check_update', meta={'has_updates': has_updates})
        return summary

    def get_check_exam_diff(self, exam_id: str) -> dict[str, Any]:
        """Lazily fetch a single exam's upstream package and compute its compact part/answer diffs."""
        eid = str(exam_id or '').strip()
        if not eid:
            raise ValueError('试卷编号不能为空')
        patch_rel = f'patches/{eid}.json'
        state = self._read_state()
        last_summary = state.get('last_check_summary') or {}
        for item in last_summary.get('modified') or []:
            if isinstance(item, dict) and item.get('exam_id') == eid:
                if item.get('patch_rel_path'):
                    patch_rel = str(item['patch_rel_path'])
                break

        transport = self.get_transport()
        upstream_pkg = transport.read_release_json(patch_rel)
        local_pkg = self.repo.get_official_package(eid) or {}
        is_replaced = self._is_exam_uid_replaced(local_pkg, upstream_pkg)

        raw_part_diffs = diff_exam_parts(local_pkg.get('official') or {}, upstream_pkg.get('official') or {})
        part_diffs = self._compact_part_diffs(raw_part_diffs, include_values=True)
        changed_parts = [d['part'] for d in raw_part_diffs]

        raw_ans_diffs = diff_answer_units(local_pkg.get('answers') or {}, upstream_pkg.get('answers') or {})
        answer_diffs = self._compact_answer_diffs(raw_ans_diffs, include_values=True)
        changed_ans_units = [d['unit_id'] for d in raw_ans_diffs]
        answer_changelog = '；'.join(d['summary'] for d in answer_diffs)

        return {
            'exam_id': eid,
            'replaced': is_replaced,
            'changed_parts': changed_parts,
            'changed_part_labels': [PART_LABELS.get(p, p) for p in changed_parts],
            'part_diffs': part_diffs,
            'changed_answer_units': changed_ans_units,
            'changed_answer_labels': [answer_unit_label(uid) for uid in changed_ans_units],
            'answer_changelog': answer_changelog,
            'answer_diffs': answer_diffs,
            'diffs_loaded': True,
        }

    def pull_update(
        self,
        exam_ids: list[str] | None = None,
        *,
        include_exam_data: bool = True,
        media_types: list[str] | None = None,
    ) -> dict[str, Any]:
        selected_media_types: set[str] = (
            set(OFFICIAL_MEDIA_TYPES)
            if media_types is None
            else (set(media_types) & set(OFFICIAL_MEDIA_TYPES))
        )
        with self.lock:
            self._progress = {
                'running': True,
                'phase': 'exams' if include_exam_data else 'media',
                'total_files': 0,
                'completed_files': 0,
                'total_bytes': 0,
                'completed_bytes': 0,
                'current_file': 'manifest.json',
            }
            try:
                transport = self.get_transport()
                upstream = transport.read_release_json('manifest.json')
                local = self.repo.get_official_manifest() or {}
                upstream_release_id = upstream.get('release_id')

                local_exams_map = {
                    e['exam_id']: e for e in (local.get('exams') or []) if isinstance(e, dict) and e.get('exam_id')
                }
                upstream_exams_map = {
                    e['exam_id']: e for e in (upstream.get('exams') or []) if isinstance(e, dict) and e.get('exam_id')
                }

                partial = exam_ids is not None
                target_ids = sorted(set(exam_ids)) if partial else sorted(upstream_exams_map.keys())

                added_ids: list[str] = []
                updated_ids: list[str] = []
                replaced_ids: list[str] = []
                aligned_ids: list[str] = []
                auto_merged_ids: list[str] = []
                auto_absorbed_ids: list[str] = []
                conflict_ids: list[str] = []
                deleted_ids: list[str] = []
                answer_updated_ids: list[str] = []
                updated_details: list[dict[str, Any]] = []
                errors: list[dict[str, str]] = []

                updated_manifest_exams = deepcopy(local_exams_map)

                fetch_targets: list[tuple[str, str]] = []
                for eid in (target_ids if include_exam_data else []):
                    u = upstream_exams_map.get(eid)
                    if u is None:
                        continue
                    l = local_exams_map.get(eid)
                    local_file_exists = self.repo.get_official_package(eid) is not None
                    manifest_replaced = l is not None and self._is_exam_uid_replaced(l, u)
                    if (
                        local_file_exists
                        and l is not None
                        and not manifest_replaced
                        and l.get('exam_uid') == u.get('exam_uid')
                        and l.get('content_sha256') == u.get('content_sha256')
                        and l.get('version') == u.get('version')
                        and l.get('revision') == u.get('revision')
                    ):
                        continue
                    patch_rel = u.get('patch_rel_path') or f'patches/{eid}.json'
                    fetch_targets.append((eid, patch_rel))

                prefetched_raw: dict[str, tuple[bytes | None, Exception | None]] = {}
                if len(fetch_targets) > 1:
                    self._progress['total_files'] = len(fetch_targets)
                    self._progress['completed_files'] = 0
                    fetch_lock = Lock()
                    done_count = 0

                    def _fetch_exam_bytes(item: tuple[str, str]) -> tuple[str, str, bytes | None, Exception | None]:
                        item_eid, item_rel = item
                        try:
                            return item_eid, item_rel, transport.read_release_bytes(item_rel), None
                        except Exception as exc:
                            return item_eid, item_rel, None, exc

                    with ThreadPoolExecutor(max_workers=min(8, len(fetch_targets)), thread_name_prefix='wb-exam-dl') as pool:
                        for item_eid, item_rel, raw_b, err in pool.map(_fetch_exam_bytes, fetch_targets):
                            prefetched_raw[item_eid] = (raw_b, err)
                            with fetch_lock:
                                done_count += 1
                                self._progress['completed_files'] = done_count
                                self._progress['current_file'] = item_rel

                for eid in (target_ids if include_exam_data else []):
                    u = upstream_exams_map.get(eid)
                    if u is None:
                        errors.append({'exam_id': eid, 'message': '上游清单中不存在该试卷'})
                        continue
                    l = local_exams_map.get(eid)
                    local_file_exists = self.repo.get_official_package(eid) is not None
                    manifest_replaced = l is not None and self._is_exam_uid_replaced(l, u)
                    if (
                        local_file_exists
                        and l is not None
                        and not manifest_replaced
                        and l.get('exam_uid') == u.get('exam_uid')
                        and l.get('content_sha256') == u.get('content_sha256')
                        and l.get('version') == u.get('version')
                        and l.get('revision') == u.get('revision')
                    ):
                        updated_manifest_exams[eid] = u
                        continue

                    body_changed = l is None or self._exam_body_changed(l, u)
                    patch_rel = u.get('patch_rel_path') or f'patches/{eid}.json'
                    expected_sha = u.get('content_sha256')
                    self._progress['current_file'] = patch_rel
                    try:
                        if eid in prefetched_raw:
                            raw_bytes, fetch_err = prefetched_raw[eid]
                            if fetch_err is not None:
                                raise fetch_err
                            assert raw_bytes is not None
                        else:
                            raw_bytes = transport.read_release_bytes(patch_rel)
                        old_pkg = self.repo.get_official_package(eid)
                        self.repo.write_official_package_bytes(eid, raw_bytes, expected_sha256=expected_sha)
                        new_pkg = json.loads(raw_bytes.decode('utf-8'))
                    except Exception as exc:
                        errors.append({'exam_id': eid, 'message': str(exc)})
                        continue

                    updated_manifest_exams[eid] = u
                    is_replaced = manifest_replaced or (
                        old_pkg is not None and self._is_exam_uid_replaced(old_pkg, new_pkg)
                    )
                    if is_replaced:
                        body_changed = True

                    if old_pkg is None:
                        added_ids.append(eid)
                    elif not body_changed:
                        # Only major version aligned (e.g. v1.0 -> v2.0) with identical content; update override base cleanly
                        ov = self.repo.get_override(eid)
                        if ov is not None:
                            ov['base_release_id'] = upstream_release_id
                            ov['base_version'] = new_pkg.get('version') or u.get('version') or ov.get('base_version')
                            if new_pkg.get('exam_uid'):
                                ov['base_exam_uid'] = new_pkg.get('exam_uid')
                            self.repo.save_override(eid, ov)
                        aligned_ids.append(eid)
                    else:
                        raw_part_diffs = diff_exam_parts(old_pkg.get('official') or {}, new_pkg.get('official') or {})
                        raw_ans_diffs = diff_answer_units(old_pkg.get('answers') or {}, new_pkg.get('answers') or {})
                        raw_media_diffs = self._diff_exam_media(old_pkg.get('assets'), new_pkg.get('assets'))
                        merge_outcome = self._reconcile_override_after_pull(
                            eid,
                            old_pkg=old_pkg,
                            new_pkg=new_pkg,
                            upstream_release_id=upstream_release_id,
                            manifest_changed_parts=u.get('changed_parts') or [],
                            replaced=is_replaced,
                        )
                        ans_outcome = self._reconcile_answers_after_pull(
                            eid,
                            old_pkg=old_pkg,
                            new_pkg=new_pkg,
                            upstream_release_id=upstream_release_id,
                            answer_diffs=raw_ans_diffs,
                            replaced=is_replaced,
                        )
                        if ans_outcome == 'conflict' and merge_outcome != 'conflict':
                            merge_outcome = 'conflict'
                        elif ans_outcome == 'auto_absorbed' and merge_outcome in ('updated', 'replaced'):
                            merge_outcome = 'auto_absorbed'
                        if raw_ans_diffs:
                            answer_updated_ids.append(eid)
                        if is_replaced:
                            replaced_ids.append(eid)
                        detail_outcome = 'replaced' if (is_replaced and merge_outcome == 'updated') else merge_outcome
                        if is_replaced or raw_part_diffs or raw_ans_diffs or raw_media_diffs:
                            updated_details.append({
                                'exam_id': eid,
                                'exam_uid': new_pkg.get('exam_uid') or u.get('exam_uid') or None,
                                'replaced': is_replaced,
                                'title': (new_pkg.get('metadata') or {}).get('title') or u.get('title') or eid,
                                'from_version': (old_pkg.get('version') or l.get('version') or f"v{l.get('revision', 0)}.0") if isinstance(l, dict) else '',
                                'to_version': new_pkg.get('version') or u.get('version') or f"v{new_pkg.get('revision', 0)}.0",
                                'outcome': detail_outcome,
                                'changed_parts': [d['part'] for d in raw_part_diffs],
                                'changed_part_labels': [d['label'] for d in raw_part_diffs],
                                'part_diffs': self._compact_part_diffs(raw_part_diffs),
                                'changed_answer_units': [d['unit_id'] for d in raw_ans_diffs],
                                'changed_answer_labels': [d['label'] for d in raw_ans_diffs],
                                'answer_diffs': self._compact_answer_diffs(raw_ans_diffs),
                                'changed_media': [d['media_type'] for d in raw_media_diffs],
                                'changed_media_labels': [d['label'] for d in raw_media_diffs],
                                'media_diffs': raw_media_diffs,
                            })
                        if merge_outcome == 'auto_merged':
                            auto_merged_ids.append(eid)
                        elif merge_outcome == 'auto_absorbed':
                            auto_absorbed_ids.append(eid)
                        elif merge_outcome == 'conflict':
                            conflict_ids.append(eid)
                        else:
                            updated_ids.append(eid)

                # Handle deletions on full sync (preserve orphaned local overrides safely)
                if include_exam_data and not partial:
                    for eid in sorted(set(local_exams_map.keys()) - set(upstream_exams_map.keys())):
                        if self.repo.delete_official_package(eid):
                            deleted_ids.append(eid)
                        updated_manifest_exams.pop(eid, None)

                # Incrementally sync official media (exam PDFs, answer PDFs, listening audio, writing figures)
                media_result = self._sync_official_media(
                    transport,
                    upstream_exams_map=upstream_exams_map,
                    target_ids=target_ids,
                    deleted_ids=deleted_ids,
                    partial=partial,
                    selected_media_types=selected_media_types,
                    sync_figures=include_exam_data,
                    prune_unselected_mismatched=include_exam_data,
                )

                synced_domains: list[str] = []
                patch_notices: list[dict[str, Any]] = []
                if include_exam_data:
                    # Sync official domain snapshots (skip unchanged sha256 when local file exists; fetch changed concurrently)
                    self._progress['phase'] = 'domains'
                    local_domains = local.get('domains') or {}
                    upstream_domains = upstream.get('domains') or {}
                    domain_fetch_list: list[tuple[str, str, str | None]] = []
                    for domain, default_file in DOMAIN_FILES.items():
                        d_meta = upstream_domains.get(domain) or {}
                        rel = d_meta.get('rel_path') or default_file
                        expected_d_sha = d_meta.get('sha256')
                        local_d_sha = (local_domains.get(domain) or {}).get('sha256')
                        local_domain_file = self.repo.official_dir / default_file
                        if expected_d_sha and local_d_sha == expected_d_sha and local_domain_file.is_file():
                            synced_domains.append(domain)
                            continue
                        domain_fetch_list.append((domain, rel, expected_d_sha))

                    def _fetch_domain(entry: tuple[str, str, str | None]):
                        dom, rel_path, exp_sha = entry
                        try:
                            return dom, exp_sha, transport.read_release_bytes(rel_path), None
                        except Exception as exc:
                            return dom, exp_sha, None, exc

                    if len(domain_fetch_list) > 1:
                        with ThreadPoolExecutor(max_workers=min(8, len(domain_fetch_list)), thread_name_prefix='wb-domain-dl') as pool:
                            domain_results = list(pool.map(_fetch_domain, domain_fetch_list))
                    else:
                        domain_results = [_fetch_domain(entry) for entry in domain_fetch_list]

                    for domain, expected_d_sha, d_bytes, err in domain_results:
                        if err is not None:
                            if isinstance(err, FileNotFoundError):
                                continue
                            errors.append({'exam_id': f'domain:{domain}', 'message': str(err)})
                            continue
                        try:
                            assert d_bytes is not None
                            self.repo.write_official_domain_bytes(domain, d_bytes, expected_sha256=expected_d_sha)
                            synced_domains.append(domain)
                        except Exception as exc:
                            errors.append({'exam_id': f'domain:{domain}', 'message': str(exc)})

                    self.repo.reconcile_synced_domains(synced_domains)

                    # Inspect lifecycle of any user-applied community patches
                    patch_notices = self._detect_applied_patch_notices()

                    # Persist updated local official manifest
                    new_manifest = deepcopy(upstream)
                    if partial or errors:
                        # Only claim exams that actually succeeded locally
                        new_manifest['exams'] = [updated_manifest_exams[k] for k in sorted(updated_manifest_exams.keys())]
                        new_manifest['exam_count'] = len(new_manifest['exams'])
                        if errors and local.get('release_id'):
                            new_manifest['release_id'] = local.get('release_id')
                    self.repo.write_official_manifest(new_manifest)
                else:
                    # Media-only pull: update synced media asset metadata in local manifest without touching exam body revisions
                    new_manifest = deepcopy(local)
                    err_pairs = {(e.get('exam_id'), e.get('media_type')) for e in media_result.get('errors') or []}
                    manifest_changed = False
                    for entry in new_manifest.get('exams') or []:
                        eid = entry.get('exam_id')
                        if eid not in target_ids or eid not in upstream_exams_map:
                            continue
                        up_assets = (upstream_exams_map[eid].get('assets') or {})
                        loc_assets = entry.setdefault('assets', {})
                        for mtype in selected_media_types:
                            if (eid, mtype) in err_pairs:
                                continue
                            if mtype in up_assets:
                                loc_assets[mtype] = deepcopy(up_assets[mtype])
                                manifest_changed = True
                            elif mtype in loc_assets:
                                loc_assets.pop(mtype, None)
                                manifest_changed = True
                    if manifest_changed:
                        self.repo.write_official_manifest(new_manifest)

                now = _utc_now()
                pull_result = {
                    'release_id': new_manifest.get('release_id'),
                    'release_version': new_manifest.get('release_version') or (f"v{new_manifest['release_major']}" if new_manifest.get('release_major') else None),
                    'synced_at': now,
                    'partial': partial,
                    'added': added_ids,
                    'updated': updated_ids,
                    'replaced': replaced_ids,
                    'aligned': aligned_ids,
                    'auto_merged': auto_merged_ids,
                    'auto_absorbed': auto_absorbed_ids,
                    'conflicts': conflict_ids,
                    'deleted': deleted_ids,
                    'answer_updated': answer_updated_ids,
                    'updated_details': updated_details,
                    'synced_domains': synced_domains,
                    'media': media_result,
                    'patch_notices': patch_notices,
                    'errors': errors,
                    'counts': {
                        'added': len(added_ids),
                        'updated': len(updated_ids),
                        'replaced': len(replaced_ids),
                        'aligned': len(aligned_ids),
                        'auto_merged': len(auto_merged_ids),
                        'auto_absorbed': len(auto_absorbed_ids),
                        'conflicts': len(conflict_ids),
                        'deleted': len(deleted_ids),
                        'answer_updated': len(answer_updated_ids),
                        'errors': len(errors),
                        'media_downloaded': media_result['downloaded'],
                        'media_skipped': media_result['skipped'],
                        'media_removed': media_result['removed'],
                        'media_errors': len(media_result['errors']),
                        'media_downloaded_bytes': media_result['downloaded_bytes'],
                    },
                }
                self._save_state({
                    'last_sync_at': now,
                    'last_patch_notices': patch_notices,
                    'last_pull_summary': {
                        'release_id': pull_result['release_id'],
                        'release_version': pull_result['release_version'],
                        'synced_at': now,
                        'counts': pull_result['counts'],
                        'answer_updated': answer_updated_ids,
                        'updated_details': updated_details,
                    },
                })
                if self.catalogue is not None:
                    self.catalogue.refresh()
                return pull_result
            finally:
                self._progress = {
                    'running': False,
                    'phase': 'idle',
                    'total_files': 0,
                    'completed_files': 0,
                    'total_bytes': 0,
                    'completed_bytes': 0,
                    'current_file': '',
                }

    def _sync_official_media(
        self,
        transport: SyncTransport,
        *,
        upstream_exams_map: dict[str, dict[str, Any]],
        target_ids: list[str],
        deleted_ids: list[str],
        partial: bool,
        selected_media_types: set[str] | None = None,
        sync_figures: bool = True,
        prune_unselected_mismatched: bool = True,
    ) -> dict[str, Any]:
        """Incrementally sync selected official media types concurrently; prune mismatched unselected official media."""
        active_types = set(OFFICIAL_MEDIA_TYPES) if selected_media_types is None else (set(selected_media_types) & set(OFFICIAL_MEDIA_TYPES))
        official_idx = self.media.read_official_index()
        downloaded = 0
        skipped = 0
        removed = 0
        downloaded_bytes = 0
        media_errors: list[dict[str, str]] = []
        dirty = False

        # Plan unique download tasks for selected_media_types and handle skipped / pruned entries first
        download_tasks: dict[str, dict[str, Any]] = {}
        for eid in target_ids:
            u = upstream_exams_map.get(eid)
            if not isinstance(u, dict):
                continue
            pkg = self.repo.get_official_package(eid)
            assets = u.get('assets') or (pkg.get('assets') if isinstance(pkg, dict) else None) or {}
            exam_entry = official_idx.setdefault(eid, {})

            for mtype in OFFICIAL_MEDIA_TYPES:
                meta = assets.get(mtype)
                has_upstream = isinstance(meta, dict) and bool(meta.get('rel_path'))
                upstream_rel = str(meta['rel_path']).replace('\\', '/').lstrip('/') if has_upstream else ''
                expected_sha = (str(meta.get('sha256') or '') or None) if has_upstream else None
                expected_size = int(meta.get('size') or 0) if has_upstream else 0

                if mtype not in active_types:
                    if prune_unselected_mismatched and mtype in exam_entry:
                        if not has_upstream or not self.media.is_official_media_synced(
                            eid,
                            mtype,
                            expected_sha256=expected_sha,
                            expected_size=expected_size,
                            index=official_idx,
                        ):
                            exam_entry.pop(mtype, None)
                            removed += 1
                            dirty = True
                        else:
                            skipped += 1
                    continue

                if not has_upstream:
                    if mtype in exam_entry:
                        exam_entry.pop(mtype, None)
                        removed += 1
                        dirty = True
                    continue

                if self.media.is_official_media_synced(
                    eid,
                    mtype,
                    expected_sha256=expected_sha,
                    expected_size=expected_size,
                    index=official_idx,
                ):
                    skipped += 1
                    continue

                try:
                    target_rel, dest_path = self.media.official_media_target(mtype, upstream_rel)
                except ValueError as exc:
                    media_errors.append({'exam_id': eid, 'media_type': mtype, 'message': str(exc)})
                    continue

                reused = self.media.find_synced_official_file(
                    target_rel,
                    expected_sha256=expected_sha,
                    expected_size=expected_size,
                    index=official_idx,
                )
                if reused is not None:
                    exam_entry[mtype] = {
                        **reused,
                        'upstream_rel_path': upstream_rel,
                        'synced_at': _utc_now(),
                    }
                    skipped += 1
                    dirty = True
                    continue

                task = download_tasks.get(target_rel)
                if task is None:
                    download_tasks[target_rel] = {
                        'target_rel': target_rel,
                        'dest_path': dest_path,
                        'upstream_rel': upstream_rel,
                        'expected_sha': expected_sha,
                        'expected_size': expected_size,
                        'refs': [(eid, mtype, upstream_rel)],
                    }
                else:
                    task['refs'].append((eid, mtype, upstream_rel))

        total_planned_files = len(download_tasks)
        total_planned_bytes = sum(t['expected_size'] for t in download_tasks.values())
        self._progress.update({
            'phase': 'media',
            'total_files': total_planned_files,
            'completed_files': 0,
            'total_bytes': total_planned_bytes,
            'completed_bytes': 0,
            'current_file': '',
        })
        if total_planned_files > 0:
            logger.info(
                '正在增量同步官方媒体文件：%d 个待下载（共 %.1f MB）...',
                total_planned_files,
                total_planned_bytes / (1024 * 1024),
            )

        if download_tasks:
            prog_lock = Lock()
            since_flush = 0

            def _download_one(task: dict[str, Any]):
                actual_size, actual_sha = transport.download_release_file(
                    task['upstream_rel'],
                    task['dest_path'],
                    expected_sha256=task['expected_sha'],
                )
                return task, actual_size, actual_sha

            max_workers = min(8, len(download_tasks))
            with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix='wb-media-dl') as pool:
                future_map = {pool.submit(_download_one, t): t for t in download_tasks.values()}
                for fut in as_completed(future_map):
                    task = future_map[fut]
                    try:
                        _, actual_size, actual_sha = fut.result()
                        with prog_lock:
                            now_ts = _utc_now()
                            for ref_eid, ref_mtype, ref_up_rel in task['refs']:
                                official_idx.setdefault(ref_eid, {})[ref_mtype] = {
                                    'rel_path': task['target_rel'],
                                    'original_filename': Path(ref_up_rel).name,
                                    'upstream_rel_path': ref_up_rel,
                                    'sha256': actual_sha,
                                    'size': actual_size,
                                    'synced_at': now_ts,
                                }
                            downloaded += 1
                            downloaded_bytes += actual_size
                            since_flush += 1
                            dirty = True
                            self._progress['completed_files'] = downloaded
                            self._progress['completed_bytes'] = downloaded_bytes
                            self._progress['current_file'] = task['target_rel']
                            if since_flush >= 20:
                                self.media.write_official_index(official_idx)
                                since_flush = 0
                    except Exception as exc:
                        with prog_lock:
                            for ref_eid, ref_mtype, _ in task['refs']:
                                media_errors.append({'exam_id': ref_eid, 'media_type': ref_mtype, 'message': str(exc)})

        if sync_figures:
            figure_targets: list[tuple[str, str, str, Path]] = []
            for eid in target_ids:
                pkg = self.repo.get_official_package(eid)
                if not isinstance(pkg, dict):
                    continue
                writing = (pkg.get('official') or {}).get('writing') or {}
                for fig in writing.get('figures') or []:
                    rel = str((fig or {}).get('image_path') or '').replace('\\', '/').lstrip('/')
                    if not rel:
                        continue
                    fname = Path(rel).name
                    target_rel, dest_path = self.media.official_media_target('figure', fname)
                    if dest_path.is_file() and dest_path.stat().st_size > 0:
                        continue
                    figure_targets.append((eid, rel, target_rel, dest_path))

            def _download_figure(entry: tuple[str, str, str, Path]):
                fig_eid, rel, target_rel, dest_path = entry
                fname = Path(rel).name
                for candidate_rel in (f'media/figures/{fname}', rel, f'media/{rel}'):
                    try:
                        actual_size, actual_sha = transport.download_release_file(candidate_rel, dest_path)
                        return fig_eid, {
                            'rel_path': target_rel,
                            'original_filename': fname,
                            'upstream_rel_path': candidate_rel,
                            'sha256': actual_sha,
                            'size': actual_size,
                            'synced_at': _utc_now(),
                        }, actual_size
                    except Exception:
                        continue
                return fig_eid, None, 0

            if len(figure_targets) > 1:
                with ThreadPoolExecutor(max_workers=min(8, len(figure_targets)), thread_name_prefix='wb-fig-dl') as pool:
                    fig_results = list(pool.map(_download_figure, figure_targets))
            else:
                fig_results = [_download_figure(entry) for entry in figure_targets]

            for fig_eid, rec, actual_size in fig_results:
                if rec is None:
                    continue
                official_idx.setdefault(fig_eid, {})['figure'] = rec
                downloaded += 1
                downloaded_bytes += actual_size
                dirty = True

        for eid in list(official_idx.keys()):
            if not official_idx.get(eid):
                official_idx.pop(eid, None)

        if not partial and prune_unselected_mismatched:
            for eid in deleted_ids:
                old_entry = official_idx.pop(eid, None)
                if isinstance(old_entry, dict):
                    removed += sum(1 for k in OFFICIAL_MEDIA_TYPES if k in old_entry)
                    dirty = True

        if dirty or not self.media.has_official_index():
            self.media.write_official_index(official_idx)

        if not partial or removed > 0 or downloaded > 0:
            self.media.prune_unreferenced_official_media(official_idx)

        if total_planned_files > 0 or downloaded > 0:
            logger.info(
                '官方媒体同步完成：下载 %d 个（%.1f MB），跳过已同步 %d 个，清理 %d 个，失败 %d 个。',
                downloaded,
                downloaded_bytes / (1024 * 1024),
                skipped,
                removed,
                len(media_errors),
            )

        return {
            'downloaded': downloaded,
            'skipped': skipped,
            'removed': removed,
            'downloaded_bytes': downloaded_bytes,
            'errors': media_errors,
        }

    def _sync_exam_figures(
        self,
        transport: SyncTransport,
        exam_id: str,
        pkg: dict[str, Any],
        *,
        official_idx: dict[str, dict[str, Any]] | None = None,
    ) -> tuple[int, int]:
        writing = (pkg.get('official') or {}).get('writing') or {}
        downloaded = 0
        downloaded_bytes = 0
        for fig in writing.get('figures') or []:
            rel = str((fig or {}).get('image_path') or '').replace('\\', '/').lstrip('/')
            if not rel:
                continue
            fname = Path(rel).name
            target_rel, dest_path = self.media.official_media_target('figure', fname)
            if dest_path.is_file() and dest_path.stat().st_size > 0:
                continue
            for candidate_rel in (f'media/figures/{fname}', rel, f'media/{rel}'):
                try:
                    actual_size, actual_sha = transport.download_release_file(candidate_rel, dest_path)
                    rec = {
                        'rel_path': target_rel,
                        'original_filename': fname,
                        'upstream_rel_path': candidate_rel,
                        'sha256': actual_sha,
                        'size': actual_size,
                        'synced_at': _utc_now(),
                    }
                    if official_idx is not None:
                        official_idx.setdefault(exam_id, {})['figure'] = rec
                    else:
                        idx = self.media.read_official_index()
                        idx.setdefault(exam_id, {})['figure'] = rec
                        self.media.write_official_index(idx)
                    downloaded += 1
                    downloaded_bytes += actual_size
                    break
                except Exception:
                    continue
        return downloaded, downloaded_bytes

    def _reconcile_override_after_pull(
        self,
        exam_id: str,
        *,
        old_pkg: dict[str, Any],
        new_pkg: dict[str, Any],
        upstream_release_id: str | None,
        manifest_changed_parts: list[str],
        replaced: bool = False,
    ) -> str:
        override = self.repo.get_override(exam_id)
        if not override or not override.get('parts_data'):
            return 'replaced' if replaced else 'updated'

        old_official = old_pkg.get('official') or {}
        new_official = new_pkg.get('official') or {}
        new_rev = int(new_pkg.get('revision') or 0)
        new_uid = str(new_pkg.get('exam_uid') or '').strip()

        official_changed_parts = {
            p for p in PART_KEYS if get_part_data(old_official, p) != get_part_data(new_official, p)
        }
        if not official_changed_parts and manifest_changed_parts:
            official_changed_parts = {p for p in manifest_changed_parts if p in PART_KEYS}

        parts_data = deepcopy(override.get('parts_data') or {})
        conflict_parts: list[str] = []
        absorbed_any = False

        for p in list(parts_data.keys()):
            if p not in PART_KEYS:
                continue
            new_val = get_part_data(new_official, p)
            local_val = parts_data[p]
            if local_val == new_val:
                # Official now matches user's local change -> seamlessly absorbed!
                parts_data.pop(p, None)
                absorbed_any = True
            elif replaced or p in official_changed_parts:
                # Replaced exam instance or same part changed differently -> conflict!
                conflict_parts.append(p)
            # Else: disjoint parts -> keep local_val, other parts inherit new_official automatically

        if not parts_data:
            conflict_answers = list(override.get('conflict_answer_units') or [])
            ignored_ans_rev = None if replaced else override.get('ignored_answer_official_revision')
            if conflict_answers or ignored_ans_rev is not None:
                override['parts_data'] = {}
                override['conflict_parts'] = []
                override['sync_status'] = 'conflict' if conflict_answers else 'local_ahead'
                self.repo.save_override(exam_id, override)
                return 'conflict' if conflict_answers else 'auto_absorbed'
            self.repo.delete_override(exam_id)
            return 'auto_absorbed'

        override['parts_data'] = parts_data
        if replaced:
            override['ignored_official_revision'] = None
            override['ignored_official_exam_uid'] = None
        if conflict_parts:
            ignored_uid = str(override.get('ignored_official_exam_uid') or '').strip()
            ignore_matches = (
                not replaced
                and override.get('ignored_official_revision') == new_rev
                and (not ignored_uid or not new_uid or ignored_uid == new_uid)
            )
            if ignore_matches:
                override['sync_status'] = 'conflict' if override.get('conflict_answer_units') else 'local_ahead'
                override['conflict_parts'] = []
                override['pending_official_revision'] = new_rev if override.get('conflict_answer_units') else None
                self.repo.save_override(exam_id, override)
                return 'conflict' if override.get('conflict_answer_units') else 'updated'
            override['sync_status'] = 'conflict'
            override['conflict_parts'] = sorted(conflict_parts, key=lambda x: PART_KEYS.index(x))
            override['pending_official_revision'] = new_rev
            if replaced:
                override['replaced_official_exam'] = True
                override['pending_official_exam_uid'] = new_uid or None
            self.repo.save_override(exam_id, override)
            return 'conflict'

        override['base_revision'] = new_rev
        override['base_version'] = new_pkg.get('version') or override.get('base_version')
        if new_uid:
            override['base_exam_uid'] = new_uid
        override['base_release_id'] = upstream_release_id
        override['sync_status'] = 'conflict' if override.get('conflict_answer_units') else 'local_ahead'
        override['conflict_parts'] = []
        override['pending_official_revision'] = new_rev if override.get('conflict_answer_units') else None
        self.repo.save_override(exam_id, override)
        return 'auto_absorbed' if absorbed_any and not official_changed_parts else 'auto_merged'

    def _reconcile_answers_after_pull(
        self,
        exam_id: str,
        *,
        old_pkg: dict[str, Any],
        new_pkg: dict[str, Any],
        upstream_release_id: str | None,
        answer_diffs: list[dict[str, Any]],
        replaced: bool = False,
    ) -> str:
        """Reconcile sparse local/answers/{exam_id} overlays when official answers change."""
        if not answer_diffs and not replaced:
            return 'updated'
        local_answers = self.repo.list_local_answers(exam_id)
        if not local_answers:
            return 'replaced' if replaced else 'updated'

        old_answers = old_pkg.get('answers') or {}
        new_answers = new_pkg.get('answers') or {}
        new_rev = int(new_pkg.get('revision') or 0)
        new_uid = str(new_pkg.get('exam_uid') or '').strip()
        target_units = set(local_answers.keys()) if replaced else (set(local_answers.keys()) & {d['unit_id'] for d in answer_diffs})

        conflict_units: list[str] = []
        absorbed_any = False

        for uid in sort_answer_units(target_units):
            local_val = answer_comparable_result(local_answers[uid], ignore_source_meta=True)
            new_val = answer_comparable_result(new_answers.get(uid), ignore_source_meta=True)
            old_val = answer_comparable_result(old_answers.get(uid), ignore_source_meta=True)
            if uid in new_answers and local_val == new_val:
                # Official now matches local answer -> auto-absorb!
                self.repo.delete_local_answer(exam_id, uid)
                absorbed_any = True
            elif replaced or local_val != old_val or uid not in old_answers:
                # Replaced exam instance or both local and official changed differently -> answer conflict
                conflict_units.append(uid)

        if not conflict_units:
            return 'auto_absorbed' if absorbed_any else ('replaced' if replaced else 'updated')

        override = self.repo.get_override(exam_id)
        if override and not replaced:
            ignored_ans_uid = str(override.get('ignored_answer_official_exam_uid') or '').strip()
            if override.get('ignored_answer_official_revision') == new_rev and (
                not ignored_ans_uid or not new_uid or ignored_ans_uid == new_uid
            ):
                return 'updated'

        if override is None:
            manifest = self.repo.get_official_manifest() or {}
            override = {
                'exam_id': exam_id,
                'metadata': deepcopy(new_pkg.get('metadata') or old_pkg.get('metadata') or {}),
                'base_release_id': upstream_release_id or manifest.get('release_id'),
                'base_exam_uid': str(old_pkg.get('exam_uid') or ''),
                'base_revision': int(old_pkg.get('revision') or new_rev),
                'base_version': old_pkg.get('version') or '',
                'source_type': 'user_edit',
                'applied_patch_id': None,
                'applied_parts': [],
                'parts_data': {},
                'note': '',
            }
        override['sync_status'] = 'conflict'
        override['conflict_answer_units'] = sort_answer_units(conflict_units)
        override['pending_official_revision'] = new_rev
        if replaced:
            override['ignored_answer_official_revision'] = None
            override['ignored_answer_official_exam_uid'] = None
            override['replaced_official_exam'] = True
            override['pending_official_exam_uid'] = new_uid or None
        self.repo.save_override(exam_id, override)
        return 'conflict'

    def _detect_applied_patch_notices(self) -> list[dict[str, Any]]:
        notices: list[dict[str, Any]] = []
        patches_doc = self.repo.get_official_domain('community_patches')
        patches_by_id = {
            (p.get('patch_id') or p.get('id')): p
            for p in (patches_doc.get('items') or [])
            if isinstance(p, dict) and (p.get('patch_id') or p.get('id'))
        }
        subs_doc = self.repo.get_official_domain('submissions_status')
        subs_by_id = {
            s['id']: s for s in (subs_doc.get('items') or []) if isinstance(s, dict) and s.get('id')
        }
        for eid, ov in self.repo.list_overrides().items():
            pid = ov.get('applied_patch_id')
            if not pid:
                continue
            patch = patches_by_id.get(pid)
            if patch is None:
                # Patch disappeared from active community list; check if submission was accepted or rejected
                sub_id = ov.get('applied_submission_id') or pid.replace('patch-', 'sub-')
                sub = subs_by_id.get(sub_id)
                if sub and sub.get('status') == 'accepted':
                    notices.append({
                        'exam_id': eid,
                        'patch_id': pid,
                        'status': 'merged',
                        'message': '您曾应用的社区补丁已被管理员采纳并并入官方版本，建议一键切回官方新版。',
                    })
                elif sub and sub.get('status') == 'rejected':
                    notices.append({
                        'exam_id': eid,
                        'patch_id': pid,
                        'status': 'taken_down',
                        'message': f"您曾应用的社区补丁已被管理员驳回/下架（{sub.get('reject_reason') or '已下架'}），建议还原为官方版本。",
                    })
                continue
            p_status = patch.get('status')
            if p_status in ('merged', 'merged_official'):
                notices.append({
                    'exam_id': eid,
                    'patch_id': pid,
                    'status': 'merged',
                    'message': '您曾应用的社区补丁已并入官方最新版，建议一键切回官方新版以恢复自动更新。',
                })
            elif p_status in ('taken_down', 'rejected'):
                notices.append({
                    'exam_id': eid,
                    'patch_id': pid,
                    'status': 'taken_down',
                    'message': f"您曾应用的社区补丁已被管理员下架/驳回（{patch.get('takedown_reason') or patch.get('status_label') or '已下架'}），建议还原为官方版本。",
                })
            elif p_status == 'conflict':
                notices.append({
                    'exam_id': eid,
                    'patch_id': pid,
                    'status': 'conflict',
                    'message': '官方发布了新版本，您应用的社区补丁与新版存在冲突，请核对并决定是否切回官方新版。',
                })
        return notices

    # ------------------------------------------------------------------
    # Conflict inspection & 3-way resolution
    # ------------------------------------------------------------------
    def list_conflicts(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for eid, ov in sorted(self.repo.list_overrides().items()):
            c_parts = ov.get('conflict_parts') or []
            c_answers = ov.get('conflict_answer_units') or []
            if ov.get('sync_status') != 'conflict' and not c_parts and not c_answers:
                continue
            pkg = self.repo.get_official_package(eid) or {}
            meta = pkg.get('metadata') or {}
            out.append({
                'exam_id': eid,
                'title': meta.get('title') or eid,
                'replaced_official_exam': bool(ov.get('replaced_official_exam')),
                'base_revision': ov.get('base_revision', 0),
                'base_version': ov.get('base_version') or f"v{ov.get('base_revision', 0)}.0",
                'official_revision': pkg.get('revision', 0),
                'official_version': pkg.get('version') or f"v{pkg.get('revision', 0)}.0",
                'source_type': ov.get('source_type') or 'user_edit',
                'applied_patch_id': ov.get('applied_patch_id'),
                'conflict_parts': c_parts,
                'conflict_part_labels': [PART_LABELS.get(p, p) for p in c_parts],
                'conflict_answer_units': c_answers,
                'conflict_answer_labels': [answer_unit_label(u) for u in c_answers],
                'modified_parts': ov.get('modified_parts') or [],
                'official_changelog': pkg.get('changelog') or '',
                'updated_at': ov.get('updated_at'),
            })
        return out

    def get_conflict_detail(self, exam_id: str) -> dict[str, Any]:
        eff = self.repo.get_effective_exam(exam_id)
        ov = eff.get('override')
        if not ov or (
            ov.get('sync_status') != 'conflict'
            and not ov.get('conflict_parts')
            and not ov.get('conflict_answer_units')
        ):
            raise ValueError('该试卷当前没有待解决的同步冲突')
        official_data = eff['official_data']
        parts_data = ov.get('parts_data') or {}
        conflict_parts = list(ov.get('conflict_parts') or [])
        comparisons: list[dict[str, Any]] = []
        for p in conflict_parts:
            off_val = get_part_data(official_data, p)
            loc_val = parts_data.get(p)
            comparisons.append({
                'part': p,
                'label': PART_LABELS.get(p, p),
                'official_value': off_val,
                'local_value': loc_val,
                'fields': diff_part_fields(off_val, loc_val, prefix=p),
            })

        official_answers = eff.get('official_answers') or {}
        local_answers = self.repo.list_local_answers(exam_id)
        conflict_answer_units = list(ov.get('conflict_answer_units') or [])
        answer_comparisons: list[dict[str, Any]] = []
        for uid in conflict_answer_units:
            off_doc = official_answers.get(uid)
            loc_doc = local_answers.get(uid)
            off_val = answer_comparable_result(off_doc, ignore_source_meta=True)
            loc_val = answer_comparable_result(loc_doc, ignore_source_meta=True)
            answer_comparisons.append({
                'unit_id': uid,
                'label': answer_unit_label(uid),
                'official_value': off_val,
                'local_value': loc_val,
                'fields': diff_part_fields(off_val, loc_val, prefix=uid),
            })
        scoped_off_answers = {uid: official_answers[uid] for uid in local_answers if uid in official_answers}
        return {
            'exam_id': exam_id,
            'title': eff['metadata'].get('title') or exam_id,
            'base_revision': ov.get('base_revision', 0),
            'base_version': ov.get('base_version') or f"v{ov.get('base_revision', 0)}.0",
            'official_revision': eff['official_revision'],
            'official_version': eff.get('official_version') or f"v{eff['official_revision']}.0",
            'official_changelog': eff.get('changelog') or '',
            'source_type': ov.get('source_type') or 'user_edit',
            'applied_patch_id': ov.get('applied_patch_id'),
            'conflict_parts': conflict_parts,
            'conflict_answer_units': conflict_answer_units,
            'comparisons': comparisons,
            'answer_comparisons': answer_comparisons,
            'all_diffs': diff_exam_parts(official_data, eff['effective_data']),
            'all_answer_diffs': self._compact_answer_diffs(
                diff_answer_units(scoped_off_answers, local_answers, ignore_source_meta=True)
            ),
        }

    def resolve_conflict(
        self,
        exam_id: str,
        *,
        action: str,
        merged_parts: dict[str, Any] | None = None,
        merged_answers: dict[str, Any] | None = None,
        note: str = '',
    ) -> dict[str, Any]:
        if action not in ('use_official', 'keep_local', 'manual_merge'):
            raise ValueError('冲突解决方式仅支持 use_official、keep_local 或 manual_merge')
        with self.lock:
            eff = self.repo.get_effective_exam(exam_id)
            ov = eff.get('override')
            if not ov:
                raise ValueError('该试卷不存在本地修改记录')
            official_rev = eff['official_revision']
            official_data = eff['official_data']
            official_answers = eff.get('official_answers') or {}
            conflict_answer_units = list(ov.get('conflict_answer_units') or [])

            if action == 'use_official':
                for uid in conflict_answer_units:
                    self.repo.delete_local_answer(exam_id, uid)
                parts_data = deepcopy(ov.get('parts_data') or {})
                conflict_parts = list(ov.get('conflict_parts') or [])
                if ov.get('replaced_official_exam') or not conflict_parts:
                    parts_data = {}
                else:
                    for p in conflict_parts:
                        parts_data.pop(p, None)
                if not parts_data:
                    self.repo.delete_override(exam_id)
                    if self.catalogue is not None:
                        self.catalogue.refresh()
                    return {'exam_id': exam_id, 'action': action, 'sync_status': 'up_to_date', 'official_revision': official_rev}
                manifest = self.repo.get_official_manifest() or {}
                ov['parts_data'] = parts_data
                ov['base_revision'] = official_rev
                ov['base_exam_uid'] = str(eff.get('exam_uid') or '')
                ov['base_release_id'] = manifest.get('release_id')
                ov['sync_status'] = 'local_ahead'
                ov['conflict_parts'] = []
                ov['conflict_answer_units'] = []
                ov['pending_official_revision'] = None
                ov['replaced_official_exam'] = False
                ov['pending_official_exam_uid'] = None
                self.repo.save_override(exam_id, ov)
                if self.catalogue is not None:
                    self.catalogue.refresh()
                return {'exam_id': exam_id, 'action': action, 'sync_status': 'local_ahead', 'official_revision': official_rev}

            if action == 'keep_local':
                official_uid = str(eff.get('exam_uid') or '').strip() or None
                if ov.get('conflict_parts') or ov.get('parts_data'):
                    ov['ignored_official_revision'] = official_rev
                    ov['ignored_official_exam_uid'] = official_uid
                if conflict_answer_units:
                    ov['ignored_answer_official_revision'] = official_rev
                    ov['ignored_answer_official_exam_uid'] = official_uid
                ov['sync_status'] = 'local_ahead'
                ov['conflict_parts'] = []
                ov['conflict_answer_units'] = []
                ov['pending_official_revision'] = None
                ov['replaced_official_exam'] = False
                ov['pending_official_exam_uid'] = None
                if note:
                    ov['note'] = note
                self.repo.save_override(exam_id, ov)
                self.catalogue.refresh()
                return {
                    'exam_id': exam_id,
                    'action': action,
                    'sync_status': 'local_ahead',
                    'ignored_official_revision': official_rev,
                }

            # manual_merge
            has_parts_merge = isinstance(merged_parts, dict) and bool(merged_parts)
            has_answers_merge = isinstance(merged_answers, dict) and bool(merged_answers)
            if not has_parts_merge and not has_answers_merge:
                raise ValueError('手动合并必须提供 merged_parts 或 merged_answers（至少包含冲突项的合并结果）')

            parts_data = deepcopy(ov.get('parts_data') or {})
            if has_parts_merge:
                for p, val in (merged_parts or {}).items():
                    validate_part_structure(p, val)
                    clean_val = sanitize_exam_content(val) if isinstance(val, dict) else val
                    if clean_val == get_part_data(official_data, p):
                        parts_data.pop(p, None)
                    else:
                        parts_data[p] = clean_val

            if has_answers_merge:
                for uid, val in (merged_answers or {}).items():
                    self.repo._validate_unit_id(uid)
                    if val is None:
                        self.repo.delete_local_answer(exam_id, uid)
                        continue
                    if not isinstance(val, dict):
                        raise ValueError(f'答案单元 {answer_unit_label(uid)} 的合并结果必须为 JSON 对象或 null')
                    existing_local = self.repo.get_local_answer(exam_id, uid)
                    official_doc = official_answers.get(uid)
                    if isinstance(val.get('result'), dict):
                        new_result = deepcopy(val['result'])
                    else:
                        new_result = deepcopy(val)
                    part_prefix = 'reading_c' if uid.startswith('reading_c-') else uid
                    new_result.update(
                        schema_version=str(new_result.get('schema_version') or '1.0'),
                        exam_id=exam_id,
                        part=str(new_result.get('part') or part_prefix),
                        answer_source='user_edit',
                        review_status='reviewed',
                    )
                    base_doc = deepcopy(existing_local or official_doc or {})
                    new_doc = {
                        'exam_id': exam_id,
                        'unit_id': uid,
                        'source_hash': str(base_doc.get('source_hash') or ''),
                        'model': 'user_edit',
                        'created_at': str(base_doc.get('created_at') or _utc_now()),
                        'updated_at': _utc_now(),
                        'prompt_version': str(base_doc.get('prompt_version') or 'manual_merge'),
                        'result': new_result,
                    }
                    if official_doc and answer_comparable_result(new_doc, ignore_source_meta=True) == answer_comparable_result(official_doc, ignore_source_meta=True):
                        self.repo.delete_local_answer(exam_id, uid)
                    else:
                        self.repo.save_local_answer(exam_id, uid, new_doc)

            if not parts_data:
                self.repo.delete_override(exam_id)
                self.catalogue.refresh()
                return {
                    'exam_id': exam_id,
                    'action': action,
                    'sync_status': 'up_to_date',
                    'base_revision': official_rev,
                    'modified_parts': [],
                }

            manifest = self.repo.get_official_manifest() or {}
            ov['parts_data'] = parts_data
            ov['base_revision'] = official_rev
            ov['base_exam_uid'] = str(eff.get('exam_uid') or '')
            ov['base_release_id'] = manifest.get('release_id')
            ov['source_type'] = 'user_edit'
            ov['applied_patch_id'] = None
            ov['sync_status'] = 'local_ahead'
            ov['conflict_parts'] = []
            ov['conflict_answer_units'] = []
            ov['pending_official_revision'] = None
            ov['ignored_official_revision'] = None
            ov['ignored_official_exam_uid'] = None
            ov['ignored_answer_official_revision'] = None
            ov['ignored_answer_official_exam_uid'] = None
            ov['replaced_official_exam'] = False
            ov['pending_official_exam_uid'] = None
            if note:
                ov['note'] = note
            saved = self.repo.save_override(exam_id, ov)
            self.catalogue.refresh()
            return {
                'exam_id': exam_id,
                'action': action,
                'sync_status': saved['sync_status'],
                'base_revision': official_rev,
                'modified_parts': saved['modified_parts'],
            }

    def bootstrap_if_empty(self) -> dict[str, Any] | None:
        """Cold-start bootstrap: pull full official exams + media once if official/ or official media index is empty."""
        exams_empty = not self.repo.list_official_exam_ids()
        media_uninitialized = not self.media.has_official_index()
        if not exams_empty and not media_uninitialized:
            return None
        try:
            transport = self.get_transport()
            conn = transport.test_connection()
            if not conn.get('readable'):
                return None
            if not exams_empty and media_uninitialized:
                upstream = transport.read_release_json('manifest.json')
                upstream_exams = {
                    e['exam_id']: e for e in (upstream.get('exams') or []) if isinstance(e, dict) and e.get('exam_id')
                }
                if self._inspect_media_diff(upstream_exams)['pending_count'] == 0:
                    return None
                logger.info('检测到本地尚未初始化官方媒体库，正在首次全量拉取原卷 PDF、答案 PDF、听力音频与插图...')
            else:
                logger.info('检测到首次冷启动，正在全量拉取官方题库与媒体资源（原卷 PDF / 答案 PDF / 听力音频 / 插图）...')
            return self.pull_update()
        except Exception:
            logger.exception('首次冷启动拉取官方数据失败，工作台将以降级模式继续启动')
            return None
